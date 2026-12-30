"""Paper Studio v10.0 — LLM-Led, Program-Assisted Maximum-Quality Reasoning Engine.

Upgraded from v8.0 with:
1. Complete whole-manuscript CoverageManifest (tracks source files via `inspected_files` so
   `complete=True` is actually reachable, and scans both `artifacts/render` and `artifacts/pdf_pages`).
2. Dual-Model Independent Archaeology packet with real citation/contradiction propagation.
3. Multi-Architecture Tournament wired to v10 First-Principles Constitution (Executable Mental Model,
   12 Scientifically Eligible Routes including direct/incremental clarity, 7 Falsifiable Analogy Tests,
   unified `R0_original` control ID).
4. Hardened Constrained-Optimization Route Ranker (strict `bool` check for `feasible`, non-negative
   clamped `reading_cost_penalty`, bounded `[0, 10]` scores, honest `original_eligible_to_win`).
5. Isolated Author Discovery Workbench (`DiscoveryBlueprint` with blank-panel Fig. 1 storyboards).
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from paperstudio.corpus.benchmarks import (
    COMPOSABLE_REASONING_OPERATORS,
    format_composable_operators_prompt,
    format_scientific_codex_prompt_en,
    format_v10_first_principles_prompt_en,
)
from paperstudio.corpus.dossiers import retrieve_anonymized_operators
from paperstudio.editorial.diagnostics import detect_internal_contradictions
from paperstudio.editorial.pdf_metrics import compute_latex_section_numbers
from paperstudio.models import ProjectState, StructuralNode


def _resolve_rendered_page_path(root: Path, image_filename: str) -> Path:
    """Resolve rendered PDF page across both `artifacts/render` (current) and `artifacts/pdf_pages` (legacy)."""
    for subdir in ("render", "pdf_pages"):
        cand = root / "artifacts" / subdir / image_filename
        if cand.is_file():
            return cand
    return root / "artifacts" / "render" / image_filename


def build_coverage_manifest(
    state: ProjectState,
    *,
    inspected_node_ids: set[str] | None = None,
    extracted_node_ids: set[str] | None = None,
    checked_node_ids: set[str] | None = None,
    inspected_images: set[str] | None = None,
    inspected_file_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Build an explicit artifact/figure/section coverage manifest (zero silent omission!)."""
    inspected = inspected_node_ids or set()
    extracted = extracted_node_ids or set()
    checked = checked_node_ids or set()
    img_seen = inspected_images or set()
    files_seen = set(inspected_file_ids or set())
    root = Path(state.project.project_dir).resolve()

    # Infer file inspection if all body nodes in that file have been inspected/extracted/checked
    nodes_by_file: dict[str, list[str]] = {}
    for n in state.nodes:
        if n.type != "comment":
            nodes_by_file.setdefault(n.anchor.source_file_id, []).append(n.id)
    touched_nodes = inspected | extracted | checked
    for fid, nids in nodes_by_file.items():
        if nids and all(nid in touched_nodes for nid in nids):
            files_seen.add(fid)

    items: list[dict[str, Any]] = []
    for f in state.files:
        f_status = "inspected" if (f.id in files_seen or f.path in files_seen) else "available"
        items.append({
            "artifact_id": f"file:{f.id}",
            "kind": "source_file",
            "path": f.path,
            "sha256": f.sha256,
            "status": f_status,
            "required": f.path.lower().endswith((".tex", ".md", ".bib")),
        })

    for n in state.nodes:
        if n.type in ("figure", "table", "theorem", "lemma", "proposition", "corollary", "abstract", "section"):
            st = "available"
            if n.id in checked:
                st = "independently_checked"
            elif n.id in extracted:
                st = "evidence_extracted"
            elif n.id in inspected:
                st = "inspected"
            items.append({
                "artifact_id": f"node:{n.id}",
                "kind": n.type,
                "label": n.label or n.title or n.id,
                "status": st,
                "required": n.type in ("figure", "table", "theorem", "abstract"),
            })

    for pg in state.pdf_pages:
        if pg.side == "before":
            resolved = _resolve_rendered_page_path(root, pg.image_filename)
            rel_render = f"artifacts/render/{pg.image_filename}"
            rel_legacy = f"artifacts/pdf_pages/{pg.image_filename}"
            st = (
                "inspected"
                if (pg.image_filename in img_seen or rel_render in img_seen or rel_legacy in img_seen)
                else "available"
            )
            items.append({
                "artifact_id": f"pdf_page:before:{pg.page}",
                "kind": "rendered_pdf_page",
                "path": str(resolved),
                "page": pg.page,
                "status": st,
                "required": pg.page <= 2,
            })

    missing_req = sum(
        1 for it in items if it.get("required") and it.get("status") == "available"
    )
    return {
        "schema_version": "10.0",
        "total_artifacts": len(items),
        "required_artifacts": sum(1 for it in items if it.get("required")),
        "missing_required_count": missing_req,
        "complete": missing_req == 0 and len(items) > 0,
        "items": items,
    }


def _render_uncompressed_markdown_manuscript(
    nodes: list[StructuralNode],
    section_numbers: dict[str, str],
) -> str:
    """Render the ENTIRE manuscript with stable node IDs & exact AST section numbers (ZERO truncation!)."""
    lines: list[str] = []
    for n in nodes:
        if n.type == "comment":
            continue
        sec_num = section_numbers.get(n.id, "")
        hdr = f"### [{n.id}] ({n.type}" + (f" · §{sec_num}" if sec_num else "") + (f" · label={n.label}" if n.label else "") + ")"
        lines.append(hdr)
        lines.append(n.text.strip())
        lines.append("")
    return "\n".join(lines)


def build_v8_archaeology_packet(
    state: ProjectState,
    *,
    citation_audit: dict[str, Any] | None = None,
    best_paper_audit: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Construct an uncompressed, Native-Host-friendly Stage 1 Archaeology packet."""
    sec_nums = compute_latex_section_numbers(state.nodes)
    contradictions = detect_internal_contradictions(state.nodes)
    coverage = build_coverage_manifest(state)
    root = Path(state.project.project_dir).resolve()

    all_images: list[str] = []
    for pg in state.pdf_pages:
        if pg.side == "before":
            p = _resolve_rendered_page_path(root, pg.image_filename)
            if p.is_file():
                all_images.append(str(p))
    for f in state.files:
        if Path(f.path).suffix.lower() in (".png", ".jpg", ".jpeg"):
            p = root / "objects" / "sha256" / f.sha256
            if p.is_file():
                all_images.append(str(p))

    manuscript_md = _render_uncompressed_markdown_manuscript(state.nodes, sec_nums)
    snapshot_sha = hashlib.sha256(manuscript_md.encode("utf-8")).hexdigest()

    return {
        "schema_version": "10.0",
        "stage": "v8_stage1_archaeology",
        "project_id": state.project.id,
        "project_name": state.project.name,
        "source_snapshot_sha256": snapshot_sha,
        "coverage_manifest": coverage,
        "all_visual_image_paths": all_images,
        "internal_contradictions_stage15": contradictions,
        "citation_audit_available": citation_audit is not None,
        "citation_audit_summary": (
            {
                "total": citation_audit.get("total_bib_entries", 0),
                "suspect_hallucination_count": citation_audit.get("suspect_hallucination_count", 0),
                "mismatch_count": citation_audit.get("mismatch_count", 0),
            }
            if citation_audit is not None
            else {"status": "not_run"}
        ),
        "advisory_layout_signals": (best_paper_audit or {}).get("metric_comparisons", []),
        "instructions": (
            "LLM-LED, UNCOMPRESSED FULL-MANUSCRIPT ARCHAEOLOGY (v10.0):\n"
            "1. Read EVERY node, proof, table, appendix, and rendered figure/page image (zero silent truncation!).\n"
            "2. Construct the Scientific Reference Graph: all Claims (with quantifiers, scope, polarity), Assumptions, "
            "Tables/Numbers, Proof Dependencies, Negative Results, Internal Contradictions, and Buried Discriminating Evidence.\n"
            "3. Run the 6-Step Scientific Eligibility Gate BEFORE choosing any narrative device: state the advance in bare "
            "literal language, verify documentary support for any prior belief, test disqualifying counterarguments, and allow "
            "'no dramatic hook warranted' (direct clarity route) when appropriate.\n"
            "4. Classify each scientific gap strictly into: (a) already_clear -> KEEP, (b) buried_or_unclear -> RECONSTRUCT, "
            "(c) overclaimed -> NARROW_TO_EVIDENCE, (d) missing_decisive_evidence -> ISOLATED AUTHOR DISCOVERY WORKBENCH.\n"
        ),
        "manuscript_markdown": manuscript_md,
    }


def build_v8_tournament_packet(
    state: ProjectState,
    evidence_graph: dict[str, Any],
    *,
    reader_obstacles: list[str] | None = None,
    paper_type: str = "",
    max_operators: int | None = None,
) -> dict[str, Any]:
    """Construct the Stage 2 Multi-Architecture Tournament packet for Gate 1 (v10.0)."""
    obstacles = list(reader_obstacles or [])
    if not obstacles:
        obstacles = [
            str(item.get("obstacle") or item.get("description") or "")
            for item in (evidence_graph.get("reader_obstacles") or [])
            if isinstance(item, dict)
        ]
    query_txt = str(evidence_graph.get("core_scientific_question") or state.project.name)

    retrieved_ops = retrieve_anonymized_operators(
        reader_obstacles=obstacles or [query_txt],
        query_text=query_txt,
        paper_type=paper_type,
        max_operators=max_operators,
        include_provenance=False,
    )

    return {
        "schema_version": "10.0",
        "stage": "v8_stage2_architecture_tournament",
        "project_id": state.project.id,
        "scientific_craft_codex": format_scientific_codex_prompt_en(),
        "v10_first_principles_constitution": format_v10_first_principles_prompt_en(paper_type or "overall"),
        "composable_reasoning_operators": COMPOSABLE_REASONING_OPERATORS,
        "composable_operators_prompt": format_composable_operators_prompt(),
        "retrieved_anonymized_operators": retrieved_ops,
        "evidence_graph": evidence_graph,
        "required_routes": [
            {
                "route_id": "R0_original",
                "role": "control_original",
                "description": "Preserve the author's original manuscript untouched (ALWAYS eligible to win!).",
            },
            {
                "route_id": "R1_minimal_repair",
                "role": "control_local_polish",
                "description": "Keep original section/paragraph order; fix only unmistakable clarity, notation, and claim-table calibration issues.",
            },
            {
                "route_id": "R2_evidence_first_arc",
                "role": "candidate_a",
                "description": "Strongest evidence-supported exposition promoting buried discriminating observations & formula motivation via the least-disruptive promotion level.",
            },
            {
                "route_id": "R3_alternative_reasoning_arc",
                "role": "candidate_b",
                "description": "Genuinely distinct reasoning sequence (e.g. direct literal clarity vs executable mental model; abstain if evidence cannot support two distinct routes).",
            },
        ],
        "prototype_contract": {
            "must_be_isolated_from_manuscript_state": True,
            "required_end_to_end_sections": [
                "title_and_abstract",
                "full_introduction",
                "first_key_method_or_formula_transition",
                "mid_paper_proof_or_method_spine",
                "figure1_and_caption_design",
                "key_evidence_landing_paragraph",
                "conclusion_and_failure_boundaries",
            ],
            "disposable_preview_budget_note": (
                "Include a full end-to-end prototype covering BOTH Page 1 AND mid-paper derivation/experiment "
                "transitions so readers verify inferential continuity (not Page-1-only front-loading)."
            ),
        },
        "ranking_policy": (
            "v10 FOUR-GATE ANTI-GOODHART SELECTION: (1) Hard-eliminate any route with scientific drift, unsupported additions, "
            "or broken claim conservation. (2) Require decoy-calibrated independent cold-reader evaluation. "
            "(3) Rank strictly by independent reader reasoning (transfer, counterfactual discrimination, formula inevitability, "
            "mid-paper continuity, boundary retention) — ZERO weight on lexical/punctuation metrics. "
            "(4) R0_original is ALWAYS eligible to win or be retained when gains are inconclusive."
        ),
    }


def rank_tournament_routes_constrained(
    routes: list[dict[str, Any]],
) -> dict[str, Any]:
    """Hardened constrained-optimization ranker for Gate 1 tournament routes (closes Exploit F!).

    Enforces:
      - Strict boolean check (`feasible is True`) so strings like `"false"` NEVER evaluate truthy!
      - Non-negative clamped `reading_cost_penalty` (`>= 0.0`) so `-100` cannot fabricate score `+100`!
      - Bounded `[0.0, 10.0]` numeric scores for all cognitive keys.
      - Honest `original_eligible_to_win` reflecting whether an original route is actually present.
    """
    admissible: list[dict[str, Any]] = []
    eliminated: list[dict[str, Any]] = []

    weights = {
        "understanding": 0.24,
        "transfer": 0.22,
        "boundary_retention": 0.16,
        "lunch_retelling": 0.16,
        "curiosity_pull": 0.12,
        "author_voice": 0.05,
        "visual_clarity": 0.05,
    }

    original_present = any(
        bool(r.get("is_original") is True)
        or str(r.get("route_id", "")) in ("R0_original", "R0_original_unmodified")
        for r in routes
    )

    for r in routes:
        raw_feasible = r.get("feasible", False)
        feasible = raw_feasible is True
        scores = r.get("scores")
        if not feasible:
            reasons = list(r.get("infeasibility_reasons") or [])
            if raw_feasible is not False and raw_feasible is not True:
                reasons.append(f"invalid_non_boolean_feasible_flag:{raw_feasible!r}")
            elif not reasons:
                reasons.append("failed_scientific_feasibility_gate")
            eliminated.append({
                "route_id": r.get("route_id", ""),
                "label": r.get("label", ""),
                "status": "eliminated_scientifically_unsafe",
                "reasons": reasons,
            })
            continue
        if not isinstance(scores, dict) or not scores:
            eliminated.append({
                "route_id": r.get("route_id", ""),
                "label": r.get("label", ""),
                "status": "eliminated_missing_scores",
                "reasons": ["empty_or_invalid_scores_dict"],
            })
            continue
        bad_vals: list[str] = []
        composite = 0.0
        for k, w in weights.items():
            val = scores.get(k, 0.0)
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                bad_vals.append(f"invalid_score:{k}")
                continue
            if val < 0.0 or val > 10.0:
                bad_vals.append(f"out_of_range_score:{k}={val}")
                continue
            composite += float(val) * w
        raw_pen = r.get("reading_cost_penalty", 0.0)
        if isinstance(raw_pen, bool) or not isinstance(raw_pen, (int, float)) or raw_pen < 0.0:
            bad_vals.append(f"invalid_negative_or_non_numeric_penalty:{raw_pen!r}")
        if bad_vals:
            eliminated.append({
                "route_id": r.get("route_id", ""),
                "label": r.get("label", ""),
                "status": "eliminated_invalid_metrics",
                "reasons": bad_vals,
            })
            continue

        cost_pen = max(0.0, float(raw_pen))
        net_score = round(composite - cost_pen, 4)
        admissible.append({
            **r,
            "status": "admissible",
            "constrained_score": net_score,
        })

    admissible.sort(
        key=lambda x: (
            -x["constrained_score"],
            0 if (x.get("is_original") is True or x.get("route_id") in ("R0_original", "R0_original_unmodified")) else 1,
            str(x.get("route_id", "")),
        )
    )
    recommended = admissible[0]["route_id"] if admissible else None
    return {
        "policy": "constrained_optimization_author_decides",
        "recommended_route_id": recommended,
        "original_eligible_to_win": original_present,
        "admissible_routes": admissible,
        "eliminated_routes": eliminated,
    }


def build_discovery_workbench_artifact(
    project_name: str,
    blueprints: list[dict[str, Any]],
) -> dict[str, Any]:
    """Package isolated Author Discovery Workbench recommendations (strictly non-manuscript!)."""
    normalized: list[dict[str, Any]] = []
    for idx, bp in enumerate(blueprints, 1):
        panels = []
        for p in bp.get("figure_storyboard_panels") or []:
            if isinstance(p, dict):
                panels.append({**p, "data_status": "PROPOSED_NOT_MEASURED"})
        normalized.append({
            "discovery_id": bp.get("discovery_id") or f"DISC-{idx:02d}",
            "unresolved_question": bp.get("unresolved_question", ""),
            "competing_explanations": list(bp.get("competing_explanations") or []),
            "minimal_discriminating_intervention": bp.get("minimal_discriminating_intervention", ""),
            "fixed_controls": list(bp.get("fixed_controls") or []),
            "measurement_requirements": list(bp.get("measurement_requirements") or []),
            "outcome_decision_table": list(bp.get("outcome_decision_table") or []),
            "plausible_failure_modes": list(bp.get("plausible_failure_modes") or []),
            "figure_storyboard_panels": panels,
            "falsifies_preferred_hypothesis_possible": bool(bp.get("falsifies_preferred_hypothesis_possible", True)),
            "expected_informational_benefit": bp.get("expected_informational_benefit", ""),
            "resource_burden": bp.get("resource_burden", ""),
        })
    return {
        "schema_version": "10.0",
        "artifact_kind": "isolated_author_discovery_workbench",
        "warning": (
            "ISOLATED AUTHOR DISCOVERY PLAN — NOT MANUSCRIPT PROSE. "
            "Do NOT insert proposed experiments or hypothetical outcomes into the paper until actually executed."
        ),
        "project_name": project_name,
        "blueprint_count": len(normalized),
        "blueprints": normalized,
    }
