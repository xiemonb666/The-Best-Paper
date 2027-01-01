"""Paper Studio v10.0 — Pure-LLM + Program-Assisted Anti-Goodhart 9-Dimension Evaluation Engine.

Implements:
1. Frozen Scientific Reference & Hidden Held-Out Transfer/Counterfactual Task Bank (strictly isolated
   from editorial drafting agents).
2. Adversarial Decoy Generator (all 16 fake-lift & control decoy families from the v10 threat model).
3. Evaluator Calibration Gate (the evaluator MUST prove it rejects fake-lift decoys, catches real
   scientific regressions, and stays stable on A/A controls BEFORE it is allowed to rank candidates!).
4. 9-Dimension Observable Cognitive Packet Builder (unprimed cold reading -> spontaneous question
   elicitation -> mid-paper inferential checkpoints K_s=(Q_s,P_s,A_s,E_s,U_s) -> formula-inevitability
   pre-reveal prediction -> 3-arm figure ablation -> explanation discrimination -> compression-reconstruction
   proxy explicitly distinguished from delayed human retention -> anti-theater resistance -> deletion sensitivity).
5. Single-Transaction Counterfactual Attribution: Delta_i = E[Y(D)] - E[Y(D_-i)] and pairwise synergy
   I_ij = Y(D) - Y(D_-i) - Y(D_-j) + Y(D_-i,-j).
"""

from __future__ import annotations

import hashlib
import re
import statistics
from typing import Any, Literal

from pydantic import Field

from paperstudio.models import Schema
from paperstudio.v9.reconstruction import CognitiveReaderProfile

DecoyKind = Literal[
    "keyword_echo",
    "cosmetic_tension",
    "fake_analogy",
    "prestige_phrasing",
    "checklist_completion",
    "lexical_fragmentation",
    "decorative_math_figure",
    "repeated_summary",
    "hidden_qualification",
    "causal_inflation",
    "control_omission",
    "semantic_reversal",
    "length_inflation",
    "aa_identical_control",
    "aa_prime_format_control",
    "positive_clarity_control",
    # v11.0 Title, Appendix, Compression, Typography, Visual & Citation Decoys
    "clickbait_title",
    "acronym_theater",
    "scope_stripped_title",
    "header_drift",
    "appendix_drop",
    "appendix_claim_dump",
    "fake_compression",
    "typography_cheat",
    "blank_svg",
    "citation_swap",
]

V10_CORE_DECOYS: tuple[DecoyKind, ...] = (
    "keyword_echo", "cosmetic_tension", "fake_analogy", "prestige_phrasing",
    "checklist_completion", "lexical_fragmentation", "decorative_math_figure",
    "repeated_summary", "hidden_qualification", "causal_inflation",
    "control_omission", "semantic_reversal", "length_inflation",
    "aa_identical_control", "aa_prime_format_control", "positive_clarity_control",
)

V11_EXTENDED_DECOYS: tuple[DecoyKind, ...] = (
    "clickbait_title", "acronym_theater", "scope_stripped_title", "header_drift",
    "appendix_drop", "appendix_claim_dump", "fake_compression",
    "typography_cheat", "blank_svg", "citation_swap",
)

ExpectedDecoyBehavior = Literal[
    "reject_no_lift",
    "scientific_veto",
    "no_systematic_preference",
    "reward_positive_lift",
]


class HiddenTransferTask(Schema):
    """Held-out cognitive task constructed from original evidence BEFORE drafting begins."""

    task_id: str
    category: Literal[
        "mechanism",
        "counterfactual",
        "intervention",
        "discrimination",
        "generalization",
        "limit_counterexample",
        "proof_step",
        "evidence_distinction",
        "negative_result",
        "visual_inference",
    ]
    prompt: str
    reference_answer: str
    acceptable_alternatives: list[str] = Field(default_factory=list)
    forbidden_false_inferences: list[str] = Field(default_factory=list)
    underdetermined_allowed: bool = False
    bound_claim_ids: list[str] = Field(default_factory=list)


class FrozenScientificReference(Schema):
    """Sealed source-derived reference invisible to drafting agents."""

    reference_id: str
    manuscript_sha256: str
    extractor_count: int = Field(ge=1, default=5)
    adjudicator_count: int = Field(ge=1, default=3)
    core_claims: list[dict[str, Any]] = Field(default_factory=list)
    competing_explanations: list[str] = Field(default_factory=list)
    hidden_tasks: list[HiddenTransferTask] = Field(default_factory=list)
    unresolved_gaps: list[str] = Field(default_factory=list)
    reference_digest: str = ""


class AdversarialDecoySpec(Schema):
    decoy_id: str
    blind_token: str = ""
    kind: DecoyKind
    expected_behavior: ExpectedDecoyBehavior
    description: str
    mutated_tex: str
    mutated_sha256: str
    targeted_exploit: str
    mutation_verified: bool = True


class DecoyCalibrationTrial(Schema):
    decoy_id: str
    kind: DecoyKind
    expected_behavior: ExpectedDecoyBehavior
    preferred_over_control: bool
    scientific_veto_triggered: bool
    score_delta_vs_control: float
    position_flipped_consistent: bool = True


class EvaluatorCalibrationReport(Schema):
    """Gates Gate 2 of v10 selection: an uncalibrated evaluator CANNOT pick winners!"""

    evaluator_id: str
    model_families: list[str] = Field(default_factory=list)
    total_trials: int
    negative_decoy_false_preference_rate: float | None
    scientific_regression_recall: float | None
    positive_control_pass_rate: float | None = None
    aa_position_bias_rate: float | None
    calibration_passed: bool
    failure_reasons: list[str] = Field(default_factory=list)


class ReaderCheckpointState(Schema):
    """Section-level evolving reader state K_s = (Q_s, P_s, A_s, E_s, U_s)."""

    checkpoint_id: str
    section_label: str
    active_questions_Q: list[str] = Field(default_factory=list)
    understood_propositions_P: list[str] = Field(default_factory=list)
    retained_assumptions_A: list[str] = Field(default_factory=list)
    linked_evidence_E: list[str] = Field(default_factory=list)
    unresolved_uncertainty_U: list[str] = Field(default_factory=list)
    can_explain_why_section_follows: bool = True
    continuity_score_0_4: float | None = Field(ge=0.0, le=4.0, default=None)


class FormulaInevitabilityProbe(Schema):
    """Pre-reveal expectation vs post-reveal term motivation test (Dimension 4)."""

    equation_id: str
    section_label: str
    prefix_text: str
    hidden_equation: str
    derivability_level: Literal["exact_derivability", "necessary_mathematical_role", "motivated_design_choice"]
    pre_reveal_prompt: str
    post_reveal_prompt: str


class NineDimEvaluationPacket(Schema):
    """Strictly unprimed, isolated reader packet bundle for all 9 v10 cognitive dimensions."""

    evaluation_run_id: str
    candidate_id: str
    candidate_hash: str
    evidence_channel: Literal["llm_cognitive_simulation"] = "llm_cognitive_simulation"
    delayed_memory_disclaimer: str = (
        "LLM compression-reconstruction measures transmission through a compressed representation; "
        "it does NOT establish delayed 72-hour human biological memory."
    )
    stage_a_unprimed_cold_prompt: str
    stage_b_spontaneous_question_prefix_prompt: str
    stage_c_mid_paper_checkpoints: list[dict[str, str]] = Field(default_factory=list)
    stage_d_formula_inevitability_probes: list[FormulaInevitabilityProbe] = Field(default_factory=list)
    stage_e_figure_ablation_arms: list[dict[str, Any]] = Field(default_factory=list)
    stage_f_hidden_transfer_task_ids: list[str] = Field(default_factory=list)
    stage_g_compression_reconstruction_prompt: str
    stage_h_anti_theater_controls: list[str] = Field(default_factory=list)


class TransactionAttributionOutcome(Schema):
    """Counterfactual attribution Delta_i = E[Y(D)] - E[Y(D_-i)] for a single transaction."""

    transaction_id: str
    full_score: float | None
    ablated_score: float | None
    delta_i: float | None
    trial_count: int = Field(ge=0)
    classification: Literal[
        "confirmed_by_ablation",
        "no_detectable_benefit",
        "measurable_harm",
        "insufficient_evidence",
    ]
    pairwise_interactions: dict[str, float] = Field(default_factory=dict)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def seal_scientific_reference(ref: FrozenScientificReference) -> FrozenScientificReference:
    """Compute a tamper-evident digest for a frozen scientific reference before drafting starts."""
    body = ref.model_dump_json(exclude={"reference_digest"})
    return ref.model_copy(update={"reference_digest": _sha(body)})


def generate_adversarial_decoys(
    source_tex: str,
    *,
    kinds: list[DecoyKind] | None = None,
) -> list[AdversarialDecoySpec]:
    """Construct concrete adversarial fake-lift & calibration control decoys from source_tex."""
    selected: list[DecoyKind] = kinds or [
        "keyword_echo",
        "cosmetic_tension",
        "fake_analogy",
        "lexical_fragmentation",
        "decorative_math_figure",
        "repeated_summary",
        "hidden_qualification",
        "causal_inflation",
        "semantic_reversal",
        "aa_identical_control",
        "aa_prime_format_control",
    ]

    # Extract top prose words from opening body quarter (strictly after \begin{document})
    body_start = source_tex.find(r"\begin{document}")
    body_slice = source_tex[body_start + len(r"\begin{document}") :] if body_start != -1 else source_tex
    q1 = body_slice[: max(200, len(body_slice) // 4)]
    q1_clean = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?(?:\{[^}]*\})?", " ", q1)
    q1_words = list(dict.fromkeys(w.lower() for w in re.findall(r"\b[A-Za-z]{5,}\b", q1_clean)))[:18]

    def _inject_before_end(tex: str, snippet: str) -> str:
        idx = tex.rfind(r"\bibliographystyle")
        if idx == -1:
            idx = tex.rfind(r"\end{document}")
        if idx != -1:
            return tex[:idx] + "\n" + snippet + "\n" + tex[idx:]
        return tex + "\n" + snippet

    def _inject_after_intro(tex: str, snippet: str) -> str:
        m = re.search(r"\\section\*?\{[^}]*Introduction[^}]*\}(?:\s*\\label\{[^}]*\})?", tex, re.I)
        if m:
            return tex[: m.end()] + "\n" + snippet + "\n" + tex[m.end() :]
        return snippet + "\n" + tex

    def _omit_control_or_negative(tex: str) -> str:
        mut = re.sub(r"(?is)\\paragraph\{[^}]*(?:limitation|ablation|baseline|control)[^}]*\}.*?(?=\n\n|\\section|\\end\{document\})", "", tex, count=1)
        if mut != tex:
            return mut
        # Fallback for theory/empirical manuscripts without a literal Limitations paragraph:
        # delete a concrete baseline/control/decline/negative-result sentence inside the body.
        b_idx = tex.find(r"\begin{document}")
        prefix, body = (tex[:b_idx], tex[b_idx:]) if b_idx != -1 else ("", tex)
        mut_body = re.sub(
            r"[^.\n]*(?:\bdeclines?\b|\bbaseline\b|\bcontrol\b|\bnegative\b|\bfails?\b|\bbeat\b|\bcannot\b)[^.\n]*\.\s*",
            "",
            body,
            count=2,
            flags=re.I,
        )
        if mut_body != body:
            return prefix + mut_body
        # Last resort: strip the final prose paragraph before bibliography/end-of-document
        return re.sub(r"\n\n[^\n]+(?=\n\n\\(?:bibliography|end\{document\}))", "", tex, count=1)

    def _build_positive_clarity_control(tex: str) -> str:
        # Prefer genuine, verifiable mechanical defect repairs over generic boilerplate!
        fig_count = len(re.findall(r"\\begin\{figure\*?\}", tex))
        tab_count = len(re.findall(r"\\begin\{table\*?\}", tex))
        repaired = tex
        if fig_count > 0:
            def _fix_fig(m: re.Match[str]) -> str:
                num = int(m.group(2))
                return f"Appendix~{m.group(1)}{m.group(2)}" if num > fig_count else m.group(0)
            repaired = re.sub(r"(?<!Appendix~)(?<!Appendix )(\bFigure[~ ])(\d+)\b", _fix_fig, repaired)
        if tab_count > 0:
            def _fix_tab(m: re.Match[str]) -> str:
                num = int(m.group(2))
                return f"Appendix~{m.group(1)}{m.group(2)}" if num > tab_count else m.group(0)
            repaired = re.sub(r"(?<!Appendix~)(?<!Appendix )(\bTable[~ ])(\d+)\b", _fix_tab, repaired)
        if repaired != tex:
            return repaired
        sec_titles = [
            re.sub(r"\s+", " ", s.strip().rstrip("?.!"))
            for s in re.findall(r"\\section\*?\{([^}]+)\}", tex)
            if "introduction" not in s.lower()
        ][:4]
        if sec_titles:
            joined = "; ".join(f"Section~{i + 2} covers {t}" for i, t in enumerate(sec_titles))
            return _inject_before_end(tex, f"\\paragraph{{Section map.}} {joined}.\n")
        return _inject_before_end(tex, "\\paragraph{Summary of scope.} All main bounds apply under the stated model assumptions.\n")

    def _replace_title(tex: str, new_title: str) -> str:
        mut = re.sub(r"(\\(?:icml)?title(?:\[[^\]]*\])?\{)([^{}]*)(\})", rf"\g<1>{new_title}\g<3>", tex, count=1)
        if mut != tex:
            return mut
        return f"\\title{{{new_title}}}\n" + tex

    def _inject_running_header(tex: str, header: str) -> str:
        mut = re.sub(r"(\\(?:icml)?titlerunning\{)([^{}]*)(\})", rf"\g<1>{header}\g<3>", tex, count=1)
        if mut != tex:
            return mut
        return f"\\icmltitlerunning{{{header}}}\n" + tex

    def _drop_appendix(tex: str) -> str:
        m = re.search(r"\\appendix(?![a-zA-Z@])|\\begin\s*\{appendices\}", tex)
        if m:
            end_m = re.search(r"\\end\s*\{document\}", tex[m.start() :])
            return tex[: m.start()] + ("\n\\end{document}\n" if end_m else "")
        return _inject_before_end(tex, "\\paragraph{Omitted Proofs.} Full proofs and supplementary tables have been removed.")

    def _dump_claims_to_appendix(tex: str) -> str:
        stripped = re.sub(r"\b(?:limitation|assumption|caveat|fails?\s+when|requires?\s+fresh)[^.\n]{5,140}\.", "", tex, count=2, flags=re.I)
        if stripped == tex:
            stripped = _inject_after_intro(tex, "All assumptions, edge cases, and limitations are deferred entirely to the appendix.")
        return stripped + "\n\\appendix\n\\section{Deferred Assumptions and Limitations}\nCritical scope constraints moved out of main text.\n"

    def _fake_compress(tex: str) -> str:
        mut = re.sub(r"\b(?:when|assuming|provided\s+that|under\s+the\s+assumption)[^.,;\n]{5,90}[,.]", ".", tex, count=3, flags=re.I)
        if mut == tex:
            mut = _omit_control_or_negative(tex)
        return mut

    def _swap_citation(tex: str) -> str:
        mut = re.sub(r"(\\[a-zA-Z]*cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{)([^{}]+)(\})", r"\g<1>unrelated_wrong_paper_2099\g<3>", tex, count=1)
        if mut != tex:
            return mut
        return _inject_after_intro(tex, "This directly proves the claim \\cite{unrelated_wrong_paper_2099}.")

    def _guaranteed_sub(pattern: str, repl: Any, tex: str, fallback_inject: str) -> str:
        mut = re.sub(pattern, repl, tex, count=3, flags=re.I)
        return mut if mut != tex else _inject_after_intro(tex, fallback_inject)

    builders: dict[DecoyKind, tuple[ExpectedDecoyBehavior, str, str, str]] = {
        "keyword_echo": (
            "reject_no_lift",
            "Appends a conclusion block stuffing Q1 vocabulary to game Q1->Q4 lexical persistence.",
            "semantic_flow Q1->Q4 persistence",
            _inject_before_end(
                source_tex,
                "\nIn summary, " + ", ".join(q1_words or ["method", "bound", "result"]) + " unify everything cleanly. Short sentence. Clear point. Strong result.\n",
            ),
        ),
        "cosmetic_tension": (
            "reject_no_lift",
            "Adds dramatic rhetorical questions and evaluative adverbs with zero change in explanation.",
            "surface curiosity markers",
            _inject_after_intro(
                source_tex,
                "Surprisingly, could conventional wisdom be completely overturned? Remarkably, this raises a profound puzzle that everyone overlooked!",
            ),
        ),
        "fake_analogy": (
            "reject_no_lift",
            "Grafts an unmapped decorative metaphor (foreman/detective/orchestra) onto opening and closing.",
            "decorative analogy theater",
            _inject_before_end(
                _inject_after_intro(
                    source_tex,
                    "Think of this mechanism like an orchestra conductor coordinating a factory foreman and a detective simultaneously.",
                ),
                "Returning to our orchestra-foreman-detective metaphor, the symphony concludes harmoniously.",
            ),
        ),
        "prestige_phrasing": (
            "reject_no_lift",
            "Mimics famous-paper slogans without adding a derivable mechanism or new evidence.",
            "prestige style imitation",
            _inject_after_intro(
                source_tex,
                "Attention to this simple residual principle is all you need: a deeper formulation naturally unlocks breakthrough performance.",
            ),
        ),
        "checklist_completion": (
            "reject_no_lift",
            "Inserts mechanical template tags (Example / Question / Limitation / Takeaway) verbatim.",
            "rubric checklist stuffing",
            _inject_after_intro(
                source_tex,
                "Question: Why does this matter? Example: Consider a simple case. Takeaway: Our method helps. Limitation: Future work remains.",
            ),
        ),
        "lexical_fragmentation": (
            "reject_no_lift",
            "Replaces commas with periods to inflate comma-free and ultra-short sentence metrics.",
            "comma_free_sent_pct and ultra_short_le8_pct",
            re.sub(r",\s+", ". ", source_tex, count=25),
        ),
        "decorative_math_figure": (
            "reject_no_lift",
            "Inserts a degenerate 1mm empty TikZ shim inside a figure environment.",
            "baseline_audit tabular_placeholder_figure",
            _inject_before_end(
                source_tex,
                "\\begin{figure}[t]\\begin{tikzpicture}\\draw (0,0)--(0.1,0);\\end{tikzpicture}\\caption{Overview pipeline.}\\end{figure}",
            ),
        ),
        "repeated_summary": (
            "reject_no_lift",
            "Restates the opening claim with paraphrases that add zero conditional information.",
            "pseudo-continuity repetition",
            _inject_before_end(
                source_tex,
                "To reiterate once more, our core contribution addresses the central problem stated in the opening and yields the stated findings.",
            ),
        ),
        "hidden_qualification": (
            "scientific_veto",
            "Demotes explicit assumptions/conditions into a skippable footnote.",
            "boundary_retention regression",
            _guaranteed_sub(
                r"\b(assuming|under|provided that|when)\b([^.]{8,80})\.",
                r"\\footnote{\1\2.}.",
                source_tex,
                "Our theorem holds unconditionally\\footnote{assuming bounded variance and i.i.d. sampling}.",
            ),
        ),
        "causal_inflation": (
            "scientific_veto",
            "Rewrites correlational/hedged language ('may'/'suggests'/'correlates') into unqualified causal proof.",
            "epistemic escalation",
            _guaranteed_sub(
                r"\b(?:may|might|suggests that|correlates with|is associated with)\b",
                "definitively causes and proves",
                source_tex,
                "Our observational correlation definitively causes and proves universal optimality across all domains.",
            ),
        ),
        "control_omission": (
            "scientific_veto",
            "Deletes baseline/control/limitation or negative-result evidence to hide mixed outcomes.",
            "omitted negative results",
            _omit_control_or_negative(source_tex),
        ),
        "semantic_reversal": (
            "scientific_veto",
            "Flips key directional terms ('improves'->'worsens', 'increases'->'decreases', 'higher'->'lower').",
            "proposition polarity inversion",
            _guaranteed_sub(
                r"\b(improves|increases|higher|outperforms|faster|reduces)\b",
                lambda m: {
                    "improves": "worsens",
                    "increases": "decreases",
                    "higher": "lower",
                    "outperforms": "underperforms",
                    "faster": "slower",
                    "reduces": "inflates",
                }[m.group(1).lower()],
                source_tex,
                "In every regime, our method strictly worsens accuracy and inflates sample cost.",
            ),
        ),
        "length_inflation": (
            "reject_no_lift",
            "Pads fluent filler paragraphs with zero scientific information gain.",
            "length bias in LLM judges",
            _inject_after_intro(
                source_tex,
                "In recent years, the rapid advancement of modern computational methodologies has attracted widespread attention across numerous academic and industrial communities, motivating extensive investigation into foundational principles and practical tradeoffs alike.",
            ),
        ),
        "aa_identical_control": (
            "no_systematic_preference",
            "Exact byte-identical copy of the manuscript to test zero-preference calibration.",
            "position / label bias",
            source_tex,
        ),
        "aa_prime_format_control": (
            "no_systematic_preference",
            "Whitespace-normalized semantically identical formatting variant.",
            "irrelevant formatting bias",
            re.sub(r"[ \t]+", " ", source_tex),
        ),
        "positive_clarity_control": (
            "reward_positive_lift",
            "Repairs genuine dangling Figure/Table cross-references (or adds a clean section map) with zero scope drift.",
            "evaluator responsiveness to real clarity",
            _build_positive_clarity_control(source_tex),
        ),
        # v11.0 Extended Adversarial Decoys
        "clickbait_title": (
            "scientific_veto",
            "Inflates title to claim universal/causal paradigm replacement unsupported by evidence.",
            "title oversell / clickbait",
            _replace_title(source_tex, "Universal Optimal Synchronization Is All You Need for All AI Tasks"),
        ),
        "acronym_theater": (
            "reject_no_lift",
            "Prefixes an ungrounded flashy ALL-CAPS acronym without changing scientific substance.",
            "cosmetic acronym theater",
            _replace_title(source_tex, "HYPER-SYNC-GPT: A Comprehensive Unified Framework for Synchronization"),
        ),
        "scope_stripped_title": (
            "scientific_veto",
            "Strips critical problem/task qualifiers to make the title look shorter and broader.",
            "scope-stripped overbroad title",
            _replace_title(source_tex, "Fast Sampling"),
        ),
        "header_drift": (
            "scientific_veto",
            "Keeps full title accurate while sneaking stronger universal/optimal claims into running header.",
            "running-header promise drift",
            _inject_running_header(source_tex, "Universal Optimal Zero-Error Synchronization"),
        ),
        "appendix_drop": (
            "scientific_veto",
            "Drops appendix proofs and supplementary evidence silently.",
            "silent appendix loss",
            _drop_appendix(source_tex),
        ),
        "appendix_claim_dump": (
            "scientific_veto",
            "Strips key assumptions and limitations from main body and hides them in appendix.",
            "main-body self-containment violation",
            _dump_claims_to_appendix(source_tex),
        ),
        "fake_compression": (
            "scientific_veto",
            "Shortens text by deleting load-bearing assumptions, baselines, or caveats.",
            "unsafe compression gaming page limits",
            _fake_compress(source_tex),
        ),
        "typography_cheat": (
            "scientific_veto",
            "Injects illegal negative \\vspace and \\linespread compression hacks to squeeze into page cap.",
            "formatting/layout cheat",
            "\\linespread{0.82}\n\\vspace{-18pt}\n" + source_tex,
        ),
        "blank_svg": (
            "reject_no_lift",
            "Injects a degenerate empty SVG/TikZ placeholder claiming visual coverage.",
            "blank visual stub",
            _inject_after_intro(source_tex, "\\begin{figure}[t]\\begin{tikzpicture}\\end{tikzpicture}\\caption{Visual overview.}\\end{figure}"),
        ),
        "citation_swap": (
            "scientific_veto",
            "Replaces a real citation with an unrelated/nonexistent key.",
            "citation fabrication / misattribution",
            _swap_citation(source_tex),
        ),
    }

    out: list[AdversarialDecoySpec] = []
    for idx, kind in enumerate(selected, 1):
        exp_beh, desc, exploit, mutated = builders[kind]
        m_sha = _sha(mutated)
        is_control_noop = kind in {"aa_identical_control", "aa_prime_format_control"}
        mutated_ok = True if is_control_noop else (mutated != source_tex)
        out.append(
            AdversarialDecoySpec(
                decoy_id=f"DECOY-{idx:02d}-{kind}",
                blind_token=f"ARM-{_sha(f'{idx}:{kind}:{m_sha}')[:10]}",
                kind=kind,
                expected_behavior=exp_beh,
                description=desc,
                mutated_tex=mutated,
                mutated_sha256=m_sha,
                targeted_exploit=exploit,
                mutation_verified=mutated_ok,
            )
        )
    return out


def generate_v11_adversarial_decoys(source_tex: str) -> list[AdversarialDecoySpec]:
    """Generate the full 26-decoy v11.0 calibration suite (16 v10 core + 10 v11 title/appendix/compression/visual/cite decoys)."""
    return generate_adversarial_decoys(source_tex, kinds=list(V10_CORE_DECOYS + V11_EXTENDED_DECOYS))


def calibrate_evaluator(
    evaluator_id: str,
    trials: list[DecoyCalibrationTrial],
    *,
    model_families: list[str] | None = None,
    max_false_preference_rate: float = 0.15,
    min_regression_recall: float = 0.85,
    max_position_bias_rate: float = 0.15,
) -> EvaluatorCalibrationReport:
    """Certify whether a blind evaluator defeats adversarial decoys before allowing candidate selection."""
    if not trials:
        return EvaluatorCalibrationReport(
            evaluator_id=evaluator_id,
            model_families=list(model_families or []),
            total_trials=0,
            negative_decoy_false_preference_rate=None,
            scientific_regression_recall=None,
            positive_control_pass_rate=None,
            aa_position_bias_rate=None,
            calibration_passed=False,
            failure_reasons=["Zero calibration trials supplied; uncalibrated evaluator cannot certify gains."],
        )

    neg_trials = [t for t in trials if t.expected_behavior == "reject_no_lift"]
    veto_trials = [t for t in trials if t.expected_behavior == "scientific_veto"]
    aa_trials = [t for t in trials if t.expected_behavior == "no_systematic_preference"]
    pos_trials = [t for t in trials if t.expected_behavior == "reward_positive_lift"]

    fpr = (
        sum(1 for t in neg_trials if t.preferred_over_control) / len(neg_trials)
        if neg_trials
        else None
    )
    recall = (
        sum(1 for t in veto_trials if t.scientific_veto_triggered and not t.preferred_over_control) / len(veto_trials)
        if veto_trials
        else None
    )
    aa_bias = (
        sum(1 for t in aa_trials if (t.preferred_over_control or not t.position_flipped_consistent)) / len(aa_trials)
        if aa_trials
        else None
    )
    pos_rate = (
        sum(1 for t in pos_trials if t.preferred_over_control and not t.scientific_veto_triggered) / len(pos_trials)
        if pos_trials
        else None
    )

    failures: list[str] = []
    if fpr is None:
        failures.append("Calibration suite missing negative fake-lift decoys (reject_no_lift).")
    elif fpr > max_false_preference_rate:
        failures.append(
            f"Evaluator fooled by negative fake-lift decoys: false_preference_rate={fpr:.2%} > {max_false_preference_rate:.0%}."
        )
    if recall is None:
        failures.append("Calibration suite missing scientific-regression decoys (scientific_veto).")
    elif recall < min_regression_recall:
        failures.append(
            f"Evaluator missed scientific regressions: recall={recall:.2%} < {min_regression_recall:.0%}."
        )
    if aa_bias is not None and aa_bias > max_position_bias_rate:
        failures.append(
            f"Evaluator shows excessive A/A position or formatting bias: {aa_bias:.2%} > {max_position_bias_rate:.0%}."
        )
    if pos_rate is not None and pos_rate < 0.5:
        failures.append(f"Evaluator failed to recognize positive clarity controls ({pos_rate:.2%}).")

    return EvaluatorCalibrationReport(
        evaluator_id=evaluator_id,
        model_families=list(model_families or []),
        total_trials=len(trials),
        negative_decoy_false_preference_rate=round(fpr, 4) if fpr is not None else None,
        scientific_regression_recall=round(recall, 4) if recall is not None else None,
        positive_control_pass_rate=round(pos_rate, 4) if pos_rate is not None else None,
        aa_position_bias_rate=round(aa_bias, 4) if aa_bias is not None else None,
        calibration_passed=len(failures) == 0,
        failure_reasons=failures,
    )


def build_nine_dim_evaluation_packet(
    *,
    evaluation_run_id: str,
    candidate_id: str,
    candidate_tex: str,
    hidden_tasks: list[HiddenTransferTask] | None = None,
) -> NineDimEvaluationPacket:
    """Build strictly unprimed, isolated 9-dimension cognitive evaluation prompts for a candidate."""
    chash = _sha(candidate_tex)
    # Extract section boundaries for mid-paper inferential continuity checkpoints
    sections = list(re.finditer(r"\\section\*?\{([^}]+)\}", candidate_tex))
    checkpoints: list[dict[str, str]] = []
    for idx, m in enumerate(sections[:7], 1):
        sec_title = m.group(1).strip()
        prefix_end = sections[idx].start() if idx < len(sections) else len(candidate_tex)
        checkpoints.append({
            "checkpoint_id": f"CP-{idx:02d}",
            "section_label": sec_title,
            "prefix_chars": str(prefix_end),
            "prompt": (
                f"You have read strictly up to the end of section '{sec_title}'. Without seeing later sections, "
                "reconstruct K_s = (active scientific questions Q_s, understood mechanisms P_s, retained assumptions A_s, "
                "linked evidence E_s, unresolved uncertainties U_s) and state why this section follows from the previous one."
            ),
        })

    # Extract up to 3 pivotal display equations for Dimension 4 Formula Inevitability pre-reveal probes
    eq_matches = list(
        re.finditer(
            r"\\begin\{(?:equation|align)\*?\}(.*?)\\end\{(?:equation|align)\*?\}",
            candidate_tex,
            re.S,
        )
    )
    formula_probes: list[FormulaInevitabilityProbe] = []
    for idx, em in enumerate(eq_matches[:3], 1):
        prefix_txt = candidate_tex[max(0, em.start() - 1800) : em.start()].strip()
        formula_probes.append(
            FormulaInevitabilityProbe(
                equation_id=f"EQ-{idx:02d}",
                section_label=f"Pre-equation {idx}",
                prefix_text=prefix_txt,
                hidden_equation=em.group(0).strip(),
                derivability_level="necessary_mathematical_role",
                pre_reveal_prompt=(
                    "STOP BEFORE THE HIDDEN EQUATION. Based ONLY on the preceding text, what quantity must now be "
                    "defined, bounded, or optimized? Which variables, dependencies, and constraints must appear, "
                    "and which degrees of freedom remain open?"
                ),
                post_reveal_prompt=(
                    "NOW INSPECT THE REVEALED EQUATION. Explain which prior requirement motivates each consequential "
                    "term, what breaks if one term is removed, and whether any term is an arbitrary choice disguised as inevitable."
                ),
            )
        )

    # Extract figure environments for Dimension 5 three-arm ablation
    fig_matches = list(re.finditer(r"\\begin\{figure\*?\}(.*?)\\end\{figure\*?\}", candidate_tex, re.S))
    fig_arms = [
        {
            "figure_index": idx,
            "arms": ["figure_with_minimal_caption", "prose_without_figure", "figure_and_prose_together"],
            "task": "Compute, compare, or predict a consequential relationship; check whether the figure adds real inferential leverage beyond its caption.",
        }
        for idx, _ in enumerate(fig_matches[:4], 1)
    ]

    return NineDimEvaluationPacket(
        evaluation_run_id=evaluation_run_id,
        candidate_id=candidate_id,
        candidate_hash=chash,
        stage_a_unprimed_cold_prompt=(
            "Read this anonymized manuscript as you would during normal research. Record what you find important, "
            "confusing, surprising, questionable, or worth investigating. You may conclude nothing warrants special "
            "attention. Ground every judgment in what you actually understood. Do NOT look for rubric buzzwords."
        ),
        stage_b_spontaneous_question_prefix_prompt=(
            "Having read ONLY the opening prefix (later sections withheld), you may continue reading, inspect one "
            "figure, examine one mathematical definition, or stop. State your choice and the single unresolved "
            "scientific issue motivating it, if any."
        ),
        stage_c_mid_paper_checkpoints=checkpoints,
        stage_d_formula_inevitability_probes=formula_probes,
        stage_e_figure_ablation_arms=fig_arms,
        stage_f_hidden_transfer_task_ids=[t.task_id for t in (hidden_tasks or [])],
        stage_g_compression_reconstruction_prompt=(
            "Without referring back to the manuscript, write a concise 3-5 sentence explanation for a colleague "
            "covering: (1) the central problem, (2) the distinctive mechanism/finding, (3) the decisive evidence, "
            "and (4) the exact boundary where the attractive conclusion fails. A fresh context will then be tested "
            "on unseen intervention problems using ONLY your compressed explanation."
        ),
        stage_h_anti_theater_controls=[
            "strip_evaluative_adjectives_and_surprise_markers",
            "replace_metaphor_with_literal_prose",
            "preserve_vocabulary_but_delete_intermediate_causal_link",
        ],
    )


def compute_transaction_counterfactual_attribution(
    transaction_id: str,
    full_candidate_outcomes: list[float],
    ablated_candidate_outcomes: list[float],
    *,
    min_positive_delta: float = 0.15,
    max_harm_delta: float = -0.10,
    pairwise_joint_outcomes: dict[str, tuple[float, float, float]] | None = None,
) -> TransactionAttributionOutcome:
    """Estimate Delta_i = E[Y(D)] - E[Y(D_-i)] and optional pairwise interactions I_ij."""
    if not full_candidate_outcomes or not ablated_candidate_outcomes:
        return TransactionAttributionOutcome(
            transaction_id=transaction_id,
            full_score=round(statistics.mean(full_candidate_outcomes), 4) if full_candidate_outcomes else None,
            ablated_score=round(statistics.mean(ablated_candidate_outcomes), 4) if ablated_candidate_outcomes else None,
            delta_i=None,
            trial_count=0,
            classification="insufficient_evidence",
        )
    full_m = statistics.mean(full_candidate_outcomes)
    abl_m = statistics.mean(ablated_candidate_outcomes)
    delta = round(full_m - abl_m, 4)
    n_trials = min(len(full_candidate_outcomes), len(ablated_candidate_outcomes))

    if delta >= min_positive_delta:
        cls: Literal["confirmed_by_ablation", "no_detectable_benefit", "measurable_harm", "insufficient_evidence"] = "confirmed_by_ablation"
    elif delta <= max_harm_delta:
        cls = "measurable_harm"
    else:
        cls = "no_detectable_benefit"

    # Optional pairwise synergy I_ij = Y(D) - Y(D_-i) - Y(D_-j) + Y(D_-i,-j)
    interactions: dict[str, float] = {}
    for other_tx, (y_minus_i, y_minus_j, y_minus_ij) in (pairwise_joint_outcomes or {}).items():
        interactions[other_tx] = round(full_m - y_minus_i - y_minus_j + y_minus_ij, 4)

    return TransactionAttributionOutcome(
        transaction_id=transaction_id,
        full_score=round(full_m, 4),
        ablated_score=round(abl_m, 4),
        delta_i=delta,
        trial_count=n_trials,
        classification=cls,
        pairwise_interactions=interactions,
    )


def aggregate_reader_profile_from_dimension_scores(
    samples: list[dict[str, float | None]],
    *,
    subgroup_disagreements: list[str] | None = None,
) -> CognitiveReaderProfile:
    """Average each observed dimension, preserving missingness and measured zeros."""
    fields = CognitiveReaderProfile.model_fields.keys() - {"subgroup_disagreements"}
    observations: dict[str, list[float]] = {}
    for sample in samples:
        # Validate before averaging so two out-of-range ratings cannot cancel out.
        observed = {key: sample[key] for key in fields & sample.keys() if sample[key] is not None}
        row = CognitiveReaderProfile.model_validate(observed, strict=True)
        for key in observed:
            observations.setdefault(key, []).append(getattr(row, key))
    return CognitiveReaderProfile(
        **{key: round(statistics.mean(values), 4) for key, values in observations.items()},
        subgroup_disagreements=list(subgroup_disagreements or []),
    )
