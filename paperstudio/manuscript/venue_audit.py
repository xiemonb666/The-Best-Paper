"""One accepted-manuscript venue audit for the CLI and the local Studio API."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from paperstudio.manuscript.binding import bind_state
from paperstudio.models import ProjectState
from paperstudio.patch.export import _check_links
from paperstudio.release.evidence import canonical_json
from paperstudio.storage import VersionConflict

if TYPE_CHECKING:
    from paperstudio.service import PaperStudioService


class V11AuditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    venue: str = Field(default="ICML", min_length=1)
    year: int = Field(default=2026, ge=1, le=9999)
    phase: Literal["initial", "rebuttal", "camera_ready", "preprint"] = "initial"
    track: str = Field(default="theory", min_length=1)
    save_snapshot: bool = True


def _snapshot_path(state: ProjectState) -> Path:
    path = Path(state.project.project_dir) / "artifacts" / "v11" / "v11_snapshot.json"
    _check_links(path)
    return path


def _check_revision(expected: ProjectState, current: ProjectState) -> None:
    if (expected.project.id, expected.project_revision_id, expected.project.version) != (
        current.project.id, current.project_revision_id, current.project.version,
    ):
        raise VersionConflict(expected.project.version, current.project.version)


def _snapshot_digest(snapshot: dict[str, Any]) -> str:
    return sha256(canonical_json({k: v for k, v in snapshot.items() if k != "snapshot_sha256"})).hexdigest()


def read_current_venue_audit(svc: PaperStudioService, state: ProjectState) -> dict[str, Any] | None:
    """Ignore stale, malformed or unbound files. Never open a path supplied by a snapshot."""
    try:
        path = _snapshot_path(state)
        if not path.is_file():
            return None
        snapshot = json.loads(path.read_bytes())
        if (
            not isinstance(snapshot, dict)
            or snapshot.get("schema_version") != "11.0"
            or snapshot.get("project_revision_id") != state.project_revision_id
            or snapshot.get("analysis_binding") != bind_state(state)
            or snapshot.get("snapshot_sha256") != _snapshot_digest(snapshot)
        ):
            return None
        current, _, revision = svc.review_snapshot(state.project.id, mode="accepted")
        _check_revision(state, current)
        if snapshot.get("candidate_hash") != revision.fingerprint.candidate_hash:
            return None
        if snapshot.get("pdf_origin") == "accepted":
            if (not current.revised_pdf_sha256 or current.rendered_compile_mode != "accepted"
                    or current.revised_pdf_stale or current.revised_pdf_sha256 != snapshot.get("pdf_sha256")):
                return None
            svc._store(state.project.id).read_object(current.revised_pdf_sha256)
        elif snapshot.get("pdf_origin") != "unavailable" or snapshot.get("pdf_sha256") is not None:
            # External PDFs selected at the CLI have no independently verified project binding.
            return None
        return snapshot
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, OverflowError):
        return None


def audit_project_venue(
    svc: PaperStudioService, pid: str, options: V11AuditRequest, *, pdf_path: Path | None = None,
) -> dict[str, Any]:
    """Audit one accepted snapshot. Only the CLI can supply a separate local PDF."""
    from paperstudio.craft import (
        analyze_compression_opportunities,
        build_appendix_navigation_map,
        build_notation_registry,
        build_title_candidate_lab,
        extract_title_bundle,
    )
    from paperstudio.venue import (
        audit_double_blind_anonymity,
        audit_pdf_typography,
        audit_venue_compliance,
        measure_compiled_page_budget,
        resolve_appendix_budget_ceiling,
        resolve_venue_policy,
    )
    from paperstudio.visuals import discover_visual_opportunities

    from paperstudio.patch.engine import is_comparison

    venue, year, phase, track = options.venue, options.year, options.phase, options.track
    st, mv, revision = svc.review_snapshot(pid, mode="accepted")
    binding = bind_state(st)
    comparison_ids = {f.id for f in st.files if is_comparison(f.path)}
    source_texts = {
        f.path: mv.files[f.path] for f in st.files
        if f.id not in comparison_ids and f.path in mv.files
        and (f.path == st.project.entrypoint or f.occurrence_ids)
    }
    if not source_texts:
        source_texts[st.project.entrypoint] = "\n\n".join(
            b.text for b in mv.blocks if b.anchor.source_file_id not in comparison_ids
        )
    merged_tex = "\n\n".join(source_texts.values())
    policy = resolve_venue_policy(venue, year=year, phase=phase)

    # Never infer provenance from a mutable filename left by a prior compilation.
    cached_pdf = Path(st.project.project_dir) / "artifacts" / "pdf" / "revised.pdf"
    resolved_pdf = None
    pdf_origin = "unavailable"
    if pdf_path is not None and pdf_path.resolve() != cached_pdf.resolve():
        resolved_pdf = pdf_path
        pdf_origin = "external_unverified"
    elif st.revised_pdf_sha256 and st.rendered_compile_mode == "accepted" and not st.revised_pdf_stale:
        store = svc._store(pid)
        store.read_object(st.revised_pdf_sha256)  # Verify the content-addressed object.
        resolved_pdf = store._object_path(st.revised_pdf_sha256)
        pdf_origin = "accepted"
    elif pdf_path is not None:
        raise ValueError("No current accepted PDF. Re-run compile-pdf --mode accepted.")

    pdf_sha = sha256(resolved_pdf.read_bytes()).hexdigest() if resolved_pdf else None
    budget = measure_compiled_page_budget(resolved_pdf, policy) if resolved_pdf else None
    app_guidance = resolve_appendix_budget_ceiling(venue, track=track)
    compliance = audit_venue_compliance(
        policy,
        merged_tex,
        pdf_path=resolved_pdf,
        has_appendix_in_main_pdf=bool(budget and budget.appendix_pages),
        appendix_pages=len(budget.appendix_pages) if budget else None,
        paper_track=track,
        total_pdf_pages=budget.total_pages if budget else None,
    )
    bundle = extract_title_bundle(merged_tex)
    title_lab = build_title_candidate_lab(bundle)
    app_nav = build_appendix_navigation_map(merged_tex)
    comp_rep = analyze_compression_opportunities(merged_tex)
    notation_rep = build_notation_registry(merged_tex)
    anon_rep = audit_double_blind_anonymity(
        policy=policy,
        source_texts=source_texts,
        pdf_path=resolved_pdf,
    )
    typo_rep = audit_pdf_typography(
        pdf_path=resolved_pdf,
        source_texts=source_texts,
        policy=policy,
    )
    vis_opps = discover_visual_opportunities(merged_tex)

    snapshot = {
        "schema_version": "11.0",
        "project_revision_id": st.project_revision_id,
        "analysis_binding": binding,
        "settings": options.model_dump(mode="json", exclude={"save_snapshot"}),
        "candidate_hash": revision.fingerprint.candidate_hash,
        "pdf_origin": pdf_origin,
        "pdf_sha256": pdf_sha,
        "policy": policy.model_dump(mode="json") if policy else None,
        "page_budget": budget.model_dump(mode="json") if budget else None,
        "appendix_guidance": app_guidance.model_dump(mode="json"),
        "compliance": compliance.model_dump(mode="json"),
        "title_lab": title_lab.model_dump(mode="json"),
        "appendix_nav": app_nav.model_dump(mode="json"),
        "compression": comp_rep.model_dump(mode="json"),
        "notation": notation_rep.model_dump(mode="json"),
        "anonymity": anon_rep.model_dump(mode="json"),
        "typography": typo_rep.model_dump(mode="json"),
        "visuals": {"opportunities": [o.model_dump(mode="json") for o in vis_opps], "audits": []},
    }
    if resolved_pdf and sha256(resolved_pdf.read_bytes()).hexdigest() != pdf_sha:
        raise ValueError("The PDF changed during the venue audit.")
    if bind_state(st) != binding:
        raise ValueError("Measurement inputs changed during the venue audit.")
    snapshot["snapshot_sha256"] = _snapshot_digest(snapshot)
    if options.save_snapshot:
        path = _snapshot_path(st)
        path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=path.parent) as tmp:
            staged = Path(tmp) / path.name
            staged.write_bytes(canonical_json(snapshot))
            # Keep materialization and expensive PDF work outside the SQLite writer lock.
            with svc._store(pid).atomic() as head:
                _check_revision(st, head)
                staged.replace(path)
    else:
        _check_revision(st, svc.get_state(pid))
    return snapshot
