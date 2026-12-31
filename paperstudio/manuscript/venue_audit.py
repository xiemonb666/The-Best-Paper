"""One accepted-manuscript venue audit for the CLI and the local Studio API."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from paperstudio.ingest import latex
from paperstudio.ingest.tex_metrics import _Metrics
from paperstudio.manuscript.binding import bind_state
from paperstudio.manuscript.regions import _HEADINGS, RegionKind, iter_node_regions
from paperstudio.models import ProjectState, StructuralNode
from paperstudio.patch.export import _check_links
from paperstudio.release.evidence import canonical_json
from paperstudio.storage import VersionConflict

if TYPE_CHECKING:
    from paperstudio.service import PaperStudioService


class V11AuditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    venue: str = Field(default="ICML", min_length=1)
    year: int | None = Field(default=None, ge=1, le=9999)
    phase: Literal["initial", "rebuttal", "camera_ready", "preprint"] | None = None
    track: str = Field(default="theory", min_length=1, description="Paper genre for appendix guidance")
    submission_track: str | None = Field(default=None, min_length=1, description="Track in the venue registry")
    article_type: str | None = Field(default=None, min_length=1)
    save_snapshot: bool = True

    @model_validator(mode="before")
    @classmethod
    def _default_profile(cls, data: Any) -> Any:
        # Keep the default audit profile without narrowing an explicit venue.
        if isinstance(data, dict) and "venue" not in data:
            return {"year": 2026, "phase": "initial", **data}
        return data


def _heading_region(title: str) -> str:
    name = title.strip().casefold().rstrip(":：")
    if name in {"abstract", "摘要"}:
        return "ABSTRACT"
    return _HEADINGS.get(name, RegionKind.MAIN_PROSE).name


class _VenueMetrics(_Metrics):
    """Visit the active TeX stream, retaining abstracts separately from body prose."""

    def __init__(self, files: dict[str, bytes], exempt: set[str]):
        self.exempt = exempt
        self.abstract_words = 0
        self.abstract_group = None
        super().__init__(Path("."), files)

    def _start(self):
        super()._start()
        self.section_region = "MAIN_PROSE"
        self.main_body_words = 0
        self.display_items_count = 0

    def _in_abstract(self):
        return (self.abstract_group is not None or self.section_region == "ABSTRACT"
                or any(env.rstrip("*") == "abstract" for env, _ in self.envs))

    def _record(self, kind, at, count=1, **extra):
        if kind == "prose_words" and self.region == "main_body":
            if self._in_abstract():
                self.abstract_words += count
            elif self.section_region not in self.exempt:
                self.main_body_words += count

    def _heading(self, cmd, text, pos, at):
        if cmd in {"part", "chapter", "section"} and (arg := latex._argument(text, pos)):
            self.section_region = _heading_region(arg[0])
        pos = super()._heading(cmd, text, pos, at)
        # The ordinary metrics pass skips abstract sections altogether.
        self.abstract_heading = False
        return pos

    def _environment(self, cmd, env, text, pos, at):
        name = env.rstrip("*")
        if (cmd == "begin" and not self.preamble and not self.ignored
                and self.region == "main_body" and self.section_region not in self.exempt
                and not self._in_abstract() and latex._ENV.get(name) in {"figure", "table"}):
            self.display_items_count += 1
        ignored = self.ignored
        pos = super()._environment(cmd, env, text, pos, at)
        if name == "abstract":
            # Keep the environment stack for validation and nested includes.
            self.ignored = ignored
        return pos

    def consume(self, cmd, literal, text, pos, at):
        # Some journal classes declare \abstract{...} before \begin{document}.
        # Walk the group normally so macro expansions and includes count too.
        if cmd == "abstract" and not self.math and not self.ignored and not self._in_abstract():
            if latex._group(text, pos):
                self.abstract_group = (len(self.scopes) + 1, self.preamble)
                self.preamble = False
                return pos
            self.issue(at, "missing_argument", cmd)
        return super().consume(cmd, literal, text, pos, at)

    def _pop_scope(self, at):
        if self.abstract_group and len(self.scopes) == self.abstract_group[0]:
            _, self.preamble = self.abstract_group
            self.abstract_group = None
        super()._pop_scope(at)


def _measure_project(
    state: ProjectState, sources: dict[str, bytes], nodes: list[StructuralNode], exempt: set[str],
) -> dict[str, Any]:
    if state.project.format == "latex":
        meter = _VenueMetrics(sources, exempt)
        report = meter.analyze(state.project.entrypoint)
        return {
            "abstract_words": meter.abstract_words,
            "main_body_words": meter.main_body_words,
            "display_items_count": meter.display_items_count,
            "status": report["status"],
            "uncertainties": report["uncertainties"],
        }

    from paperstudio.editorial.diagnostics import compute_document_metrics

    # Classify Markdown headings as sections but preserve original node types
    # for the editorial metrics pass.
    regions = iter_node_regions(
        node.model_copy(update={"type": "section"}) if node.type == "heading" else node
        for node in nodes
    )
    metrics = compute_document_metrics([
        node for node, (_, region) in zip(nodes, regions, strict=True)
        if region == RegionKind.ABSTRACT or region.name not in exempt
    ])
    return {
        "abstract_words": metrics["abstract_words"],
        "main_body_words": metrics["main_body_words"],
        "display_items_count": metrics["figure_count"] + metrics["table_count"],
        "status": "REVIEW_REQUIRED" if state.project.format.startswith("pdf") else "VERIFIED",
        "uncertainties": [{"code": "pdf_reconstruction"}] if state.project.format.startswith("pdf") else [],
    }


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
            or not isinstance(snapshot.get("measurements"), dict)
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


_TEX_INPUT_CMD_RE = re.compile(r"\\(?:input|include)\s*(?:\{([^{}]+)\}|([^\s%{}]+))")


def _resolve_tex_input_key(raw_target: str, current_path: str, source_texts: dict[str, str]) -> str | None:
    target = raw_target.strip().strip('"').strip("'").replace("\\", "/")
    if not target:
        return None
    norm_keys = {k.replace("\\", "/"): k for k in source_texts}
    lower_keys = {k.casefold(): orig for k, orig in norm_keys.items()}
    cur_dir = str(Path(current_path.replace("\\", "/")).parent).replace("\\", "/")
    candidates: list[str] = []
    for base in (target, f"{target}.tex" if not target.lower().endswith(".tex") else target):
        candidates.append(base.lstrip("./"))
        if cur_dir and cur_dir != ".":
            candidates.append(f"{cur_dir}/{base}".lstrip("./"))
    for cand in candidates:
        if cand in norm_keys:
            return norm_keys[cand]
        if cand.casefold() in lower_keys:
            return lower_keys[cand.casefold()]
    return None


def _inline_tex_inputs(entrypoint: str, source_texts: dict[str, str]) -> str:
    """Expand nested \\input/\\include directives from entrypoint so main/appendix order is exact."""
    if entrypoint not in source_texts:
        return "\n\n".join(source_texts.values())

    expanded_files: set[str] = set()

    def expand(path: str, stack: set[str]) -> str:
        expanded_files.add(path)
        text = source_texts[path]
        out_lines: list[str] = []
        for line in text.splitlines(keepends=True):
            # Split off unescaped comments before scanning for \input/\include.
            comment_m = re.search(r"(?<!\\)%", line)
            active = line[: comment_m.start()] if comment_m else line
            comment_tail = line[comment_m.start() :] if comment_m else ""
            if not _TEX_INPUT_CMD_RE.search(active):
                out_lines.append(line)
                continue

            def _repl(match: re.Match[str]) -> str:
                raw_target = (match.group(1) or match.group(2) or "").strip()
                resolved = _resolve_tex_input_key(raw_target, path, source_texts)
                if resolved and resolved not in stack:
                    return "\n" + expand(resolved, stack | {resolved}) + "\n"
                return match.group(0)

            out_lines.append(_TEX_INPUT_CMD_RE.sub(_repl, active) + comment_tail)
        return "".join(out_lines)

    merged = expand(entrypoint, {entrypoint})
    leftovers = [text for path, text in source_texts.items() if path not in expanded_files]
    if leftovers:
        merged = merged + "\n\n" + "\n\n".join(leftovers)
    return merged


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
        ComplianceFinding,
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
    merged_tex = _inline_tex_inputs(st.project.entrypoint, source_texts)
    policy = resolve_venue_policy(
        venue, year=year, phase=phase, track=options.submission_track, article_type=options.article_type,
    )
    # The preview omits files without editable blocks, including inputs reached
    # only in preamble macros. Measure against the sealed candidate bytes.
    measurements = _measure_project(
        st, {f.path: revision.merged[f.id] for f in st.files if f.id not in comparison_ids},
        [n for n in revision.nodes if n.anchor.source_file_id not in comparison_ids],
        set(policy.exempt_regions) if policy else set(),
    )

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
    app_guidance = resolve_appendix_budget_ceiling(policy.venue if policy else venue, track=track)
    compliance = audit_venue_compliance(
        policy,
        merged_tex,
        pdf_path=resolved_pdf,
        has_appendix_in_main_pdf=bool(budget and budget.appendix_pages),
        appendix_pages=len(budget.appendix_pages) if budget else None,
        paper_track=track,
        abstract_words=measurements["abstract_words"],
        main_body_words=measurements["main_body_words"],
        display_items_count=measurements["display_items_count"],
        total_pdf_pages=budget.total_pages if budget else None,
    )
    if (policy and measurements["status"] != "VERIFIED"
            and any(limit is not None for limit in (
                policy.abstract_word_limit, policy.main_word_limit, policy.display_item_limit,
            ))):
        if compliance.status == "PASS":
            compliance.status = "UNKNOWN"
        compliance.findings.append(ComplianceFinding(
            code="VENUE_MEASUREMENT_INCOMPLETE", severity="WARN", rule_strength="UNRESOLVED",
            message="Source counts are partial. Review measurement uncertainties before relying on the limits.",
        ))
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
        "settings": options.model_dump(mode="json", exclude={"save_snapshot"}, exclude_none=True),
        "measurements": measurements,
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
