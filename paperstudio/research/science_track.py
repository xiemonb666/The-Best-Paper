"""Science Track — Domain-general scientific decision reconstruction, assumption & symbol auditing,
evidence sufficiency stop-gate, and independent second-path falsification.

Strictly separates `author_verbatim`, `recomputable_corollary`, `external_literature`,
`unverified_conjecture`, and `editorial_suggestion`. Quarantines unverified conjectures so
they never leak into executable edits. Contains ZERO paper-specific hardcoding.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from typing import Any

from paperstudio.models import ProjectState, StructuralNode
from paperstudio.patch.engine import is_comparison

from .models import (
    AssumptionCheck,
    DecisionReconstruction,
    FalsificationVerdict,
    OrphanedAdviceRecord,
    ScientificSufficiencyGate,
    SymbolConflictRecord,
)

_ASSUMPTION_RE = re.compile(
    r"\b(?:assume|assuming|suppose|under\s+(?:the\s+)?(?:condition|assumption|regime|constraint)s?|"
    r"provided\s+that|if\s+and\s+only\s+if|iff\b|for\s+every|for\s+all|whenever|subject\s+to|"
    r"holds\s+when|given\s+that)\b",
    re.I,
)
_BASELINE_RE = re.compile(
    r"\b(?:baseline|compared\s+(?:to|with)|versus|vs\.?|outperforms?|beats?|improves?\s+over|"
    r"standard\s+(?:method|approach|algorithm|training|estimator|batch)|prior\s+(?:work|method|bound)s?|"
    r"existing\s+(?:method|approach|algorithm)s?|non-adaptive|one-batch|fixed-budget)\b",
    re.I,
)
_COST_AXIS_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("sample_or_query_budget", re.compile(r"\b(?:sample\s+complexity|budget|queries?|calls?|draws?|oracle|evaluations?|cost)\b", re.I)),
    ("compute_or_latency", re.compile(r"\b(?:FLOPs?|runtime|latency|memory|throughput|wall-?clock|parallel|sequential\s+operations?)\b", re.I)),
    ("statistical_error_or_risk", re.compile(r"\b(?:MSE|RMSE|risk|regret|error|loss|excess|variance|bias|Wasserstein|TV|KL|accuracy|BLEU|FID)\b", re.I)),
    ("hard_constraint_or_exactness", re.compile(r"\b(?:exact|unbiased|constraint|hard\s+cap|feasible|guarantees?|invariance|conservation)\b", re.I)),
)
_IMPERATIVE_ADVICE_RE = re.compile(
    r"\b(?:shuffle\s+\w+|run\s+a\s+\w+\s+test|replace\s+\w+\s+with|always\s+check|verify\s+by|"
    r"use\s+a\s+copy\s+to\s+test|check\s+whether\s+\w+)\b",
    re.I,
)
_SYMBOL_DEF_RE = re.compile(
    r"(?:\b(?:let|denote|define|write|set|call|where)\s+|\b(?:denoted\s+by|defined\s+as)\s+)"
    r"\$?([A-Za-z](?:_(?:\{[A-Za-z0-9\\,]+\}|[A-Za-z0-9]+))?(?:\^\{?[A-Za-z0-9\\*+-]+\}?)?)\$?",
    re.I,
)
_MATH_TOKEN_RE = re.compile(r"\$([^$]{1,80})\$")
_SUBSCRIPT_SYM_RE = re.compile(r"\b([A-Za-z]_(?:\{[A-Za-z0-9\\,]+\}|[A-Za-z0-9]+))(?:\^\{?[A-Za-z0-9\\*+-]+\}?)?")
_MISSING_EVIDENCE_STRICT_CASE_RE = re.compile(
    r"(?:\b(?:TODO|TBD)\b(?=\s*[:\-\[\(]|\s+(?:insert|add|fill|complete|verify|run|table|figure|proof|result|experiment)\b))"
    r"|(?:\[(?:TODO|TBD|PLACEHOLDER|INSERT\s+[^\]]+)\])",
)
_MISSING_EVIDENCE_PHRASE_RE = re.compile(
    r"\b(?:INSERT\s+(?:TABLE|FIGURE|PROOF|RESULT)|"
    r"PROOF\s+OMITTED\s+WITHOUT\s+REFERENCE|RESULTS?\s+COMING\s+SOON|UNVERIFIED\s+CLAIM|"
    r"EXPERIMENT\s+NOT\s+(?:YET\s+)?RUN|NO\s+BASELINE\s+(?:EVALUATED|TESTED)|"
    r"WE\s+LEAVE\s+THE\s+PROOF\s+TO\s+FUTURE\s+WORK)\b",
    re.I,
)
_TEX_COMMENT_RE = re.compile(r"(?<!\\)%[^\n]*")
_TEX_MACRO_DEF_RE = re.compile(r"\\(?:re)?newcommand\*?\s*\{?\\[A-Za-z@]+\}?[^\n]*")
_CLAIM_STRONG_RE = re.compile(
    r"\b(?:we\s+(?:prove|establish|show|demonstrate|guarantee)|"
    r"achieves?\s+state-of-the-art|strictly\s+outperforms?|always\s+beats?)\b",
    re.I,
)
_EVIDENCE_SUPPORT_RE = re.compile(
    r"(?:\\begin\{proof\}|\bproof\s+of\s+(?:theorem|lemma|proposition|corollary)|"
    r"\btable\s+\d|\bfig(?:ure)?\.?\s*\d|\\begin\{(?:table|figure|tabular)\*?\}|"
    r"\bappendix(?:\s+[A-Z0-9])?|\bsection\s+\d|§\s*\d|\\ref\{|"
    r"\b(?:ablation|empirical\s+results?|experimental\s+results?|evaluated\s+on|measured\s+on)\b)",
    re.I,
)
_PREAMBLE_OR_CONTROL_RE = re.compile(
    r"^\s*(?:\\documentclass\b|\\usepackage\b|\\newtheorem\b|\\(?:re)?newcommand\b|"
    r"\\DeclareMathOperator\b|\\begin\{document\}|\\end\{document\}|\\bibliographystyle\b|\\bibliography\b)",
    re.M,
)


def _is_non_body_node(node: StructuralNode) -> bool:
    """Exclude preamble, comments, bibliography commands, and \\end{document} control blocks."""
    if node.type in ("preamble", "comment", "bibliography"):
        return True
    txt = (node.text or "").strip()
    if not txt:
        return True
    if node.type == "other":
        if txt in (r"\begin{document}", r"\end{document}", r"\appendix"):
            return True
        if _PREAMBLE_OR_CONTROL_RE.search(txt) and len(txt.splitlines()) >= 1:
            non_ctrl = [
                ln.strip()
                for ln in txt.splitlines()
                if ln.strip() and not ln.strip().startswith("%") and not _PREAMBLE_OR_CONTROL_RE.match(ln.strip())
            ]
            if not non_ctrl:
                return True
    return False


def _strip_tex_noise(text: str, is_latex: bool) -> str:
    if not is_latex:
        return text
    no_comments = _TEX_COMMENT_RE.sub("", text)
    no_macros = _TEX_MACRO_DEF_RE.sub("", no_comments)
    return re.sub(r"\\newtheorem\*?\s*\{[^}]*\}(?:\[[^\]]*\])?\{[^}]*\}(?:\[[^\]]*\])?", "", no_macros)


def _root_nodes(state: ProjectState) -> list[StructuralNode]:
    comp_ids = {f.id for f in state.files if is_comparison(f.path)}
    if not comp_ids:
        return list(state.nodes)
    return [n for n in state.nodes if n.anchor.source_file_id not in comp_ids]


def _manuscript_sha(state: ProjectState) -> str:
    files = sorted((f.path, f.sha256) for f in state.files if not is_comparison(f.path))
    return hashlib.sha256(json.dumps(files, ensure_ascii=False).encode("utf-8")).hexdigest()


def _split_sents(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\\$(])", text.strip())
    return [p.strip() for p in parts if len(p.strip().split()) >= 4]


def _detect_symbol_conflicts(nodes: list[StructuralNode]) -> list[SymbolConflictRecord]:
    """Detect structured multi-char math symbols used before definition or redefined with conflicting roles."""
    first_use: dict[str, tuple[str, int | None, str]] = {}
    definitions: dict[str, list[tuple[str, int | None, str]]] = defaultdict(list)

    for idx, node in enumerate(nodes):
        if _is_non_body_node(node):
            continue
        txt = node.text or ""
        page = node.anchor.pdf_page if node.anchor else None
        for m in _SYMBOL_DEF_RE.finditer(txt):
            sym = m.group(1).strip()
            if "_" in sym or "^" in sym or len(sym) >= 2:
                snippet = txt[max(0, m.start() - 25):min(len(txt), m.end() + 75)].strip()
                definitions[sym].append((node.id, page, snippet))
        for math_m in _MATH_TOKEN_RE.finditer(txt):
            inner = math_m.group(1)
            for sm in _SUBSCRIPT_SYM_RE.finditer(inner):
                sym = sm.group(1).strip()
                if sym.startswith(("e_", "i_", "j_", "k_", "n_", "t_")) and len(sym) <= 3:
                    continue
                if sym not in first_use:
                    snippet = txt[max(0, math_m.start() - 30):min(len(txt), math_m.end() + 45)].strip()
                    first_use[sym] = (node.id, page, snippet)
                # Inline `sym = ...` or `sym := ...` counts as definition
                if re.search(rf"{re.escape(sym)}\s*(?::=|\\coloneqq|=)\s*", inner):
                    snippet = txt[max(0, math_m.start() - 20):min(len(txt), math_m.end() + 50)].strip()
                    definitions[sym].append((node.id, page, snippet))

    node_order = {n.id: i for i, n in enumerate(nodes)}
    conflicts: list[SymbolConflictRecord] = []
    for sym, (use_nid, use_pg, use_snip) in sorted(first_use.items()):
        defs = definitions.get(sym, [])
        if not defs:
            # Flag only non-trivial structured symbols (e.g. R^\star_{avg}, Z_{pub}) used >= 1 time with zero definition
            if len(sym) >= 4:
                conflicts.append(
                    SymbolConflictRecord(
                        symbol=sym,
                        first_use_node_id=use_nid,
                        first_use_page=use_pg,
                        issue_kind="undefined_symbol",
                        evidence_snippets=[use_snip],
                    )
                )
            continue
        first_def_nid, first_def_pg, first_def_snip = min(defs, key=lambda d: node_order.get(d[0], 10**9))
        if node_order.get(use_nid, 0) < node_order.get(first_def_nid, 0) - 2:
            conflicts.append(
                SymbolConflictRecord(
                    symbol=sym,
                    first_use_node_id=use_nid,
                    first_use_page=use_pg,
                    definition_node_id=first_def_nid,
                    definition_page=first_def_pg,
                    issue_kind="used_before_definition",
                    evidence_snippets=[use_snip, first_def_snip],
                )
            )
        # Check conflicting multi-section redefinitions (distinct sections with distinct defining nouns)
        if len(defs) >= 2:
            first_d_idx = node_order.get(defs[0][0], 0)
            last_d_idx = node_order.get(defs[-1][0], 0)
            if last_d_idx - first_d_idx >= 8:
                w0 = set(re.findall(r"[a-z]{4,}", defs[0][2].lower()))
                w1 = set(re.findall(r"[a-z]{4,}", defs[-1][2].lower()))
                if w0 and w1 and len(w0 & w1) / max(1, min(len(w0), len(w1))) < 0.2:
                    conflicts.append(
                        SymbolConflictRecord(
                            symbol=sym,
                            first_use_node_id=defs[0][0],
                            first_use_page=defs[0][1],
                            definition_node_id=defs[-1][0],
                            definition_page=defs[-1][1],
                            issue_kind="redefined_with_different_role",
                            evidence_snippets=[defs[0][2], defs[-1][2]],
                        )
                    )
    return conflicts[:25]


def _detect_orphaned_advice(nodes: list[StructuralNode]) -> list[OrphanedAdviceRecord]:
    """Find concrete operational instructions (especially in tables/intros) never backed up later in the paper."""
    full_lower = "\n".join((n.text or "").lower() for n in nodes)
    orphans: list[OrphanedAdviceRecord] = []
    for idx, node in enumerate(nodes):
        if _is_non_body_node(node):
            continue
        txt = node.text or ""
        if node.type != "table" and idx > max(12, len(nodes) // 3):
            continue
        for m in _IMPERATIVE_ADVICE_RE.finditer(txt):
            phrase = m.group(0).strip()
            content_words = [w for w in re.findall(r"[a-z]{4,}", phrase.lower()) if w not in {"test", "check", "with", "that", "this", "from", "into", "copy"}]
            if len(content_words) < 2:
                continue
            # Check whether the rest of the paper (outside this node) mentions the core operation tokens together
            other_text = "\n".join((n.text or "").lower() for j, n in enumerate(nodes) if j != idx)
            if not all(w in other_text for w in content_words[:2]) and phrase.lower() in full_lower:
                snippet = txt[max(0, m.start() - 25):min(len(txt), m.end() + 70)].strip()
                orphans.append(
                    OrphanedAdviceRecord(
                        node_id=node.id,
                        page=node.anchor.pdf_page if node.anchor else None,
                        snippet=snippet,
                        reason=f"Operational instruction {phrase!r} appears without downstream backing procedure or reference.",
                    )
                )
    return orphans[:15]


def check_scientific_sufficiency(state: ProjectState, root_nodes: list[StructuralNode] | None = None) -> ScientificSufficiencyGate:
    """Stop-gate (§7.2): detects papers with genuine missing proofs/baselines/placeholders so the system halts polishing."""
    nodes = root_nodes if root_nodes is not None else _root_nodes(state)
    body_nodes = [n for n in nodes if not _is_non_body_node(n)]
    full_text = "\n\n".join(n.text or "" for n in body_nodes)
    blocking_gaps: list[str] = []
    missing_controls: list[str] = []

    is_latex = state.project.format == "latex"
    clean_text = _strip_tex_noise(full_text, is_latex)
    placeholder_hits = _MISSING_EVIDENCE_STRICT_CASE_RE.findall(clean_text) + _MISSING_EVIDENCE_PHRASE_RE.findall(clean_text)
    if placeholder_hits:
        uniq = sorted({h.strip() for h in placeholder_hits})[:6]
        blocking_gaps.append(f"Unfinished or missing scientific evidence markers detected: {', '.join(uniq)}")

    strong_claims = _CLAIM_STRONG_RE.findall(clean_text)
    structural_evidence_nodes = [n for n in body_nodes if n.type in ("proof", "table", "figure", "algorithm")]
    evidence_markers = _EVIDENCE_SUPPORT_RE.findall(clean_text)
    if strong_claims and not structural_evidence_nodes and len(evidence_markers) == 0:
        blocking_gaps.append(
            f"Strong scientific claims ({len(strong_claims)} hit(s)) present with zero proof, table, figure, or experiment evidence."
        )

    has_baseline = bool(_BASELINE_RE.search(clean_text))
    if not has_baseline and len(clean_text.split()) >= 120:
        missing_controls.append("No explicit baseline or competing reference method identified in manuscript prose.")

    # Detect explicit internal contradiction flagged by scientific claims or unresolved self-contradiction markers
    if re.search(r"\b(?:contradicts?\s+our\s+(?:main\s+)?theorem|numbers?\s+do\s+not\s+match|table\s+\d+\s+is\s+empty)\b", clean_text, re.I):
        blocking_gaps.append("Explicit unresolved internal scientific inconsistency flagged in manuscript text.")

    if blocking_gaps:
        return ScientificSufficiencyGate(
            status="STOP_EVIDENCE_GAP",
            blocking_gaps=blocking_gaps,
            missing_controls=missing_controls,
            should_halt_polishing=True,
            guidance=(
                "STOP POLISHING: Core scientific evidence, proof, or baseline integrity gaps detected. "
                "Resolve the underlying scientific gaps first; narrative polish MUST NOT mask missing evidence."
            ),
        )
    if missing_controls:
        return ScientificSufficiencyGate(
            status="CAUTION_MISSING_CONTROLS",
            blocking_gaps=[],
            missing_controls=missing_controls,
            should_halt_polishing=False,
            guidance="Proceed with exposition analysis while explicitly flagging missing baseline/control comparisons.",
        )
    return ScientificSufficiencyGate(
        status="SUFFICIENT_FOR_EXPOSITION",
        blocking_gaps=[],
        missing_controls=[],
        should_halt_polishing=False,
        guidance="Core evidence anchors and comparative structure detected; eligible for science+expression optimization.",
    )


def reconstruct_scientific_decision(
    state: ProjectState,
    *,
    external_conjectures: list[dict[str, Any]] | None = None,
) -> DecisionReconstruction:
    """Reconstruct the practitioner decision, baselines, cost axes, assumptions, symbol conflicts & stop-gate."""
    nodes = _root_nodes(state)
    body_nodes = [n for n in nodes if not _is_non_body_node(n)]
    full_text = "\n\n".join(n.text or "" for n in body_nodes)

    # 1. Problem decision & strongest baseline (grounded verbatim in manuscript prose)
    early_nodes = [n for n in nodes if n.type in ("abstract", "paragraph", "section", "heading")][:18]
    early_sents = [s for n in early_nodes for s in _split_sents(n.text or "")]
    decision_sent = next(
        (s for s in early_sents if re.search(r"\b(?:question|problem|decide|whether|when\s+does|trade-?off|compare|challenge|goal|task)\b", s, re.I)),
        early_sents[0] if early_sents else "No explicit problem statement detected in manuscript opening.",
    )
    baseline_sent = next(
        (s for s in early_sents if _BASELINE_RE.search(s)),
        "No explicit baseline comparison stated in opening sections; verify against method/experiment sections.",
    )

    # 2. Information, cost, and objective axes
    axes = [name for name, pat in _COST_AXIS_PATTERNS if pat.search(full_text)]

    # 3. Grounded assumptions / scope conditions
    assumptions: list[AssumptionCheck] = []
    for node in body_nodes:
        for s in _split_sents(node.text or ""):
            if _ASSUMPTION_RE.search(s):
                scope: Any = "general"
                if re.search(r"\b(?:for\s+every|for\s+all|if\s+and\s+only\s+if|iff|there\s+exists|almost\s+surely)\b", s, re.I):
                    scope = "quantifier"
                elif re.search(r"\b(?:budget|cap|cost|calls?|samples?|FLOPs?|memory)\b", s, re.I):
                    scope = "budget_or_cost"
                elif re.search(r"\b(?:boundary|endpoint|compact|support|interval|monotone|Lipschitz|bounded)\b", s, re.I):
                    scope = "boundary_condition"
                elif node.type in ("theorem", "proposition", "lemma", "assumption"):
                    scope = "hypothesis"
                assumptions.append(
                    AssumptionCheck(
                        assumption_id=f"ASM-{len(assumptions) + 1:03d}",
                        statement=s[:280],
                        source_node_id=node.id,
                        page=node.anchor.pdf_page if node.anchor else None,
                        scope_type=scope,
                        flip_if_dropped=(
                            f"Dropping or weakening this {scope} condition may invalidate downstream claims referencing node {node.id}."
                        ),
                        provenance="author_verbatim",
                        verified_status="grounded",
                    )
                )
                if len(assumptions) >= 24:
                    break
        if len(assumptions) >= 24:
            break

    symbol_conflicts = _detect_symbol_conflicts(nodes)
    orphaned_advice = _detect_orphaned_advice(nodes)
    sufficiency = check_scientific_sufficiency(state, root_nodes=nodes)

    # Quarantine any external unverified conjectures strictly outside executable manuscript edits
    quarantined = [
        {**c, "provenance": "unverified_conjecture", "quarantined": True}
        for c in (external_conjectures or [])
    ]

    rec = DecisionReconstruction(
        manuscript_sha256=_manuscript_sha(state),
        problem_decision=decision_sent[:320],
        strongest_baseline=baseline_sent[:320],
        information_and_cost_axes=axes,
        assumptions=assumptions,
        symbol_conflicts=symbol_conflicts,
        orphaned_advice=orphaned_advice,
        unverified_conjectures_quarantined=quarantined,
        falsification_verdicts=[],
        sufficiency_gate=sufficiency,
    )
    return run_independent_falsification(rec, state)


def run_independent_falsification(
    decision: DecisionReconstruction,
    state: ProjectState,
) -> DecisionReconstruction:
    """Independent second-path falsification verifying every assumption anchor and quarantining unverified claims."""
    nodes_by_id = {n.id: n for n in _root_nodes(state)}
    verdicts: list[FalsificationVerdict] = []

    for asm in decision.assumptions:
        node = nodes_by_id.get(asm.source_node_id)
        grounded = node is not None and asm.statement[:40].lower() in (node.text or "").lower()
        verdicts.append(
            FalsificationVerdict(
                target_id=asm.assumption_id,
                target_kind="assumption",
                provenance=asm.provenance,
                verdict="confirmed" if grounded else "refuted",
                evidence_pointer=f"node:{asm.source_node_id}#p{asm.page or '?'}",
                rationale=(
                    "Assumption string verified verbatim against primary-manuscript node."
                    if grounded
                    else "Assumption text not found in primary-manuscript anchor; reject from downstream inference."
                ),
            )
        )

    for idx, conj in enumerate(decision.unverified_conjectures_quarantined, 1):
        verdicts.append(
            FalsificationVerdict(
                target_id=str(conj.get("id") or f"CONJ-{idx:03d}"),
                target_kind="equivalence",
                provenance="unverified_conjecture",
                verdict="quarantined_unverified",
                evidence_pointer=str(conj.get("locator") or "none"),
                rationale="Unverified new scientific conjecture quarantined; MUST NOT enter manuscript text before independent proof/code verification.",
            )
        )

    return decision.model_copy(update={"falsification_verdicts": verdicts})
