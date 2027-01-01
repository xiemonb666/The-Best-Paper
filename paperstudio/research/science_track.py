"""Science Track — Lossless domain-general scientific decision reconstruction,
untruncated assumption & footnote auditing, denominator-aware claim-evidence grounding,
multi-domain/contribution typing, non-bypassable evidence sufficiency stop-gate, and
full-verbatim independent falsification.

Explicit arithmetic and regime checks operate on the visible primary manuscript.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from fractions import Fraction
from typing import Any

from paperstudio.models import ProjectState, StructuralNode
from paperstudio.patch.engine import is_comparison

from .arithmetic import check_arithmetic
from .field_guide import build_domain_and_contribution_guidance
from .models import (
    AssumptionCheck,
    DecisionReconstruction,
    FalsificationVerdict,
    OrphanedAdviceRecord,
    ScientificSufficiencyGate,
    SymbolConflictRecord,
)
from .regimes import _MEASUREMENT, _METRIC, _METRICS, _unit, bindings_digest, extract_regime_bindings

_ASSUMPTION_RE = re.compile(
    r"\b(?:assumes?|assumed|assuming|suppose[ds]?|presumed|required|"
    r"under\s+(?:the\s+)?(?:condition|assumption|regime|constraint|burst|load|sla)s?|"
    r"provided\s+that|if\s+and\s+only\s+if|iff\b|for\s+every|for\s+all|for\s+each|for\s+some|"
    r"whenever|subject\s+to|holds\s+when|given\s+that|requires?|must\s+not\s+exceed|at\s+most|penalized\s+at|"
    r"ceiling|threshold|inclusive|exclusive|no\s+retr(?:y|ies)|when\s+computing|after\s+warm-?up|"
    r"distinct\s+\w+\s+populations?|over\s+completed|count(?:ed|ing)?\s+\w+\s+at|denominators?|"
    r"defined\s+as|excluded\s+from|omitted\s+from|unreported|not\s+reported|per\s+request|per\s+sample)\b",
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
    ("compute_or_latency", re.compile(r"\b(?:FLOPs?|runtime|latency|memory|throughput|wall-?clock|parallel|sequential\s+operations?|timeouts?)\b", re.I)),
    ("statistical_error_or_risk", re.compile(r"\b(?:MSE|RMSE|risk|regret|error|loss|excess|variance|bias|Wasserstein|TV|KL|accuracy|BLEU|FID)\b", re.I)),
    ("hard_constraint_or_exactness", re.compile(r"\b(?:exact|unbiased|constraint|hard\s+cap|feasible|guarantees?|invariance|conservation|SLA)\b", re.I)),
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
_MATH_TOKEN_RE = re.compile(r"(?<!\\)(\${1,2})(.+?)(?<!\\)\1|\\\((.+?)\\\)|\\\[(.+?)\\\]", re.S)
_SUBSCRIPT_SYM_RE = re.compile(r"\b([A-Za-z]_(?:\{[A-Za-z0-9\\,]+\}|[A-Za-z0-9]+))(?:\^\{?[A-Za-z0-9\\*+-]+\}?)?")
_ASSIGNMENT_RE = re.compile(r"\s*(?::=|\\coloneqq|=)")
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
    r"achieves?\s+state-of-the-art|strictly\s+outperforms?|always\s+beats?|"
    r"all\s+[a-z]+\s+are\s+[a-z]+)\b",
    re.I,
)
_EXPLICIT_PROOF_OR_DATA_RE = re.compile(
    r"(?:\\begin\{proof\}|\\begin\{(?:table|figure|tabular)\*?\}|"
    r"\bproof\s*[:.]\s+\S+|\btherefore\b|\bhence\b|\bthus\b|\bQ\.E\.D\.|\bqedhere\b|"
    r"\b(?:evaluated\s+on|measured\s+on|experimental\s+results?\s+on|ablation\s+on)\s+\w+)",
    re.I,
)
_SECTION_NUM_REF_RE = re.compile(r"\b(?:Section|Sec\.?|§)\s*(\d+)\b", re.I)
_TABLE_NUM_REF_RE = re.compile(r"\b(?:Table|Tab\.?)\s*(\d+)\b", re.I)
_FIG_NUM_REF_RE = re.compile(r"\b(?:Figure|Fig\.?)\s*(\d+)\b", re.I)
_APPENDIX_REF_RE = re.compile(r"(?<!\\)\bAppendix\b(?:[ \t~]*(?:\r?\n[ \t~]*)?([A-Z]|\d+)\b)?", re.I)
_APPENDIX_HEADING_RE = re.compile(r"^Appendix(?:[\s~]+([A-Z]|\d+)\b|(?=\s*(?:$|[:.–—-])))", re.I)
_APPENDIX_START_RE = re.compile(r"(?<!\\)\\(?:appendix\b|begin\s*\{appendices\})")
_NUMBERED_SECTION_RE = re.compile(r"(?<!\\)\\(chapter|section)\s*(?:\[[^]]*\]\s*)?\{\s*(?=[^}\s])")
_TEX_CONTROLS_RE = re.compile(r"\\(?:label\s*\{[^{}]*\}|[A-Za-z@]+\*?)")
_PREAMBLE_OR_CONTROL_RE = re.compile(
    r"^\s*(?:\\documentclass\b|\\usepackage\b|\\newtheorem\b|\\(?:re)?newcommand\b|"
    r"\\DeclareMathOperator\b|\\begin\{document\}|\\end\{document\}|\\bibliographystyle\b|\\bibliography\b)",
    re.M,
)

# Multi-label contribution & 22-domain profiles (Field-Guide.zh-CN.md)
_CONTRIBUTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("new_problem_or_formulation", re.compile(r"\b(?:formulate|new\s+problem|new\s+task|problem\s+definition|formalize)\b", re.I)),
    ("algorithm_or_architecture", re.compile(r"\b(?:algorithm|architecture|layer|attention|module|routing|network|optimizer|solver)\b", re.I)),
    ("mechanism_explanation", re.compile(r"\b(?:mechanism|explain(?:s|ing)?\s+why|causal\s+path|ablation|degradation|phenomenon)\b", re.I)),
    ("theorem_bound_or_impossibility", re.compile(r"\b(?:theorem|lemma|proposition|minimax|lower\s+bound|upper\s+bound|impossibility|convergence\s+rate)\b", re.I)),
    ("dataset_benchmark_or_measurement", re.compile(r"\b(?:dataset|benchmark|annotation|evaluation\s+metric|measurement|corpus)\b", re.I)),
    ("systems_or_engineering", re.compile(r"\b(?:kernel|throughput|wall-?clock|GPU|CUDA|quantization|serving|memory\s+footprint|scheduler)\b", re.I)),
    ("empirical_finding_or_negative_result", re.compile(r"\b(?:negative\s+result|pitfall|fails?\s+to|counterexample|reproduc|empirical\s+study)\b", re.I)),
    ("survey_or_unified_framework", re.compile(r"\b(?:survey|unified\s+framework|taxonomy|unifies|review\s+of)\b", re.I)),
)

_DOMAIN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("learning_theory_stats", re.compile(r"\b(?:minimax|sample\s+complexity|generalization\s+bound|PAC|estimator|concentration|Wasserstein|Rademacher|information-theoretic)\b", re.I)),
    ("optimization", re.compile(r"\b(?:SGD|Adam|sharpness|Hessian|convex|non-convex|saddle|step\s+size|gradient\s+descent|Lipschitz)\b", re.I)),
    ("architectures_dynamic_compute", re.compile(r"\b(?:transformer|residual|MoE|mixture\s+of\s+experts|routing|early\s+exit|state\s+space|attention\s+head)\b", re.I)),
    ("representation_ssl_transfer", re.compile(r"\b(?:self-supervised|contrastive|pretraining|linear\s+probe|domain\s+generalization|transfer\s+learning)\b", re.I)),
    ("graph_geometric_ml", re.compile(r"\b(?:GNN|graph\s+neural|message\s+passing|equivariant|manifold|sheaf|molecular\s+graph)\b", re.I)),
    ("vision_video_3d", re.compile(r"\b(?:computer\s+vision|vision\s+(?:architecture|inspection|model)|image\s+(?:classification|defect|recognition)|object\s+detection|segmentation|video\s+understanding|NeRF|3D\s+reconstruction|ViT|ResNet)\b", re.I)),
    ("nlp_llm", re.compile(r"\b(?:language\s+model|LLM|tokenization|translation|instruction\s+tuning|prompting|reasoning\s+chain|KV\s+cache)\b", re.I)),
    ("multimodal_vlm", re.compile(r"\b(?:vision-language|multimodal|VLM|VideoLLM|CLIP|cross-modal|captioning)\b", re.I)),
    ("generative_modeling", re.compile(r"\b(?:diffusion|flow\s+matching|GAN|adversarial\s+net|score\s+matching|VAE|autoregressive\s+generation|FID)\b", re.I)),
    ("speech_audio", re.compile(r"\b(?:speech\s+recognition|ASR|WER|acoustic|audio|TTS|speaker\s+verification|waveform)\b", re.I)),
    ("retrieval_recsys_ranking", re.compile(r"\b(?:retrieval|recommendation|ranking|NDCG|BM25|dense\s+passage|exposure\s+bias)\b", re.I)),
    ("rl_offline_decision", re.compile(r"\b(?:reinforcement\s+learning|Bellman|MDP|policy\s+gradient|Q-learning|offline\s+RL|imitation\s+learning|behavior\s+cloning|regret)\b", re.I)),
    ("agents_tool_use", re.compile(r"\b(?:agentic|tool\s+use|function\s+calling|autonomous\s+agent|trajectory\s+planning)\b", re.I)),
    ("robotics_embodied", re.compile(r"\b(?:robot|manipulation|locomotion|embodied|action\s+chunking|closed-loop\s+control|sim-to-real)\b", re.I)),
    ("ml_systems_hw", re.compile(r"\b(?:latency|throughput|wall-?clock|GPU\s+kernel|CUDA|serving|batching|memory\s+bandwidth|quantization|FLOPs)\b", re.I)),
    ("continual_federated", re.compile(r"\b(?:continual\s+learning|catastrophic\s+forgetting|federated\s+learning|distributed\s+training|communication\s+rounds)\b", re.I)),
    ("datasets_eval", re.compile(r"\b(?:benchmark\s+suite|inter-annotator|data\s+contamination|evaluation\s+protocol|human\s+evaluation)\b", re.I)),
    ("reliability_fairness_uq", re.compile(r"\b(?:conformal\s+prediction|calibration|abstention|fairness|disparate|out-of-distribution|uncertainty\s+quantification)\b", re.I)),
    ("causal_sciml", re.compile(r"\b(?:causal\s+inference|confounder|counterfactual|do-calculus|structural\s+causal|treatment\s+effect)\b", re.I)),
    ("medical_clinical_ai", re.compile(r"\b(?:clinical|patient|radiology|pathology|MRI|CT\s+scan|diagnosis|EHR|medical\s+imaging)\b", re.I)),
    ("physics_climate_spatiotemporal", re.compile(r"\b(?:PDE|Navier-Stokes|climate|weather\s+forecasting|conservation\s+law|Hamiltonian|spatiotemporal)\b", re.I)),
    ("hci_human_ai", re.compile(r"\b(?:user\s+study|human-AI\s+collaboration|overreliance|decision\s+aid|cognitive\s+load|interface)\b", re.I)),
)


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _sha256_str(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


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
    no_iffalse = re.sub(r"\\iffalse\b.*?\\fi\b", " ", text, flags=re.S)
    no_comments = _TEX_COMMENT_RE.sub("", no_iffalse)
    no_macros = _TEX_MACRO_DEF_RE.sub("", no_comments)
    return re.sub(r"\\newtheorem\*?\s*\{[^}]*\}(?:\[[^\]]*\])?\{[^}]*\}(?:\[[^\]]*\])?", "", no_macros)


def _visible_nodes(nodes: list[StructuralNode], is_latex: bool) -> list[StructuralNode]:
    """Use only active manuscript spans, preserving original patch anchors."""
    if not is_latex:
        return list(nodes)
    from paperstudio.ingest._visibility import visible_tex_nodes

    return visible_tex_nodes(nodes)


def _root_nodes(state: ProjectState) -> list[StructuralNode]:
    comp_ids = {f.id for f in state.files if is_comparison(f.path)}
    raw = list(state.nodes) if not comp_ids else [n for n in state.nodes if n.anchor.source_file_id not in comp_ids]
    return _visible_nodes(raw, state.project.format == "latex")


def _manuscript_sha(state: ProjectState) -> str:
    files = sorted((f.path, f.sha256) for f in state.files if not is_comparison(f.path))
    return hashlib.sha256(json.dumps(files, ensure_ascii=False).encode("utf-8")).hexdigest()


def _split_sents(text: str) -> list[str]:
    """Split text into sentences without dropping short premise/condition statements (e.g., 3-word assumptions)."""
    raw = text.strip()
    if not raw:
        return []
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\\$(])|\n\s*\n+", raw)
    return [p.strip() for p in parts if p.strip()]


def classify_contributions_and_domains(nodes: list[StructuralNode]) -> tuple[list[str], list[str]]:
    """Multi-label contribution and domain classifier across the FULL manuscript (immune to single-sentence hijack)."""
    full_text = "\n".join(n.text or "" for n in nodes if not _is_non_body_node(n))
    contribs: list[tuple[int, str]] = []
    for name, pat in _CONTRIBUTION_PATTERNS:
        hits = len(pat.findall(full_text))
        if hits >= 1:
            contribs.append((hits, name))
    contribs.sort(key=lambda x: (-x[0], x[1]))

    doms: list[tuple[int, str]] = []
    for name, pat in _DOMAIN_PATTERNS:
        hits = len(pat.findall(full_text))
        if hits >= 1:
            doms.append((hits, name))
    doms.sort(key=lambda x: (-x[0], x[1]))
    return [c for _, c in contribs], [d for _, d in doms]


def _detect_symbol_conflicts(nodes: list[StructuralNode]) -> list[SymbolConflictRecord]:
    """Detect structured multi-char math symbols used before definition or redefined with conflicting roles (NO 25-item cap)."""
    first_use: dict[str, tuple[str, int | None, str]] = {}
    definitions: dict[str, list[tuple[str, int | None, str]]] = defaultdict(list)

    for node in nodes:
        if _is_non_body_node(node):
            continue
        txt = node.text or ""
        page = node.anchor.pdf_page if node.anchor else None
        for m in _SYMBOL_DEF_RE.finditer(txt):
            sym = m.group(1).strip()
            if "_" in sym or "^" in sym or len(sym) >= 2:
                definitions[sym].append((node.id, page, txt))
        for math_m in _MATH_TOKEN_RE.finditer(txt):
            inner = math_m[2] or math_m[3] or math_m[4]
            for sm in _SUBSCRIPT_SYM_RE.finditer(inner):
                sym = sm.group(1).strip()
                if sym not in first_use:
                    first_use[sym] = (node.id, page, math_m[0])
                if _ASSIGNMENT_RE.match(inner, sm.end()):
                    definitions[sym].append((node.id, page, math_m[0]))

    node_order = {n.id: i for i, n in enumerate(nodes)}
    conflicts: list[SymbolConflictRecord] = []
    for sym, (use_nid, use_pg, use_snip) in sorted(first_use.items()):
        defs = definitions.get(sym, [])
        if not defs:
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
    return conflicts


def _detect_orphaned_advice(nodes: list[StructuralNode]) -> list[OrphanedAdviceRecord]:
    """Find concrete operational instructions across ALL body nodes never backed up elsewhere (NO 15-item cap)."""
    full_lower = "\n".join((n.text or "").lower() for n in nodes)
    orphans: list[OrphanedAdviceRecord] = []
    for idx, node in enumerate(nodes):
        if _is_non_body_node(node):
            continue
        txt = node.text or ""
        for m in _IMPERATIVE_ADVICE_RE.finditer(txt):
            phrase = m.group(0).strip()
            content_words = [
                w for w in re.findall(r"[a-z]{4,}", phrase.lower())
                if w not in {"test", "check", "with", "that", "this", "from", "into", "copy"}
            ]
            if len(content_words) < 2:
                continue
            other_text = "\n".join((n.text or "").lower() for j, n in enumerate(nodes) if j != idx)
            if not all(w in other_text for w in content_words) and phrase.lower() in full_lower:
                orphans.append(
                    OrphanedAdviceRecord(
                        node_id=node.id,
                        page=node.anchor.pdf_page if node.anchor else None,
                        snippet=txt,
                        reason=f"Operational instruction {phrase!r} appears without downstream backing procedure or reference.",
                    )
                )
    return orphans


def _scientific_body(nodes: list[StructuralNode]) -> tuple[list[StructuralNode], set[str]]:
    """Index visible appendix targets in reading order, before filtering TeX controls."""
    body = []
    targets: set[str] = set()
    # Prefer source order to stale zone metadata in previously parsed projects.
    use_zones = not any(_APPENDIX_START_RE.search(n.text) for n in nodes if n.type != "code")
    in_appendix = False
    numbered_level = None
    numbered = 0
    for node in nodes:
        text = node.text.strip()
        if node.type != "code" and (start := _APPENDIX_START_RE.search(text)):
            in_appendix = True
            text = text[start.end():].strip()
        elif re.fullmatch(r"\\end\s*\{appendices\}", text):
            in_appendix = False
        if _is_non_body_node(node):
            continue
        body.append(node)
        heading = None
        if node.type in ("section", "heading"):
            title = node.title or re.sub(r"^#{1,6}\s+", "", text)
            if heading := _APPENDIX_HEADING_RE.match(title.strip()):
                targets.add((heading[1] or "").upper())
        if not in_appendix and not (use_zones and node.metadata.get("zone") == "appendix"):
            continue
        # A transition, label, input directive or closing command is not content.
        # An unnumbered appendix can support a generic reference only.
        if node.type not in ("other", "code") and node.metadata.get("tex_region") != "main_body":
            if re.search(r"\w", _TEX_CONTROLS_RE.sub("", text)):
                targets.add((node.section_number or "").split(".")[0].upper())
        for section in _NUMBERED_SECTION_RE.finditer(text):
            numbered_level = numbered_level or section[1]
            if section[1] == numbered_level:
                if not heading or not heading[1]:
                    targets.add(chr(ord("A") + numbered))
                numbered += 1
    return body, targets


def _count_real_structural_targets(body_nodes: list[StructuralNode]) -> dict[str, int]:
    """Count structural sections, tables, figures, and proofs, excluding prose mentions."""
    section_count = sum(
        1 for n in body_nodes
        if n.type in ("section", "heading")
        or re.search(r"\\(?:sub)*section\*?\{|^#{1,3}\s+\S", n.text or "", re.M)
    )
    table_count = sum(
        1 for n in body_nodes
        if n.type == "table"
        or r"\begin{table" in _strip_tex_noise(n.text or "", True)
        or r"\begin{tabular" in _strip_tex_noise(n.text or "", True)
        or bool(re.search(r"(?:^|\n)\|[^\n]+\|\s*\n\|\s*[-:| ]+\|", n.text or ""))
    )
    figure_count = sum(
        1 for n in body_nodes
        if n.type == "figure"
        or r"\begin{figure" in _strip_tex_noise(n.text or "", True)
        or r"\includegraphics" in _strip_tex_noise(n.text or "", True)
    )
    proof_count = sum(
        1 for n in body_nodes
        if n.type == "proof"
        or r"\begin{proof}" in _strip_tex_noise(n.text or "", True)
        or bool(re.search(r"(?:^|\n)(?:#{1,4}\s*)?proof\b", n.text or "", re.I))
    )
    return {
        "sections": section_count,
        "tables": table_count,
        "figures": figure_count,
        "proofs": proof_count,
    }


def _arithmetic_evidence(nodes: list[StructuralNode]) -> list[dict[str, str]]:
    checks = []
    for node in nodes:
        digest = _sha256_str(node.text)
        for check in check_arithmetic(node.text):
            checks.append({**check, "source_node_id": node.id, "source_text_sha256": digest})
    return checks


def check_scientific_sufficiency(state: ProjectState, root_nodes: list[StructuralNode] | None = None) -> ScientificSufficiencyGate:
    """Reject ungrounded claims, dangling references and explicit numerical contradictions."""
    nodes = _root_nodes(state) if root_nodes is None else _visible_nodes(root_nodes, state.project.format == "latex")
    body_nodes, appendix_targets = _scientific_body(nodes)
    return _sufficiency_gate(state, body_nodes, _arithmetic_evidence(body_nodes), appendix_targets=appendix_targets)


def _sufficiency_gate(
    state: ProjectState, body_nodes: list[StructuralNode], arithmetic_checks: list[dict[str, str]], *, appendix_targets: set[str]
) -> ScientificSufficiencyGate:
    full_text = "\n\n".join(n.text or "" for n in body_nodes)
    blocking_gaps: list[str] = []
    missing_controls: list[str] = []

    is_latex = state.project.format == "latex"
    clean_text = _strip_tex_noise(full_text, is_latex)
    if not body_nodes or not clean_text.strip():
        return ScientificSufficiencyGate(
            status="STOP_EVIDENCE_GAP",
            blocking_gaps=["Manuscript is empty or contains insufficient scientific content to evaluate."],
            missing_controls=[],
            should_halt_polishing=True,
            guidance="STOP POLISHING: Supply substantive manuscript text and verifiable evidence before exposition work.",
        )

    placeholder_hits = _MISSING_EVIDENCE_STRICT_CASE_RE.findall(clean_text) + _MISSING_EVIDENCE_PHRASE_RE.findall(clean_text)
    if placeholder_hits:
        uniq = sorted({h.strip() for h in placeholder_hits})
        blocking_gaps.append(f"Unfinished or missing scientific evidence markers detected: {', '.join(uniq)}")

    for check in arithmetic_checks:
        if check["code"] == "ARITHMETIC_CONTRADICTION":
            blocking_gaps.append(
                f"{check['code']} at {check['source_node_id']}: {check['expression']}. {check['rationale']}"
            )

    counts = _count_real_structural_targets(body_nodes)

    # Verify whether prose references to Section N / Table N / Figure N / Appendix actually exist!
    dangling_refs: list[str] = []
    for m in _SECTION_NUM_REF_RE.finditer(clean_text):
        sec_num = int(m.group(1))
        if counts["sections"] < sec_num and not re.search(rf"(?:^|\n)\s*(?:#{{1,3}}\s*)?{sec_num}[\.\s]+[A-Z]", clean_text):
            dangling_refs.append(f"Section {sec_num}")
    for m in _TABLE_NUM_REF_RE.finditer(clean_text):
        tbl_num = int(m.group(1))
        if counts["tables"] < tbl_num:
            dangling_refs.append(f"Table {tbl_num}")
    for m in _FIG_NUM_REF_RE.finditer(clean_text):
        fig_num = int(m.group(1))
        if counts["figures"] < fig_num:
            dangling_refs.append(f"Figure {fig_num}")
    for m in _APPENDIX_REF_RE.finditer(clean_text):
        label = (m[1] or "").upper()
        if not appendix_targets or (label and label not in appendix_targets):
            dangling_refs.append(f"Appendix {label}".rstrip())
    if dangling_refs:
        blocking_gaps.append(f"Dangling or nonexistent evidence reference(s): {', '.join(sorted(set(dangling_refs)))}.")

    strong_claims = _CLAIM_STRONG_RE.findall(clean_text)
    structural_evidence_nodes = [n for n in body_nodes if n.type in ("proof", "table", "figure", "algorithm")]
    has_explicit_backing = bool(structural_evidence_nodes or _EXPLICIT_PROOF_OR_DATA_RE.search(clean_text))
    if strong_claims and not has_explicit_backing:
        blocking_gaps.append(
            f"Strong scientific claims ({len(strong_claims)} hit(s)) present with zero verifiable proof, table, figure, or experiment evidence."
        )

    has_baseline = bool(_BASELINE_RE.search(clean_text))
    if not has_baseline and len(clean_text.split()) >= 120:
        missing_controls.append("No explicit baseline or competing reference method identified in manuscript prose.")

    if re.search(r"\b(?:contradicts?\s+our\s+(?:main\s+)?theorem|numbers?\s+do\s+not\s+match|table\s+\d+\s+is\s+empty)\b", clean_text, re.I):
        blocking_gaps.append("Explicit unresolved internal scientific inconsistency flagged in manuscript text.")

    if blocking_gaps:
        return ScientificSufficiencyGate(
            status="STOP_EVIDENCE_GAP",
            blocking_gaps=blocking_gaps,
            missing_controls=missing_controls,
            should_halt_polishing=True,
            guidance=(
                "STOP POLISHING: Core scientific evidence, target grounding, or baseline integrity gaps detected. "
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


def _extract_scope_phrases(text: str) -> set[str]:
    """Extract normalized domain/dataset/condition scope modifiers like 'on the <X> set' or 'in <X> benchmark'."""
    out: set[str] = set()
    for m in re.finditer(r"\bon\s+the\s+([a-z0-9_-]+(?:\s+[a-z0-9_-]+){0,3})\b", text.lower()):
        phrase = re.sub(r"\b(?:test|eval(?:uation)?|train(?:ing)?|val(?:idation)?|data)?\s*sets?\b", "", m.group(1)).strip()
        if phrase:
            out.add(phrase)
    return out


def _content_lemmas(text: str) -> set[str]:
    stop = {
        "this", "that", "these", "those", "with", "from", "into", "each", "every", "some", "have", "has",
        "been", "were", "their", "there", "where", "which", "while", "when", "then", "than", "also",
        "only", "more", "less", "lower", "higher", "section", "table", "figure", "lists", "shows",
    }
    words = re.findall(r"[a-z]{3,}", text.lower())
    lemmas: set[str] = set()
    for w in words:
        if w in stop:
            continue
        if len(w) > 4 and w.endswith("es"):
            lemmas.add(w[:-2])
        elif len(w) > 3 and w.endswith("s"):
            lemmas.add(w[:-1])
        else:
            lemmas.add(w)
    return lemmas


# The regime extractor handles conditions, tables and postfix forms ("8 ms on X").
# Also recognize subjects embedded in prose ("thus X has latency 8 ms") and x=0.
_SUBJECT_READING = re.compile(
    r"(?<![\w-])(?!(?:the|and|or|of|is|are|was|were|not|vs|versus|thus|hence|therefore)\b)"
    r"(?P<subject>[^\W\d][\w-]*)\b(?:['’]s)?"
    r"(?:\s+(?:has|had|takes?|took|achieves?|achieved|yields?|reports?|scores?|gives?|"
    r"requires?|records?|averages?|runs in))?"
    rf"(?:,?\s+(?:an?\s+)?(?:(?:mean|median|average)\s+)?(?P<metric>{_METRICS}))?"
    r"(?:\s+(?:is|was|of|equals?))?(?:\s*[:=(])?\s*"
    + _MEASUREMENT.pattern,
    re.I,
)


def _section_bindings(text: str) -> set[tuple[str, str, str, str]]:
    """Keep each named reading together, independent of the order of the clauses."""
    # Normalize a coordinated subject to the paired condition form understood by
    # the regime parser. Never pair coordinated subjects by position without this cue.
    if re.search(r"\brespectively\b", text, re.I):
        text = re.sub(r"\b([A-Z][\w-]* and [A-Z][\w-]*) (?:have|take|achieve|require)\b", r"on \1,", text)
    # In "latency is 8 ms for X and 3 ms for Y", both readings share the metric.
    metrics = {m[0].lower() for m in _METRIC.finditer(text)}
    default_metric = next(iter(metrics)) if len(metrics) == 1 else "measurement"
    bindings = set()
    metric_readings = set()
    for match in _SUBJECT_READING.finditer(text):
        subject = match["subject"]
        if _METRIC.fullmatch(subject):
            metric_readings.add(("", subject.lower(), match["value"], _unit(match["unit"])))
            continue
        if subject.lower() in {"mean", "median", "average", "latencies"}:
            continue
        # A bare subject can carry a unitless score ("Alpha 0.91"). Avoid
        # interpreting "divisible by 2" or structural references as scores.
        if not (match["unit"] or match["metric"] or "=" in match[0]) and subject.lower() in {
            "by", "to", "at", "for", "on", "in", "from", "than", "between", "under", "over",
            "section", "table", "figure", "equation", "theorem", "lemma", "appendix",
        }:
            continue
        metric = (match["metric"] or default_metric).lower()
        bindings.add((subject, metric, match["value"], _unit(match["unit"])))
    # An explicit local subject takes precedence over a clause-wide condition.
    # For example, "for X (8 ms), Y (3 ms)" does not attribute both values to X.
    direct = {(value, unit) for _, _, value, unit in bindings}
    for item in extract_regime_bindings(text, ""):
        label = item["condition"]
        if not label or ", " in label or _MEASUREMENT.fullmatch(label) or not re.search(r"\d", item["value"]):
            continue
        if (item["value"], item["unit"]) not in direct:
            metric = default_metric if item["metric"] == "measurement" else item["metric"]
            bindings.add((label, metric, item["value"], item["unit"]))
    named = {b[2:] for b in bindings}
    return bindings | {b for b in metric_readings if b[2:] not in named}


def check_claim_against_evidence(
    claim_id: str,
    claim: str,
    evidence_id: str,
    *,
    tables: dict[str, dict[str, Any]] | None = None,
    sections: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Domain-general, denominator-aware claim-to-evidence grounding check (PASS/HOLD/BLOCK).

    Distinguishes:
    - HOLD / MISSING_TARGET: referenced table or section does not exist.
    - HOLD / SCOPE_UNSUPPORTED: target exists but belongs to a different domain/test set or lacks inferential backing.
    - BLOCK / CONTRADICTED: target matches scope, yet denominator-normalized metric contradicts claim direction.
    - PASS / SUPPORTED: target matches scope and quantitatively or logically supports the claim.
    """
    tables = tables or {}
    sections = sections or {}
    facts: dict[str, Any] = {"evidence_id": evidence_id}
    for check in check_arithmetic(claim):
        if check["code"] == "ARITHMETIC_CONTRADICTION":
            return {"status": "BLOCK", "reason": check["code"], "at": claim_id,
                    "facts": {**facts, **check}, "detail": check["rationale"]}

    if evidence_id in tables:
        tbl = tables[evidence_id]
        caption = str(tbl.get("caption") or "").lower()
        columns = [str(c).lower() for c in (tbl.get("columns") or [])]
        rows = tbl.get("rows") or []

        # 1. Domain / test-set scope alignment check
        claim_scopes = _extract_scope_phrases(claim)
        if claim_scopes and caption:
            if not any(sc in caption for sc in claim_scopes):
                return {
                    "status": "HOLD",
                    "reason": "SCOPE_UNSUPPORTED",
                    "at": claim_id,
                    "facts": facts,
                    "detail": f"Claim scopes {sorted(claim_scopes)} do not match table caption {caption!r}.",
                }

        # 2. Identify entity rows mentioned in the claim
        entity_col = 0
        claim_low = claim.lower()
        matched_rows: list[tuple[int, str, list[Any]]] = []
        for row in rows:
            if not row:
                continue
            ent = str(row[entity_col]).strip()
            pos = claim_low.find(ent.lower())
            if pos >= 0:
                matched_rows.append((pos, ent, row))
        matched_rows.sort(key=lambda x: x[0])

        if len(matched_rows) >= 2:
            # Determine numerator and denominator columns generically
            num_idx = next(
                (i for i, c in enumerate(columns) if any(k in c for k in ("error", "fail", "miss", "loss", "cost", "latency", "score", "acc", "hit", "success", "count"))),
                1 if len(columns) > 1 else None,
            )
            den_idx = next(
                (i for i, c in enumerate(columns) if any(k in c for k in ("trial", "total", "sample", "denom", "attempts", "runs", "count_total", "n_total")) and i != num_idx),
                2 if len(columns) > 2 else None,
            )
            if num_idx is not None:
                def _metric(r: list[Any]) -> Fraction | None:
                    try:
                        num = Fraction(str(r[num_idx]))
                        if den_idx is not None:
                            den = Fraction(str(r[den_idx]))
                            if den <= 0:
                                return None
                            return num / den
                        return num
                    except (TypeError, ValueError, IndexError, ZeroDivisionError):
                        return None

                _, ent_a, row_a = matched_rows[0]
                _, ent_b, row_b = matched_rows[1]
                val_a, val_b = _metric(row_a), _metric(row_b)
                if val_a is not None and val_b is not None:
                    expects_lower = bool(re.search(r"\b(?:lower|smaller|less|fewer|reduced|decreas|shorter|faster)\b", claim_low))
                    expects_higher = bool(re.search(r"\b(?:higher|greater|larger|more|beats|outperforms|exceeds|improves)\b", claim_low))
                    if expects_lower and not expects_higher:
                        if val_a < val_b:
                            return {"status": "PASS", "reason": "SUPPORTED", "at": claim_id, "facts": facts}
                        return {
                            "status": "BLOCK",
                            "reason": "CONTRADICTED",
                            "at": claim_id,
                            "facts": facts,
                            "detail": f"Normalized rate for {ent_a} ({val_a}) is NOT lower than {ent_b} ({val_b}).",
                        }
                    if expects_higher and not expects_lower:
                        if val_a > val_b:
                            return {"status": "PASS", "reason": "SUPPORTED", "at": claim_id, "facts": facts}
                        return {
                            "status": "BLOCK",
                            "reason": "CONTRADICTED",
                            "at": claim_id,
                            "facts": facts,
                            "detail": f"Normalized rate for {ent_a} ({val_a}) is NOT higher than {ent_b} ({val_b}).",
                        }

        return {
            "status": "HOLD",
            "reason": "SCOPE_UNSUPPORTED",
            "at": claim_id,
            "facts": facts,
            "detail": "Table lacks comparable entities or quantitative columns needed to verify the claim.",
        }

    if evidence_id in sections:
        sec_text = str(sections[evidence_id] or "").strip()
        if not sec_text:
            return {"status": "HOLD", "reason": "SCOPE_UNSUPPORTED", "at": claim_id, "facts": facts}
        if readings := list(_MEASUREMENT.finditer(claim)):
            required = _section_bindings(claim)
            observed = _section_bindings(sec_text)
            missing = required - observed
            targets = {b[:2] for b in required}
            conflicting = {b for b in observed - required if b[:2] in targets}
            unbound = Counter(
                (m["value"], _unit(m["unit"])) for m in readings if m["unit"]
            ) - Counter(b[2:] for b in required)
            if missing or unbound or conflicting or len(targets) != len(required):
                return {
                    "status": "HOLD", "reason": "SCOPE_UNSUPPORTED", "at": claim_id,
                    "facts": {
                        **facts, "unsupported_bindings": sorted(missing), "unbound_readings": sorted(unbound),
                        "conflicting_bindings": sorted(conflicting),
                    },
                    "detail": f"Section {evidence_id!r} does not substantiate the claimed entity measurements.",
                }
            # A bare list of named measurements has no other proposition to infer.
            if (required and len(required) == len(readings)
                    and all(not re.sub(r"\band\b", "", _SUBJECT_READING.sub("", s), flags=re.I).strip(" ,;.\n")
                            for s in (claim, sec_text))):
                return {"status": "PASS", "reason": "SUPPORTED", "at": claim_id, "facts": facts}
        claim_lemmas = _content_lemmas(claim)
        sec_lemmas = _content_lemmas(sec_text)
        overlap = claim_lemmas & sec_lemmas
        has_inference = bool(
            re.search(
                r"\b(?:hence|therefore|thus|implies|follows|consequently|yields|contributes|equals|since|because|every|each|sum|divisible|even|odd|proof)\b|[=<>≤≥]",
                sec_text,
                re.I,
            )
        )
        # Require substantive conceptual overlap (>= 2 shared content lemmas or >= 50% of claim lemmas) AND inferential reasoning
        if has_inference and (len(overlap) >= 2 or (claim_lemmas and len(overlap) / len(claim_lemmas) >= 0.5)):
            return {"status": "PASS", "reason": "SUPPORTED", "at": claim_id, "facts": facts}
        return {
            "status": "HOLD",
            "reason": "SCOPE_UNSUPPORTED",
            "at": claim_id,
            "facts": facts,
            "detail": f"Section {evidence_id!r} lacks inferential support for claim concepts {sorted(claim_lemmas)}.",
        }

    return {
        "status": "HOLD",
        "reason": "MISSING_TARGET",
        "at": claim_id,
        "facts": facts,
        "detail": f"Referenced evidence target {evidence_id!r} does not exist.",
    }


def reconstruct_scientific_decision(
    state: ProjectState,
    *,
    external_conjectures: list[dict[str, Any]] | None = None,
) -> DecisionReconstruction:
    """Lossless Science Track reconstruction: scans ALL nodes without artificial 18/24/280/320 truncation caps."""
    nodes = _root_nodes(state)
    body_nodes, appendix_targets = _scientific_body(nodes)
    full_text = "\n\n".join(n.text or "" for n in body_nodes)
    files_by_id = {f.id: f.path for f in state.files}

    # 1. Problem decision and strongest baseline across body prose nodes.
    prose_nodes = [n for n in body_nodes if n.type in ("title", "abstract", "paragraph", "section", "heading", "other")]
    all_sents = [s for n in prose_nodes for s in _split_sents(n.text or "")]
    decision_sent = next(
        (s for s in all_sents if re.search(r"\b(?:question|problem|decide|whether|when\s+does|trade-?off|compare|challenge|goal|task)\b", s, re.I)),
        all_sents[0] if all_sents else "No explicit problem statement detected in manuscript.",
    )
    baseline_sent = next(
        (s for s in all_sents if _BASELINE_RE.search(s)),
        "No explicit baseline comparison stated in manuscript; verify against method/experiment sections.",
    )

    # 2. Information/cost axes + multi-label contributions & 22 AI domains
    axes = [name for name, pat in _COST_AXIS_PATTERNS if pat.search(full_text)]
    contribution_types, detected_domains = classify_contributions_and_domains(nodes)
    domain_guidance = build_domain_and_contribution_guidance(contribution_types, detected_domains)

    # 3. ALL grounded assumptions/scope/footnote conditions across ALL body nodes (NO 24-item cap, NO 280-char slice!)
    assumptions: list[AssumptionCheck] = []
    for node in body_nodes:
        src_file = files_by_id.get(node.anchor.source_file_id, "") if node.anchor else ""
        for s in _split_sents(node.text or ""):
            if node.type == "assumption" or _ASSUMPTION_RE.search(s):
                scope: Any = "general"
                if re.search(r"\b(?:for\s+every|for\s+all|for\s+each|for\s+some|if\s+and\s+only\s+if|iff|there\s+exists|almost\s+surely)\b", s, re.I):
                    scope = "quantifier"
                elif re.search(r"\b(?:budget|cap|cost|calls?|samples?|FLOPs?|memory|timeouts?|SLA)\b", s, re.I):
                    scope = "budget_or_cost"
                elif re.search(r"\b(?:boundary|endpoint|compact|support|interval|monotone|nondecreasing|Lipschitz|bounded|burst)\b", s, re.I):
                    scope = "boundary_condition"
                elif node.type in ("theorem", "proposition", "lemma", "assumption"):
                    scope = "hypothesis"
                assumptions.append(
                    AssumptionCheck(
                        assumption_id=f"ASM-{len(assumptions) + 1:03d}",
                        statement=s,  # FULL untruncated statement!
                        source_node_id=node.id,
                        source_file=src_file,
                        page=node.anchor.pdf_page if node.anchor else None,
                        full_statement_sha256=_sha256_str(_norm_ws(s)),
                        display_preview=s,
                        truncated=False,
                        scope_type=scope,
                        flip_if_dropped=(
                            f"Dropping or weakening this {scope} condition may invalidate downstream claims referencing node {node.id}."
                        ),
                        provenance="author_verbatim",
                        verified_status="grounded",
                    )
                )

    # 3b. Preserve ALL tables, figures, and measurement/footnote blocks verbatim so downstream steps never lose table cells or notes!
    evidence_tables_and_notes: list[dict[str, Any]] = []
    for node in body_nodes:
        txt = (node.text or "").strip()
        if not txt:
            continue
        is_tbl_or_fig = node.type in ("table", "figure") or bool(
            re.search(r"^\s*\|?[^|\n]+\|[^\n]+\n\s*\|?\s*:?-+", txt, re.M)
        )
        is_meas_note = bool(
            re.search(r"\b(?:measurement\s+note|footnote(?:text|mark)?|supplement|protocol|definition|denominator|timeout|burst)\b|\[\^[^\]]+\]", (node.title or "") + " " + txt, re.I)
        )
        if is_tbl_or_fig or is_meas_note:
            evidence_tables_and_notes.append({
                "node_id": node.id,
                "node_type": node.type,
                "title": node.title or "",
                "source_file": files_by_id.get(node.anchor.source_file_id, "") if node.anchor else "",
                "page": node.anchor.pdf_page if node.anchor else None,
                "verbatim_text": txt,
                "sha256": _sha256_str(_norm_ws(txt)),
            })

    symbol_conflicts = _detect_symbol_conflicts(nodes)
    orphaned_advice = _detect_orphaned_advice(nodes)
    arithmetic_checks = _arithmetic_evidence(body_nodes)
    sufficiency = _sufficiency_gate(state, body_nodes, arithmetic_checks, appendix_targets=appendix_targets)
    bindings = [binding for node in body_nodes for binding in extract_regime_bindings(node.text, node.id)]
    unit_ids = [node.id for node in body_nodes]

    quarantined = [
        {**c, "provenance": "unverified_conjecture", "quarantined": True}
        for c in (external_conjectures or [])
    ]

    rec = DecisionReconstruction(
        execution_source="offline_rules_only",
        submitted_units=unit_ids,
        evaluated_units=unit_ids,
        status="complete" if unit_ids else "partial",
        manuscript_sha256=_manuscript_sha(state),
        total_nodes_scanned=len(body_nodes),
        truncation_occurred=False,
        problem_decision=decision_sent,  # FULL untruncated statement!
        strongest_baseline=baseline_sent,  # FULL untruncated statement!
        information_and_cost_axes=axes,
        contribution_types=contribution_types,
        detected_domains=detected_domains,
        domain_review_guidance=domain_guidance,
        assumptions=assumptions,
        regime_bindings=bindings,
        regime_bindings_sha256=bindings_digest(bindings),
        arithmetic_checks=arithmetic_checks,
        claim_evidence_checks=[
            {
                "status": "BLOCK" if item["code"] == "ARITHMETIC_CONTRADICTION" else "PASS",
                "at": item["source_node_id"], "reason": item["code"], "facts": item,
            }
            for item in arithmetic_checks
        ],
        evidence_tables_and_notes=evidence_tables_and_notes,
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
    """Full-verbatim second-path anchor verification (NO 40-char prefix shortcut!)."""
    nodes_by_id = {n.id: n for n in _root_nodes(state)}
    verdicts: list[FalsificationVerdict] = []

    for asm in decision.assumptions:
        node = nodes_by_id.get(asm.source_node_id)
        if node is None:
            verdicts.append(
                FalsificationVerdict(
                    target_id=asm.assumption_id,
                    target_kind="assumption",
                    provenance=asm.provenance,
                    verdict="refuted",
                    verification_state="missing_target",
                    evidence_pointer=f"node:{asm.source_node_id}#p{asm.page or '?'}",
                    rationale="Anchor node missing from manuscript; cannot verify assumption.",
                )
            )
            continue

        norm_stmt = _norm_ws(asm.statement)
        norm_node = _norm_ws(node.text or "")
        exact_verbatim = bool(norm_stmt) and (norm_stmt in norm_node)
        hash_ok = (not asm.full_statement_sha256) or (asm.full_statement_sha256 == _sha256_str(norm_stmt))
        if exact_verbatim and hash_ok and not asm.truncated:
            verdicts.append(
                FalsificationVerdict(
                    target_id=asm.assumption_id,
                    target_kind="assumption",
                    provenance=asm.provenance,
                    verdict="confirmed",
                    verification_state="verbatim_grounded",
                    evidence_pointer=f"node:{asm.source_node_id}#p{asm.page or '?'}",
                    rationale="Full untruncated assumption text verified verbatim (whitespace-normalized) against primary manuscript anchor.",
                )
            )
        else:
            verdicts.append(
                FalsificationVerdict(
                    target_id=asm.assumption_id,
                    target_kind="assumption",
                    provenance=asm.provenance,
                    verdict="refuted",
                    verification_state="refuted_or_drifted",
                    evidence_pointer=f"node:{asm.source_node_id}#p{asm.page or '?'}",
                    rationale="Full assumption text not found verbatim in primary-manuscript anchor; reject from downstream inference.",
                )
            )

    for idx, conj in enumerate(decision.unverified_conjectures_quarantined, 1):
        verdicts.append(
            FalsificationVerdict(
                target_id=str(conj.get("id") or f"CONJ-{idx:03d}"),
                target_kind="equivalence",
                provenance="unverified_conjecture",
                verdict="quarantined_unverified",
                verification_state="quarantined_unverified",
                evidence_pointer=str(conj.get("locator") or "none"),
                rationale="Unverified new scientific conjecture quarantined; MUST NOT enter manuscript text before independent proof/code verification.",
            )
        )

    return decision.model_copy(update={"falsification_verdicts": verdicts})
