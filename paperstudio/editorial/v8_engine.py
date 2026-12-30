"""Paper Studio v8.0 — LLM-Led, Program-Assisted Maximum-Quality Reasoning Engine.

Implements:
1. Full-manuscript zero-truncation CoverageManifest (all files, appendices, tables, figures, pages).
2. Dual-Model Independent Archaeology packet (buried discriminating evidence + missing-anchor routing).
3. Multi-Architecture Tournament with End-to-End High-Fidelity Prototypes (Original + Original-Order
   Local Fix + genuinely orthogonal reasoning routes powered by 10 Composable Operations & anonymized
   obstacle-matched TransferableOperators from the 133-paper v8 knowledge base).
4. Constrained-Optimization Route Ranking (hard scientific feasibility first; then explicit trade-offs
   across Curiosity/Pull, Transfer, Boundary Retention, Lunch-Table Retelling, Voice & Reading Cost;
   Original is ALWAYS eligible to win).
5. Isolated Author Discovery Workbench (`DiscoveryBlueprint` with blank-panel Fig. 1 storyboards and
   experiments capable of falsifying the authors' preferred hypothesis).
6. Compact Markdown + stable-ID Native-Host packets so the LLM concentrates 100% on scientific
   reasoning & exposition while deterministic software handles offsets, closures, and verification.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from paperstudio.corpus.benchmarks import (
    COMPOSABLE_REASONING_OPERATORS,
    format_composable_operators_prompt,
    format_scientific_codex_prompt_en,
)
from paperstudio.corpus.dossiers import retrieve_anonymized_operators
from paperstudio.editorial.diagnostics import detect_internal_contradictions
from paperstudio.editorial.pdf_metrics import compute_latex_section_numbers
from paperstudio.models import ProjectState, StructuralNode


def build_coverage_manifest(
    state: ProjectState,
    *,
    inspected_node_ids: set[str] | None = None,
    extracted_node_ids: set[str] | None = None,
    checked_node_ids: set[str] | None = None,
    inspected_images: set[str] | None = None,
) -> dict[str, Any]:
    """Build an explicit artifact/figure/section coverage manifest (zero silent omission!)."""
    inspected = inspected_node_ids or set()
    extracted = extracted_node_ids or set()
    checked = checked_node_ids or set()
    img_seen = inspected_images or set()
    root = Path(state.project.project_dir).resolve()

    items: list[dict[str, Any]] = []
    for f in state.files:
        items.append({
            "artifact_id": f"file:{f.id}",
            "kind": "source_file",
            "path": f.path,
            "sha256": f.sha256,
            "status": "available",
            "required": f.path.lower().endswith((".tex", ".md", ".bib")),
        })

    # Track ALL figures, tables, theorems, and appendix sections explicitly (NO 4-image cap!)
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

    # Track ALL rendered before-side PDF pages and raster figure assets
    for pg in state.pdf_pages:
        if pg.side == "before":
            rel = f"artifacts/pdf_pages/{pg.image_filename}"
            st = "inspected" if (pg.image_filename in img_seen or rel in img_seen) else "available"
            items.append({
                "artifact_id": f"pdf_page:before:{pg.page}",
                "kind": "rendered_pdf_page",
                "path": str(root / "artifacts" / "pdf_pages" / pg.image_filename),
                "page": pg.page,
                "status": st,
                "required": pg.page <= 2,
            })

    missing_req = sum(
        1 for it in items if it.get("required") and it.get("status") == "available"
    )
    return {
        "schema_version": "8.0",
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
    """Construct an uncompressed, Native-Host-friendly v8.0 Stage 1 Archaeology packet."""
    sec_nums = compute_latex_section_numbers(state.nodes)
    contradictions = detect_internal_contradictions(state.nodes)
    coverage = build_coverage_manifest(state)
    root = Path(state.project.project_dir).resolve()

    all_images: list[str] = []
    for pg in state.pdf_pages:
        if pg.side == "before":
            p = root / "artifacts" / "pdf_pages" / pg.image_filename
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
        "schema_version": "8.0",
        "stage": "v8_stage1_archaeology",
        "project_id": state.project.id,
        "project_name": state.project.name,
        "source_snapshot_sha256": snapshot_sha,
        "coverage_manifest": coverage,
        "all_visual_image_paths": all_images,
        "internal_contradictions_stage15": contradictions,
        "citation_audit_summary": {
            "total": (citation_audit or {}).get("total_bib_entries", 0),
            "suspect_hallucination_count": (citation_audit or {}).get("suspect_hallucination_count", 0),
            "mismatch_count": (citation_audit or {}).get("mismatch_count", 0),
        },
        "advisory_layout_signals": (best_paper_audit or {}).get("metric_comparisons", []),
        "instructions": (
            "LLM-LED, UNCOMPRESSED FULL-MANUSCRIPT ARCHAEOLOGY (v8.0):\n"
            "1. Read EVERY node, proof, table, appendix, and rendered figure/page image (zero silent truncation!).\n"
            "2. Construct the Scientific Evidence Graph: all Claims, Assumptions, Tables/Numbers, Proof Dependencies, "
            "Negative Results, Internal Contradictions, and Buried Discriminating Evidence (observations in later "
            "sections/ablations/appendices that distinguish competing explanations).\n"
            "3. Answer the central question: 'If we could reorganize all existing verified results without inventing a single "
            "claim, what is the most valuable, best-supported, most easily overlooked insight in this paper?'\n"
            "4. Classify each scientific gap strictly into: (a) already_clear -> KEEP, (b) buried_or_unclear -> RECONSTRUCT, "
            "(c) overclaimed -> NARROW_TO_EVIDENCE, (d) missing_decisive_evidence -> route to ISOLATED AUTHOR DISCOVERY WORKBENCH "
            "(NEVER fabricate results in manuscript prose!).\n"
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
    """Construct the v8.0 Stage 2 Multi-Architecture Tournament packet for Gate 1."""
    obstacles = list(reader_obstacles or [])
    if not obstacles:
        obstacles = [
            str(item.get("obstacle") or item.get("description") or "")
            for item in (evidence_graph.get("reader_obstacles") or [])
            if isinstance(item, dict)
        ]
    query_txt = str(evidence_graph.get("core_scientific_question") or state.project.name)

    # Retrieve ANONYMIZED obstacle-matched transferable operators (0 hits allowed!)
    retrieved_ops = retrieve_anonymized_operators(
        reader_obstacles=obstacles or [query_txt],
        query_text=query_txt,
        paper_type=paper_type,
        max_operators=max_operators,
        include_provenance=False,
    )

    return {
        "schema_version": "8.0",
        "stage": "v8_stage2_architecture_tournament",
        "project_id": state.project.id,
        "scientific_craft_codex": format_scientific_codex_prompt_en(),
        "composable_reasoning_operators": COMPOSABLE_REASONING_OPERATORS,
        "composable_operators_prompt": format_composable_operators_prompt(),
        "retrieved_anonymized_operators": retrieved_ops,
        "evidence_graph": evidence_graph,
        "required_routes": [
            {
                "route_id": "R0_original_unmodified",
                "role": "control_original",
                "description": "Preserve the author's original manuscript untouched (ALWAYS eligible to win!).",
            },
            {
                "route_id": "R1_original_order_local_fix",
                "role": "control_local_polish",
                "description": "Keep original section/paragraph order; fix only unmistakable clarity, notation, and claim-table calibration issues.",
            },
            {
                "route_id": "R2_evidence_first_arc",
                "role": "candidate_a",
                "description": "Strongest evidence-supported exposition promoting buried discriminating observations via the least-disruptive promotion level (cross-ref -> scoped preview -> safe relocation -> reconstruction).",
            },
            {
                "route_id": "R3_alternative_reasoning_arc",
                "role": "candidate_b",
                "description": "Genuinely distinct reasoning sequence, reader question, or baseline-reduction entry (NOT a stylistic paraphrase of R2; abstain if evidence cannot support two distinct routes).",
            },
        ],
        "prototype_contract": {
            "must_be_isolated_from_manuscript_state": True,
            "required_end_to_end_sections": [
                "title_and_abstract",
                "full_introduction",
                "first_key_method_or_formula_transition",
                "figure1_and_caption_design",
                "key_evidence_landing_paragraph",
                "conclusion_and_failure_boundaries",
            ],
            "disposable_preview_budget_note": (
                "Include a crisp ~180-word Gate 1 preview highlight (Opening Hook + Key Formula Transition) "
                "alongside the full end-to-end prototype so the author experiences the exact intellectual pull "
                "AND verifies the later evidence cashes every promise."
            ),
        },
        "ranking_policy": (
            "CONSTRAINED OPTIMIZATION: (1) Hard-eliminate any route with scientific drift, unsupported additions, "
            "or broken claim conservation. (2) Among admissible routes, explicitly compare Curiosity/Pull, "
            "Comprehension & Held-Out Transfer, Boundary Retention, Unaided 3-Sentence Lunch-Table Retelling, "
            "Author Voice, and Reading Cost. (3) Recommend a transparent winner with trade-offs while preserving "
            "full author selection authority at Gate 1."
        ),
    }


def rank_tournament_routes_constrained(
    routes: list[dict[str, Any]],
) -> dict[str, Any]:
    """Deterministic constrained-optimization ranker for Gate 1 tournament routes.

    Each route dict may contain:
      - `route_id`, `label`, `is_original` (bool)
      - `feasible` (bool): scientific guard + bidirectional claim audit + 0 factual veto
      - `infeasibility_reasons` (list[str])
      - `scores`: dict with numeric keys in [0, 10]:
          `understanding` (U), `transfer` (T), `boundary_retention` (B),
          `lunch_retelling` (R), `curiosity_pull` (C), `author_voice` (V), `visual_clarity` (L)
      - `reading_cost_penalty` (float, >= 0)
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

    for r in routes:
        feasible = bool(r.get("feasible", False))
        scores = r.get("scores") or {}
        if not feasible:
            eliminated.append({
                "route_id": r.get("route_id", ""),
                "label": r.get("label", ""),
                "status": "eliminated_scientifically_unsafe",
                "reasons": list(r.get("infeasibility_reasons") or ["failed_scientific_feasibility_gate"]),
            })
            continue
        composite = sum(float(scores.get(k, 0.0)) * w for k, w in weights.items())
        cost_pen = float(r.get("reading_cost_penalty", 0.0))
        net_score = round(composite - cost_pen, 4)
        admissible.append({
            **r,
            "status": "admissible",
            "constrained_score": net_score,
        })

    # Sort deterministically: highest constrained score; tie-break prefers less disruptive / original
    admissible.sort(key=lambda x: (-x["constrained_score"], 0 if x.get("is_original") else 1, str(x.get("route_id", ""))))
    recommended = admissible[0]["route_id"] if admissible else None
    return {
        "policy": "constrained_optimization_author_decides",
        "recommended_route_id": recommended,
        "original_eligible_to_win": True,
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
        "schema_version": "8.0",
        "artifact_kind": "isolated_author_discovery_workbench",
        "warning": (
            "ISOLATED AUTHOR DISCOVERY PLAN — NOT MANUSCRIPT PROSE. "
            "Do NOT insert proposed experiments or hypothetical outcomes into the paper until actually executed."
        ),
        "project_name": project_name,
        "blueprint_count": len(normalized),
        "blueprints": normalized,
    }
