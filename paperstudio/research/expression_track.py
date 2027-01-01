"""Expression Track & Whole-Paper Coherence Engine (§6.1–§6.2).

Runs a genuine two-pass structural reading on ANY paper:
- Pass 1 (Forward Reader-Order Lock): locks what a reader can infer at Title, Abstract,
  First Figure, End of Introduction, Pre-Core-Result, and Ending, identifying forward-undefined
  symbols and likely misconceptions.
- Pass 2 (Backward Payoff & Deletion Trace): maps early promises/foreshadows to downstream
  resolutions, detects unpaid promises, late definitions, redundant explanations, purely
  defensive disclaimers, and abrupt endings.
- Whole-Paper Coherence & Evidence Propagation: links every intervention to upstream definitions,
  downstream ripple nodes, preserved scientific invariants, most likely misunderstanding, and
  a falsifiable reader test — plus deterministic propagation when upstream evidence changes.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from typing import Any

from paperstudio.corpus.knowledge import load_knowledge_tables
from paperstudio.models import ProjectState, StructuralNode

from .models import (
    DecisionReconstruction,
    DownstreamImpactReport,
    EditorialInterventionRecord,
    ExpressionTrace,
    NarrativeMode,
    PayoffTraceItem,
    ReaderStateCheckpoint,
    ResearchAnalysisBundle,
    WholePaperCoherenceLink,
)
from .science_track import _is_non_body_node, _manuscript_sha, _root_nodes, reconstruct_scientific_decision

_DEFENSIVE_DISCLAIMER_RE = re.compile(
    r"\b(?:we\s+do\s+not\s+claim|does\s+not\s+prove\s+equivalence|is\s+not\s+intended\s+to|"
    r"we\s+make\s+no\s+claim\s+that|note\s+that\s+this\s+does\s+not|it\s+should\s+be\s+noted\s+that|"
    r"not\s+on\s+this\s+curve|we\s+leave\s+this\s+for\s+future\s+work\s+and\s+do\s+not)\b",
    re.I,
)
_PARADOX_CUE_RE = re.compile(
    r"\b(?:paradox|surprisingly|unexpectedly|counterintuitiv|degradation|yet\s+.*worse|"
    r"even\s+though|despite\s+.*exact|zero\s+within.*cross)\b",
    re.I,
)
_CONSTRUCTIVE_CUE_RE = re.compile(
    r"\b(?:unif(?:y|ies|ying)|reduct(?:ion|ive)|framework|algorithm|architecture|bottleneck|speedup|O\()\b",
    re.I,
)
_CONCLUSION_HEAD_RE = re.compile(r"\b(?:conclusion|discussion|limitations|summary|closing|takeaways?)\b", re.I)
_PROMISE_CUE_RE = re.compile(
    r"\b(?:we\s+(?:show|prove|demonstrate|establish|introduce|present|propose|derive)|"
    r"our\s+(?:main|key|core)\s+(?:result|theorem|finding|contribution|insight)|"
    r"in\s+Section\s+\d+|§\s*\d+)\b",
    re.I,
)
_MATH_SYM_RE = re.compile(r"\b([A-Za-z]_(?:\{[A-Za-z0-9\\,]+\}|[A-Za-z0-9]+))")
_WORD_RE = re.compile(r"[a-z]{4,}")


def _choose_narrative_mode(nodes: list[StructuralNode], decision: DecisionReconstruction) -> tuple[NarrativeMode, str]:
    if decision.sufficiency_gate.should_halt_polishing:
        return "no_story_needed", "Scientific sufficiency stop-gate triggered; halt narrative reframing until core evidence gaps are fixed."
    if any(_PARADOX_CUE_RE.search(n.text) for n in nodes):
        return "paradox_or_anomaly", "Manuscript presents a concrete expectation-violating anomaly or tradeoff."
    if any(_CONSTRUCTIVE_CUE_RE.search(n.text) for n in nodes):
        return "construction_or_unification", "Manuscript centers on a constructive mechanism, bottleneck reduction, or unified framework (no forced paradox needed)."
    if decision.information_and_cost_axes:
        return "simplification_or_decision", "Manuscript resolves a concrete practitioner/modeling decision across explicit cost/error axes."
    return "direct_clear_exposition", "Clean direct exposition fits best; avoid fabricating artificial suspense or analogies."


def _find_redundant_passages(nodes: list[StructuralNode]) -> list[dict[str, Any]]:
    """Detect near-duplicate multi-word claims repeated across separated sections (e.g. Abstract/§1/§6)."""
    prose = [n for n in nodes if n.type in ("abstract", "paragraph") and len((n.text or "").split()) >= 18]
    grams_by_node: list[tuple[StructuralNode, set[tuple[str, ...]]]] = []
    for n in prose:
        toks = _WORD_RE.findall((n.text or "").lower())
        g4 = {tuple(toks[i:i + 4]) for i in range(max(0, len(toks) - 3))}
        if g4:
            grams_by_node.append((n, g4))

    red: list[dict[str, Any]] = []
    # Visit only pairs with a common phrase. A long paper can have many
    # unrelated paragraphs, and every qualifying pair must remain visible.
    postings: dict[tuple[str, ...], list[int]] = defaultdict(list)
    for j, (n2, g2) in enumerate(grams_by_node):
        candidates = {i for gram in g2 for i in postings[gram]}
        for gram in g2:
            postings[gram].append(j)
        for i in sorted(candidates):
            n1, g1 = grams_by_node[i]
            if n1.parent_id is not None and n1.parent_id == n2.parent_id and abs(i - j) <= 1:
                continue
            ov = g1 & g2
            ratio = len(ov) / max(1, min(len(g1), len(g2)))
            if len(ov) >= 3 and ratio >= 0.20:
                red.append({
                    "node_a": n1.id,
                    "page_a": n1.anchor.pdf_page if n1.anchor else None,
                    "node_b": n2.id,
                    "page_b": n2.anchor.pdf_page if n2.anchor else None,
                    "overlap_4grams": len(ov),
                    "overlap_ratio": round(ratio, 3),
                    "sample_phrase": " ".join(min(ov)),
                })
    return red


def analyze_expression_and_coherence(
    state: ProjectState,
    decision: DecisionReconstruction | None = None,
) -> ExpressionTrace:
    """Execute Pass 1 (Forward Lock) + Pass 2 (Backward Payoff) + Whole-Paper Coherence & Interventions."""
    # Import lazily because the editorial pipeline calls both research tracks.
    from paperstudio.editorial.diagnostics import _ends_body, _heading

    nodes: list[StructuralNode] = []
    main_cutoff = None
    for n in _root_nodes(state):
        # Check structural boundaries before removing TeX control nodes.
        # A sentence beginning with "Appendix A shows ..." is still prose.
        if main_cutoff is None and _ends_body(n):
            main_cutoff = len(nodes)
        if not _is_non_body_node(n):
            nodes.append(n)
    dec = decision or reconstruct_scientific_decision(state)
    mode, mode_rationale = _choose_narrative_mode(nodes, dec)
    main_nodes = nodes[:main_cutoff]

    # Pass 1 — Forward Reader-Order Checkpoints
    title_node = next((n for n in main_nodes if n.type in ("title", "heading", "section")), main_nodes[0] if main_nodes else None)
    abs_node = next((n for n in main_nodes if n.type == "abstract"), None)
    fig_node = next((n for n in main_nodes if n.type == "figure"), None)
    sections = [i for i, n in enumerate(main_nodes) if n.type in ("section", "heading")]
    intro = next((i for i in sections if re.search(
        r"\bintro(?:duction)?\b|引言|绪论", _heading(main_nodes[i]), re.I,
    )), None)
    intro_end_node = None
    if intro is not None:
        stop = next((i for i in sections if i > intro), len(main_nodes))
        if stop > intro + 1:
            intro_end_node = main_nodes[stop - 1]
    core_idx = next(
        (i for i, n in enumerate(main_nodes) if n.type in ("theorem", "proposition", "algorithm", "table")),
        None,
    )
    # Strictly BEFORE the core result node itself (Pass 1 must NEVER peek at core result content or its own symbols!)
    pre_core_node = main_nodes[core_idx - 1] if (core_idx is not None and core_idx > 0 and main_nodes) else None
    # Select last substantive main-body prose/section node (never \end{document} or preamble!)
    end_node = next(
        (n for n in reversed(main_nodes) if n.type in ("paragraph", "section", "heading", "theorem", "proposition") and not n.read_only),
        main_nodes[-1] if main_nodes else None,
    )

    def _prefix_defined_and_undefined(prefix_nodes: list[StructuralNode], target_node: StructuralNode) -> tuple[list[str], list[str]]:
        """Strictly causal prefix-only symbol audit (zero peeking past target_node)."""
        defined: set[str] = set()
        for prev in prefix_nodes:
            ptxt = prev.text or ""
            for m in re.finditer(r"(?:\b(?:let|denote|define|write|set|where)\s+|\bdefined\s+as\s+)\$?([A-Za-z]_(?:\{[A-Za-z0-9\\,]+\}|[A-Za-z0-9]+))", ptxt, re.I):
                defined.add(m.group(1))
            for m in re.finditer(r"([A-Za-z]_(?:\{[A-Za-z0-9\\,]+\}|[A-Za-z0-9]+))\s*(?::=|\\coloneqq|=)", ptxt):
                defined.add(m.group(1))
        used_here = {m.group(1) for m in _MATH_SYM_RE.finditer(target_node.text)}
        return sorted(defined), sorted(used_here - defined)

    def _mk_checkpoint(stage: Any, node: StructuralNode | None, misread: str, question: str) -> ReaderStateCheckpoint:
        if node is None:
            msg = (
                "Core result appears at the first manuscript node; no strictly preceding pre-core context exists."
                if stage == "pre_core_result" and core_idx == 0
                else "Milestone not present in manuscript."
            )
            return ReaderStateCheckpoint(
                stage=stage,
                inferable_now=msg,
                likely_misconception=misread,
                open_question=question,
            )
        idx = next((i for i, n in enumerate(nodes) if n.id == node.id), 0)
        # Strictly causal prefix nodes ONLY (up to and including idx, never beyond!)
        seen_defined, forward_undef = _prefix_defined_and_undefined(nodes[:idx + 1], node)
        return ReaderStateCheckpoint(
            stage=stage,
            node_id=node.id,
            page=node.anchor.pdf_page if node.anchor else None,
            defined_symbols_so_far=seen_defined,
            forward_undefined_symbols=forward_undef,
            inferable_now=node.text,
            likely_misconception=misread,
            open_question=question,
        )

    checkpoints = [
        _mk_checkpoint("title", title_node, "Reader may overestimate generality before scope conditions appear.", "What concrete decision or obstruction does this paper resolve?"),
        _mk_checkpoint("abstract", abs_node, "Reader may confuse qualitative mechanism claims with finite-sample empirical guarantees.", "Which assumption separates when the method wins vs. ties?"),
        _mk_checkpoint("first_figure", fig_node, "Reader may read schematic coordinates as empirical measurements unless axes/units are explicit.", "What single comparison in this figure changes my next decision?"),
        _mk_checkpoint("intro_end", intro_end_node, "Reader may lose track of which metric governs the stated gain.", "Why does the strongest non-adaptive or standard baseline fail here?"),
        _mk_checkpoint("pre_core_result", pre_core_node, "Reader may miss why the upcoming result's exact condition is necessary rather than technical clutter.", "What breaks if we drop the main hypothesis?"),
        _mk_checkpoint("ending", end_node, "Reader may leave without knowing what diagnostic or control to run on their own pipeline.", "When should I stick with the simpler baseline instead?"),
    ]

    # Pass 2 — Backward Payoff Trace & Structural Diagnostics
    payoffs: list[PayoffTraceItem] = []
    # A promise can occur at any section opening. Only a subsequent node
    # can pay it off, including a node in the same section or appendix.
    words_by_node = [set(_WORD_RE.findall(n.text.lower())) for n in nodes]
    for index, node in enumerate(nodes):
        if node.type not in ("abstract", "paragraph"):
            continue
        txt = node.text or ""
        if not _PROMISE_CUE_RE.search(txt):
            continue
        key_terms = {w for w in words_by_node[index] if len(w) >= 6}
        best_later = None
        best_hits = 0
        for later in range(index + 1, len(nodes)):
            hits = len(key_terms & words_by_node[later])
            if hits > best_hits:
                best_hits = hits
                best_later = nodes[later]
        status: Any = "resolved" if (best_later is not None and best_hits >= max(2, len(key_terms) // 2)) else "unpaid_promise"
        payoffs.append(
            PayoffTraceItem(
                foreshadow_node_id=node.id,
                foreshadow_page=node.anchor.pdf_page if node.anchor else None,
                foreshadow_snippet=txt,
                payoff_node_id=best_later.id if best_later else None,
                payoff_page=(best_later.anchor.pdf_page if (best_later and best_later.anchor) else None),
                status=status,
                deletion_loss_hypothesis=(
                    "Deleting this early framing tests whether readers still anticipate the downstream mechanism before seeing formal proof/experiments."
                ),
            )
        )

    # Defensive disclaimers & redundant passages & abrupt ending check
    defensive: list[dict[str, Any]] = []
    for n in nodes:
        if n.type in ("preamble", "comment", "bibliography"):
            continue
        for m in _DEFENSIVE_DISCLAIMER_RE.finditer(n.text or ""):
            defensive.append({
                "node_id": n.id,
                "page": n.anchor.pdf_page if n.anchor else None,
                "phrase": m.group(0),
                "snippet": n.text,
                "start": m.start(),
                "end": m.end(),
            })

    redundancies = _find_redundant_passages(nodes)
    # Inspect ending relative to main body (stopping before References / Bibliography / Appendix)
    main_tail = main_nodes[max(0, len(main_nodes) - max(6, len(main_nodes) // 4)):]
    has_conclusion = any(
        _CONCLUSION_HEAD_RE.search(n.text or "") or _CONCLUSION_HEAD_RE.search(n.title or "")
        for n in main_tail
    )
    abrupt_ending = (len(main_nodes) >= 6) and (not has_conclusion)

    # Whole-Paper Coherence Links & Falsifiable Interventions
    coherence_links: list[WholePaperCoherenceLink] = []
    interventions: list[EditorialInterventionRecord] = []

    if dec.sufficiency_gate.should_halt_polishing:
        # Stop-gate: emit strictly keep_original + freeze downstream polish!
        anchor_id = title_node.id if title_node else "root"
        interventions.append(
            EditorialInterventionRecord(
                intervention_id="INT-STOP-EVIDENCE",
                anchor_node_id=anchor_id,
                anchor_page=title_node.anchor.pdf_page if (title_node and title_node.anchor) else 1,
                recommended_strategy="keep_original",
                alternatives_considered=["keep_original"],
                provenance="editorial_suggestion",
                reader_distinction_needed="Manuscript has unresolved core scientific evidence gaps; fix underlying proofs/baselines before narrative rewriting.",
                most_likely_misunderstanding="Polishing fluent prose over unfinished evidence makes missing results look verified.",
                falsifiable_reader_test="Verify all TODO/placeholder/missing-baseline items are resolved and independently reproducible before enabling exposition rewrites.",
                downstream_ripple_node_ids=[n.id for n in nodes],
                evidence_source_ids=["sufficiency_gate"],
                frozen_by_upstream_conflict=True,
                freeze_reason="; ".join(dec.sufficiency_gate.blocking_gaps),
            )
        )
    else:
        # 1. Symbol / early-definition clarity interventions
        for idx, sc in enumerate(dec.symbol_conflicts, 1):
            iid = f"INT-SYM-{idx:02d}"
            ripple = [sc.first_use_node_id] + ([sc.definition_node_id] if sc.definition_node_id else [])
            coherence_links.append(
                WholePaperCoherenceLink(
                    link_id=f"COH-SYM-{idx:02d}",
                    anchor_node_id=sc.first_use_node_id,
                    anchor_page=sc.first_use_page,
                    reader_question=f"What quantity does `{sc.symbol}` control at its first appearance?",
                    prior_judgment="Reader guesses symbol meaning from context or conflates it with another section's notation.",
                    key_evidence="\n".join(sc.evidence_snippets) or sc.symbol,
                    inference=f"Resolving `{sc.symbol}` ({sc.issue_kind}) restores unambiguous reading order.",
                    next_decision="Define symbol at first use or separate colliding notations across sections.",
                    upstream_definition_nodes=[sc.definition_node_id] if sc.definition_node_id else [],
                    downstream_impact_nodes=ripple,
                    preserved_invariants=["exact mathematical meaning of every equation and theorem"],
                )
            )
            interventions.append(
                EditorialInterventionRecord(
                    intervention_id=iid,
                    anchor_node_id=sc.first_use_node_id,
                    anchor_page=sc.first_use_page,
                    recommended_strategy="fix_fact_only",
                    alternatives_considered=["keep_original", "fix_fact_only"],
                    provenance="editorial_suggestion",
                    reader_distinction_needed=f"Distinguish/define `{sc.symbol}` ({sc.issue_kind}) before relying on it in downstream reasoning.",
                    most_likely_misunderstanding=f"Renaming or relocating `{sc.symbol}` inconsistently could break cross-references in proofs or figures.",
                    falsifiable_reader_test=f"Ask an isolated reader who only reads up to page {sc.first_use_page or 1} what quantity `{sc.symbol}` represents; expect higher exact-identification accuracy than baseline.",
                    downstream_ripple_node_ids=ripple,
                    evidence_source_ids=["MH-LARSEN-2023-TEST-EVERYDAY-PRACTICE-POSITIVE", "DSS-classics_134-equation_pre_motivation_pct"],
                )
            )

        # 2. Orphaned advice interventions
        for idx, orph in enumerate(dec.orphaned_advice, 1):
            interventions.append(
                EditorialInterventionRecord(
                    intervention_id=f"INT-ORPHAN-{idx:02d}",
                    anchor_node_id=orph.node_id,
                    anchor_page=orph.page,
                    recommended_strategy="fix_fact_only",
                    alternatives_considered=["keep_original", "fix_fact_only"],
                    provenance="editorial_suggestion",
                    reader_distinction_needed="Every operational check recommended to readers must map to an actually analyzed procedure or proof.",
                    most_likely_misunderstanding="Removing the row without linking the true verified diagnostic could leave the reader without an actionable check.",
                    falsifiable_reader_test="Check whether a reader following the table's advice can locate the exact matching section/theorem in the paper.",
                    downstream_ripple_node_ids=[orph.node_id],
                    evidence_source_ids=["MH-ATTENTION-01-DECISION-MATRIX-AND-REGIME-CROSSOVER"],
                )
            )

        # 3. Redundancy / defensive disclaimer consolidation
        for idx, r0 in enumerate(redundancies, 1):
            interventions.append(
                EditorialInterventionRecord(
                    intervention_id=f"INT-REDUND-{idx:02d}",
                    anchor_node_id=r0["node_a"],
                    anchor_page=r0["page_a"],
                    recommended_strategy="reorder_or_reexample",
                    alternatives_considered=["keep_original", "reorder_or_reexample", "figure_carries_explanation"],
                    provenance="editorial_suggestion",
                    reader_distinction_needed=f"Replace repeated restatement ('{r0['sample_phrase']}...') across {r0['node_a']} and {r0['node_b']} with one decisive demonstration + crisp forward pointer.",
                    most_likely_misunderstanding="Over-trimming could drop a necessary scope qualifier if it only appeared in the deleted repeat.",
                    falsifiable_reader_test="Verify all scope conditions remain stated once at the primary claim and test whether readers still answer transfer questions accurately with shorter prose.",
                    downstream_ripple_node_ids=[r0["node_a"], r0["node_b"]],
                    evidence_source_ids=["DSS-classics_134-intro_total_words", "MH-RESNET-01-ELIMINATE-OBVIOUS-EXPLANATION"],
                )
            )

        for idx, d0 in enumerate(defensive, 1):
            interventions.append(
                EditorialInterventionRecord(
                    intervention_id=f"INT-DEF-{idx:02d}",
                    anchor_node_id=d0["node_id"],
                    anchor_page=d0["page"],
                    recommended_strategy="reorder_or_reexample",
                    alternatives_considered=["keep_original", "reorder_or_reexample"],
                    provenance="editorial_suggestion",
                    reader_distinction_needed=f"Replace defensive disclaimer ('{d0['phrase']}') with exact delivery object, comparison class, condition, and counterexample.",
                    most_likely_misunderstanding="Stripping a defensive clause carelessly can accidentally broaden the theorem's claimed scope.",
                    falsifiable_reader_test="Have an isolated reader state the exact boundary where the result stops applying; expect equal or better boundary precision without defensive boilerplate.",
                    downstream_ripple_node_ids=[d0["node_id"]],
                    evidence_source_ids=["MH-HOGSGAARD-2023-SHARP-NEGATIVE-AND-SINGLE-MECHANISM-KEY"],
                )
            )

        if abrupt_ending and end_node is not None:
            interventions.append(
                EditorialInterventionRecord(
                    intervention_id="INT-END-01",
                    anchor_node_id=end_node.id,
                    anchor_page=end_node.anchor.pdf_page if end_node.anchor else None,
                    recommended_strategy="structural_rewrite",
                    alternatives_considered=["keep_original", "structural_rewrite"],
                    provenance="editorial_suggestion",
                    reader_distinction_needed="Close the manuscript with a concrete practitioner decision boundary and actionable diagnostic rather than stopping mid-example.",
                    most_likely_misunderstanding="Adding a generic summary paragraph wastes space without giving a falsifiable takeaway.",
                    falsifiable_reader_test="After full read, ask an isolated reader what single control they would add to their pipeline and what observation would refute their hypothesis.",
                    downstream_ripple_node_ids=[end_node.id],
                    evidence_source_ids=["MH-GAN-01-ROLE-IDENTITY-SYNC"],
                )
            )

        # Always include a clean baseline keep_original option if no mechanical/coherence issues fired
        if not interventions and title_node is not None:
            interventions.append(
                EditorialInterventionRecord(
                    intervention_id="INT-KEEP-01",
                    anchor_node_id=title_node.id,
                    anchor_page=title_node.anchor.pdf_page if title_node.anchor else 1,
                    recommended_strategy="keep_original",
                    alternatives_considered=["keep_original"],
                    provenance="editorial_suggestion",
                    reader_distinction_needed="Original exposition already shows coherent structure and clean definitions; prefer targeted author review over unnecessary rewriting.",
                    most_likely_misunderstanding="Unnecessary stylistic rewriting can introduce subtle semantic drift in an already-clear manuscript.",
                    falsifiable_reader_test="Run blind cold-read transfer tasks on original vs. any proposed edit and keep original unless candidate shows verifiable understanding gain.",
                    downstream_ripple_node_ids=[title_node.id],
                    evidence_source_ids=["DSS-classics_134-abstract_words"],
                )
            )

    unit_ids = [n.id for n in nodes]
    return ExpressionTrace(
        manuscript_sha256=_manuscript_sha(state),
        execution_source="offline_rules_only",
        status="complete" if unit_ids else "partial",
        submitted_units=unit_ids,
        evaluated_units=unit_ids,
        uncovered_units=[],
        narrative_mode=mode,
        narrative_mode_rationale=mode_rationale,
        forward_checkpoints=checkpoints,
        payoff_traces=payoffs,
        defensive_disclaimers=defensive,
        redundant_passages=redundancies,
        abrupt_ending_detected=abrupt_ending,
        coherence_links=coherence_links,
        interventions=interventions,
    )


def load_persisted_evidence_freezes(project_dir: str | None) -> list[dict[str, Any]]:
    """Load persisted upstream evidence freeze records from `{project_dir}/artifacts/v14/frozen_evidence.json`."""
    if not project_dir:
        return []
    from pathlib import Path

    fpath = Path(project_dir) / "artifacts" / "v14" / "frozen_evidence.json"
    if not fpath.is_file():
        return []
    try:
        data = json.loads(fpath.read_text(encoding="utf-8"))
        return data.get("freezes", []) if isinstance(data, dict) else []
    except Exception:
        return []


def save_persisted_evidence_freeze(
    project_dir: str | None,
    *,
    trigger_table: str,
    changed_evidence_ids: list[str],
    clear: bool = False,
) -> list[dict[str, Any]]:
    """Persist upstream evidence freezes so future research-analysis & pipeline runs enforce them."""
    if not project_dir:
        return []
    from pathlib import Path

    v14_dir = Path(project_dir) / "artifacts" / "v14"
    v14_dir.mkdir(parents=True, exist_ok=True)
    fpath = v14_dir / "frozen_evidence.json"
    if clear:
        freezes: list[dict[str, Any]] = []
    else:
        freezes = load_persisted_evidence_freezes(project_dir)
        freezes.append({
            "trigger_table": trigger_table,
            "changed_evidence_ids": sorted(set(changed_evidence_ids)),
        })
    fpath.write_text(json.dumps({"schema_version": "14.0", "freezes": freezes}, indent=2) + "\n", encoding="utf-8")
    return freezes


def clear_persisted_evidence_freezes(project_dir: str | None) -> list[dict[str, Any]]:
    """Remove all persisted upstream evidence freezes cleanly (unblocks dead-ended projects)."""
    return save_persisted_evidence_freeze(
        project_dir,
        trigger_table="manual_clear",
        changed_evidence_ids=[],
        clear=True,
    )


def get_frozen_anchor_node_ids(state: ProjectState) -> tuple[set[str], list[str]]:
    """Return (frozen_anchor_node_ids, frozen_intervention_ids) from persisted upstream evidence freezes."""
    if not load_persisted_evidence_freezes(state.project.project_dir):
        return set(), []
    bundle = build_research_bundle(state, apply_persisted_freezes=True)
    frozen_nodes: set[str] = set()
    frozen_ivs: list[str] = []
    for iv in bundle.expression_track.interventions:
        if iv.frozen_by_upstream_conflict:
            frozen_ivs.append(iv.intervention_id)
            if iv.anchor_node_id:
                frozen_nodes.add(iv.anchor_node_id)
            frozen_nodes.update(nid for nid in iv.downstream_ripple_node_ids if nid)
    return frozen_nodes, frozen_ivs


def build_research_bundle(
    state: ProjectState,
    *,
    external_conjectures: list[dict[str, Any]] | None = None,
    apply_persisted_freezes: bool = True,
) -> ResearchAnalysisBundle:
    """Run unified Science Track + Expression Track pinned to exact live knowledge-table SHA-256."""
    tables = load_knowledge_tables()
    kt_sha = hashlib.sha256(
        json.dumps(tables.model_dump(mode="json"), sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    dec = reconstruct_scientific_decision(state, external_conjectures=external_conjectures)
    expr = analyze_expression_and_coherence(state, decision=dec)
    # The joint result covers a unit only when both tracks evaluated it.
    submitted = list(dict.fromkeys([*dec.submitted_units, *expr.submitted_units]))
    covered = set(dec.evaluated_units).intersection(expr.evaluated_units)
    covered.difference_update(dec.uncovered_units, expr.uncovered_units)
    uncovered = [uid for uid in submitted if uid not in covered]
    truncated = dec.truncation_occurred or expr.truncation_occurred
    complete = bool(submitted) and dec.status == expr.status == "complete" and not uncovered and not truncated
    bundle = ResearchAnalysisBundle(
        manuscript_sha256=dec.manuscript_sha256,
        execution_source="offline_rules_only",
        status="complete" if complete else "partial",
        submitted_units=submitted,
        evaluated_units=[uid for uid in submitted if uid in covered],
        uncovered_units=uncovered,
        truncation_occurred=truncated,
        knowledge_source_version=f"v14.0-tables-{tables.descriptive_style_stats.schema_version}",
        knowledge_source_sha256=kt_sha,
        science_track=dec,
        expression_track=expr,
    )
    if apply_persisted_freezes:
        for fr in load_persisted_evidence_freezes(state.project.project_dir):
            bundle, _ = propagate_evidence_change(
                bundle,
                trigger_table=str(fr.get("trigger_table") or "descriptive_style_stats"),
                changed_evidence_ids=[str(x) for x in (fr.get("changed_evidence_ids") or [])],
                freeze_on_conflict=True,
            )
    return bundle


def propagate_evidence_change(
    bundle: ResearchAnalysisBundle,
    *,
    trigger_table: str,
    changed_evidence_ids: list[str],
    freeze_on_conflict: bool = True,
    before_values: dict[str, Any] | None = None,
    after_values: dict[str, Any] | None = None,
) -> tuple[ResearchAnalysisBundle, DownstreamImpactReport]:
    """Deterministically propagate an upstream knowledge/source change to dependent interventions & prompts.

    Never mutates or overwrites original receipts in-place — returns a fresh updated bundle + diff report.
    """
    changed_set = set(changed_evidence_ids)
    affected_ids: list[str] = []
    frozen_ids: list[str] = []
    updated_interventions: list[EditorialInterventionRecord] = []

    for iv in bundle.expression_track.interventions:
        overlap = sorted(changed_set & set(iv.evidence_source_ids))
        if overlap:
            affected_ids.append(iv.intervention_id)
            if freeze_on_conflict:
                frozen_ids.append(iv.intervention_id)
                updated_interventions.append(
                    iv.model_copy(
                        update={
                            "frozen_by_upstream_conflict": True,
                            "freeze_reason": f"Upstream evidence changed/disputed in {trigger_table}: {', '.join(overlap)}",
                        }
                    )
                )
            else:
                updated_interventions.append(iv)
        else:
            updated_interventions.append(iv)

    prompt_blocks: list[str] = []
    if trigger_table in ("descriptive_style_stats", "corpus_reaudit"):
        prompt_blocks.extend(["format_360_benchmark_prompt_block", "format_reusable_standard_prompt"])
    elif trigger_table == "mechanism_hypotheses":
        prompt_blocks.append("mechanism_seed_bank")
    elif trigger_table == "official_venue_rules":
        prompt_blocks.append("venue_policy_guard")

    new_expr = bundle.expression_track.model_copy(update={"interventions": updated_interventions})
    new_bundle = bundle.model_copy(update={"expression_track": new_expr})
    report = DownstreamImpactReport(
        trigger_table=trigger_table,
        changed_evidence_ids=sorted(changed_set),
        source_version_sha256=bundle.knowledge_source_sha256,
        affected_intervention_ids=affected_ids,
        frozen_intervention_ids=frozen_ids,
        affected_prompt_blocks=prompt_blocks,
        before_after_summary={
            "before": before_values or {},
            "after": after_values or {},
            "affected_count": len(affected_ids),
            "frozen_count": len(frozen_ids),
        },
    )
    return new_bundle, report
