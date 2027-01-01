"""Build review and diagnosis ZIPs from a single evaluated manuscript revision."""

from __future__ import annotations

import json
import re
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from paperstudio.patch.engine import is_comparison
from paperstudio.patch.export import _check_links, _diff, _read
from paperstudio.storage.snapshot import by_path, revised_snapshot

from .anonymity import ExportMode, redact_metadata, validate_export_mode
from .package import build_export_zip

if TYPE_CHECKING:
    from paperstudio.corpus.store import ExemplarCorpus
    from paperstudio.service import PaperStudioService


def _json(value: Any, mode: ExportMode) -> bytes:
    if mode == "anonymous":
        value = redact_metadata(value)
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False).encode()


def _filename(project, kind, export_mode):
    if export_mode == "anonymous":
        return f"paper_{kind}_bundle.zip"
    stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", project.name).strip("_.") or "paper"
    return f"{stem}_{kind}_private_audit_bundle.zip"


def _sources(state, originals, revision=None):
    """Keep the reference manuscript isolated and never manufacture a revised PDF."""
    before = by_path(state, originals)
    after = by_path(state, revision.merged) if revision is not None else {}
    files = {}
    directories = set()
    for name, data in before.items():
        if is_comparison(name):
            if revision is not None and after[name] != data:
                raise ValueError("Read-only comparison changed")
            files[name] = data
            continue
        files["original_manuscript/" + name] = data
        if revision is None:
            continue
        if state.project.format in {"pdf", "pdf_compare"} and name.lower().endswith(".pdf"):
            continue
        files["revised_manuscript/" + name] = after[name]
    for directory in revised_snapshot(state, originals)["directories"]:
        if is_comparison(directory + "/"):
            directories.add(directory)
        else:
            directories.add("original_manuscript/" + directory)
            if revision is not None:
                directories.add("revised_manuscript/" + directory)
    return before, after, files, directories


def _citation_audit(state, tree, export_mode):
    from paperstudio.citation import tree_citation_audit
    from paperstudio.manuscript.binding import bind_tree

    report = tree_citation_audit(
        tree, state.project.entrypoint, encodings={f.path: f.encoding for f in state.files},
    )
    report["analysis_binding"] = bind_tree(tree)
    return redact_metadata(report) if export_mode == "anonymous" else report


def _citation_counts(state, tree):
    report = _citation_audit(state, tree, "anonymous")
    return {
        "total_bib_entries": report.get("total_bib_entries"),
        "total_cited_keys": report.get("total_cited_keys"),
        "undefined_key_count": len(report["undefined_keys"]) if isinstance(report.get("undefined_keys"), list) else None,
        "source_snapshot_sha256": report["source_snapshot_sha256"],
        "analysis_binding": report["analysis_binding"],
    }


def _anonymous_bundle(svc, project_id, mode, lang, *, diagnosis=False):
    """Construct public members from a verified snapshot, never from private reports."""
    from paperstudio.patch.export import _anonymous_paths, _check_anonymous_payload
    from paperstudio.server.app import _verified_pdfs, _verified_sources

    if mode not in ("preview", "accepted"):
        raise ValueError("Unknown review selection")
    st, mv, revision = svc.review_snapshot(project_id, mode)
    before = _verified_sources(svc, st)
    files = {}
    original = _citation_counts(st, before)
    data = {
        "export_mode": "anonymous", "analysis_binding": st.analysis_binding,
        "project": {"name": "Anonymous manuscript", "format": st.project.format},
        "signoffs_top": st.signoffs_top, "proposal_count": len(st.proposals),
    }
    if diagnosis:
        kind = "diagnosis_approval"
        data["citation_audit"] = original
        files["01_APPROVAL_PLAN.json"] = _json(data, "anonymous")
        files["03_CITATION_AUDIT.json"] = _json(original, "anonymous")
        summary = "00_DIAGNOSIS_PLAN_FOR_APPROVAL.md"
    else:
        kind = "review"
        after = by_path(st, revision.merged)
        revised = _citation_counts(st, after)
        if st.project.format not in {"pdf", "pdf_compare"}:
            paths = _anonymous_paths(st, {f.id: Path(f.path) for f in st.files}, sources=after)
            for key, path in paths.items():
                payload = revision.merged[key]
                _check_anonymous_payload(payload)
                files["revised_manuscript/" + path.as_posix()] = payload
        pdfs = _verified_pdfs(svc, st, mode)
        if "revised" in pdfs:
            files[f"pdfs/revised_{mode}.pdf"] = pdfs["revised"]
        data.update(
            bundle_mode=mode, selected_count=len(mv.selected_ids), revised_pdf_included="revised" in pdfs,
            revised_analysis_binding=revised["analysis_binding"], citation_audit_scope="revised",
            citation_audit=revised, citation_audits={"original": original, "revised": revised},
        )
        files["review_data.json"] = _json(data, "anonymous")
        summary = "REVIEW_FOR_CHATGPT_AND_PEERS.md"
    cited = data["citation_audit"]["total_cited_keys"]
    heading = "匿名诊断摘要" if diagnosis else "匿名评审摘要"
    if lang == "zh-CN":
        body = f"# {heading}\n\n建议数 {len(st.proposals)} · 唯一引用键 {cited if cited is not None else '未知'} · 已签核 {st.signoffs_top}\n"
    else:
        heading = "Anonymous diagnosis summary" if diagnosis else "Anonymous review summary"
        body = (f"# {heading}\n\nProposals {len(st.proposals)} · Unique citation keys "
                f"{cited if cited is not None else 'unknown'} · Signoffs {st.signoffs_top}\n")
    files[summary] = body.encode()
    return _filename(st.project, kind, "anonymous"), build_export_zip(
        files, project_dir=st.project.project_dir, export_mode="anonymous",
    )


def _sidecars(files, state, revision, export_mode):
    """Load JSON only from project-local files, never following a linked artifact."""
    from paperstudio.editorial.pipeline import _edit_pairs, _proposal_pair_hash, manuscript_sha256
    from paperstudio.resources import get_handbook_path

    root = Path(state.project.project_dir) / "artifacts"
    for relative, destination in (
        ("analysis/per_edit_scores.json", "per_edit_independent_scores.json"),
        ("blind/bidirectional_report.json", "bidirectional_blind_review.json"),
    ):
        path = root / relative
        _check_links(path)
        if path.is_file():
            data = json.loads(_read(path))
            digest = manuscript_sha256(state)
            if data.get("manuscript_sha256") not in (None, digest):
                continue
            if data.get("analysis_binding") not in (None, state.analysis_binding):
                continue
            candidates = {revision.fingerprint.candidate_hash}
            if "proposal_hashes" in data:
                hashes = {
                    row["proposal_id"]: _proposal_pair_hash(row["original"], row["revised"])
                    for row in _edit_pairs(state, state.proposals)
                }
                if data["proposal_hashes"] != hashes:
                    continue
                candidates.add(sha256(json.dumps(
                    {"manuscript_sha256": digest, "proposal_hashes": hashes}, sort_keys=True,
                ).encode()).hexdigest())
            if not data.get("candidate_hash") or data["candidate_hash"] not in candidates:
                continue
            files[destination] = _json(data, export_mode)
    for name in ("BEST_PAPER_WRITING_STANDARD.md", "BEST_PAPER_WRITING_STANDARD.zh-CN.md"):
        handbook = get_handbook_path(name)
        if handbook is not None and handbook.is_file():
            files[name] = _read(handbook)


def build_review_bundle_bytes(
    svc: PaperStudioService, project_id: str, mode: Literal["preview", "accepted"] = "preview",
    *, corpus: ExemplarCorpus | None = None, lang: Literal["en", "zh-CN"] = "zh-CN",
    export_mode: ExportMode = "anonymous",
) -> tuple[str, bytes]:
    from paperstudio.server.app import _collect_review_payload_pure

    validate_export_mode(export_mode)
    if export_mode == "anonymous":
        return _anonymous_bundle(svc, project_id, mode, lang)
    st, mv, state, _, analysis, revised_citations, md, html_doc, pdfs, revision = _collect_review_payload_pure(
        svc, project_id, mode=mode, corpus=corpus, lang=lang,
        export_mode=export_mode, return_revision=True,
    )
    before, after, files, directories = _sources(st, svc._originals(st), revision)
    audits = {
        "original": _citation_audit(st, before, export_mode),
        "revised": revised_citations,
    }
    audit = analysis["best_paper_audit"]
    alignment = audit.get("companion_pdf_alignment", {})
    for side, profile in (("original", "profile"), ("revised", "revised_profile")):
        if audit.get(profile) is not None:
            audit[profile]["citation_layers"] = audits[side]["citation_layers"]
        audit[side + "_source_sha256"] = {
            name: sha256(raw).hexdigest() for name, raw in (before if side == "original" else after).items()
            if not is_comparison(name) and not (
                side == "revised" and st.project.format in {"pdf", "pdf_compare"} and name.lower().endswith(".pdf")
            )
        }
        layers = audits[side]["citation_layers"]
        md += f"\n\n### Citation audit ({side})\n\n" + "\n".join(
            f"- {key} · {row['status']}" for key, row in layers.items()
        )
    note = None
    if "revised" not in pdfs:
        note = (f"No compiled revised PDF present for mode={mode}." if not st.revised_pdf_sha256
                else "Revised PDF is stale." if st.revised_pdf_stale
                else "Revised PDF belongs to a different selection mode.")
    data = {
        "project": state["project"], "bundle_mode": mode, "export_mode": export_mode,
        "author_signoffs": st.author_signoffs, "signoffs_top": st.signoffs_top,
        "selected_ids": mv.selected_ids, "analysis_binding": st.analysis_binding,
        "revised_analysis_binding": audits["revised"]["analysis_binding"], "companion_pdf_alignment": alignment,
        "revised_pdf_included": "revised" in pdfs, "revised_pdf_omitted_reason": note,
        "validation": state.get("validation"), "claims": state.get("claims", []),
        "proposals": state.get("proposals", []), "dependencies": state.get("dependencies", []),
        "analysis": analysis, "citation_audit_scope": "revised",
        "citation_audit": audits["revised"], "citation_audits": audits,
    }
    files.update({
        "REVIEW_FOR_CHATGPT_AND_PEERS.md": md.encode(),
        "review_report.html": html_doc.encode(),
        "changes.diff": b"".join(
            _diff(path, before[path], after[path]) for path in sorted(before) if not is_comparison(path)
        ) or b"# No textual changes yet.\n",
        "review_data.json": _json(data, export_mode),
    })
    _sidecars(files, st, revision, export_mode)
    if "original" in pdfs:
        files["pdfs/original.pdf"] = pdfs["original"]
    if "revised" in pdfs:
        files[f"pdfs/revised_{mode}.pdf"] = pdfs["revised"]
    return _filename(st.project, "review", export_mode), build_export_zip(
        files, project_dir=st.project.project_dir, export_mode=export_mode, directories=directories,
    )


def _diagnosis_plan(st, state, analysis):
    from paperstudio.editorial.pipeline import PaperAnalysisPipeline, manuscript_sha256

    _check_links(Path(st.project.project_dir) / "artifacts/analysis/diagnosis_plan.json")
    plan = PaperAnalysisPipeline.load_diagnosis_plan(st.project.project_dir)
    if plan and plan.get("manuscript_sha256") == manuscript_sha256(st):
        return plan
    issues = []
    nodes = {n.id: n for n in st.nodes}
    proposals = state.get("proposals", [])
    for idx, proposal in enumerate(proposals, 1):
        anchor = (proposal.get("source_anchors") or [{}])[0]
        node_id = anchor.get("node_id", "")
        node = nodes.get(node_id)
        quote = ""
        if node:
            start = max(0, int(anchor.get("char_start", 0)) - node.anchor.char_start)
            end = max(start, int(anchor.get("char_end", 0)) - node.anchor.char_start)
            quote = node.text[start:end] or node.text[:200]
        issues.append({
            "issue_id": f"ISS-{idx:02d}", "proposal_id": proposal.get("id"),
            "node_id": node_id, "target_quote": quote,
            "section_title": proposal.get("section_title", ""),
            "issue_dimension": proposal.get("issue_dimension", proposal.get("category", "")),
            "severity": proposal.get("severity", "medium"), "title": proposal.get("title", ""),
            "why_problem_zh": proposal.get("why_hard_to_read", ""),
            "proposed_direction_zh": proposal.get("how_revised", ""),
            "guard_conditions": proposal.get("guard_conditions", []),
            "approved": proposal.get("approval_status") == "author_approved",
        })
    has_edits = any(p.get("suggested_ops") for p in proposals)
    return {
        "workflow_stage": "synthesized_from_existing_proposals" if has_edits else "diagnose_only",
        "is_pre_edit_plan": not has_edits,
        "approval_status": "already_has_proposals" if has_edits else "pending_user_approval",
        "manuscript_sha256": manuscript_sha256(st), "project_version": st.project.version,
        "executive_summary_zh": (analysis.get("narrative") or {}).get("reader_journey_summary", ""),
        "issues": issues,
    }


def build_diagnosis_bundle_bytes(
    svc: PaperStudioService, project_id: str, *, corpus: ExemplarCorpus | None = None,
    lang: Literal["en", "zh-CN"] = "zh-CN", export_mode: ExportMode = "anonymous",
) -> tuple[str, bytes]:
    from paperstudio.server.app import _collect_review_payload_pure, render_diagnosis_plan_markdown

    validate_export_mode(export_mode)
    if export_mode == "anonymous":
        return _anonymous_bundle(svc, project_id, "preview", lang, diagnosis=True)
    st, _, state, _, analysis, _, _, _, pdfs = _collect_review_payload_pure(
        svc, project_id, mode="preview", corpus=corpus, lang=lang, export_mode=export_mode,
    )
    before, _, files, directories = _sources(st, svc._originals(st))
    citations = _citation_audit(st, before, export_mode)
    plan = _diagnosis_plan(st, state, analysis)
    plan.update(export_mode=export_mode, analysis_binding=st.analysis_binding, signoffs_top=st.signoffs_top)
    md = render_diagnosis_plan_markdown(state, analysis, plan, citations)
    audit = analysis["best_paper_audit"]
    if audit.get("profile") is not None:
        audit["profile"]["citation_layers"] = citations["citation_layers"]
    files.update({
        "00_DIAGNOSIS_PLAN_FOR_APPROVAL.md": md.encode(),
        "01_APPROVAL_PLAN.json": _json(plan, export_mode),
        "02_360_BENCHMARK_AUDIT.json": _json(audit, export_mode),
        "03_CITATION_AUDIT.json": _json(citations, export_mode),
    })
    if "original" in pdfs:
        files["pdfs/original.pdf"] = pdfs["original"]
    return _filename(st.project, "diagnosis_approval", export_mode), build_export_zip(
        files, project_dir=st.project.project_dir, export_mode=export_mode, directories=directories,
    )
