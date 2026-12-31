# The Best Paper — Scientific Writing & Structural Standard (v15.0 · Schema 2.2 · N=134 Verified Classics)

Distilled from **134 SHA-256 verified primary-source papers** across five research tracks and benchmarked against **43 frozen legacy controls + 50 unconfounded cross-month arXiv controls** (227 PDFs total) with single-source-of-truth live geometry+TOC reconciliation (`corpus_version=v14.0-live-13.0`, `corpus_sha256=d9ba80ec3662`, cohort `classics_134`, reconciled `intro_total_words` `n=117`).

> **Methodological principle**: Quantitative distributions below are *descriptive structural priors*, never rigid acceptance quotas or acceptance predictors. High-leverage paper elevation comes from the **7 Deep Epistemic Construction Laws**, not lexical gaming.

## 1. Seven Deep Epistemic Construction Laws

### 1. Promise–Evidence Conservation

Every claim made in the Title, Abstract, Introduction, and Conclusion must map (one-to-one or many-to-many) onto proven theorems, controlled experiments, or diagnostic ablations. Never round table figures without explicit approximation markers (~), never generalize a subset metric across untested benchmarks, and never hardcode literal section numbers (use \ref{...}).
- *Primary-source anchors*: Attention Is All You Need, FlashAttention, AlphaFold 2.

### 2. Epistemic Belief-Update Arc (Never Fake Conflict)

Pull the reader forward by staging a genuine update in belief: state what a strong domain researcher reasonably expects, present the concrete empirical anomaly or mathematical obstruction that breaks it, and deliver the resolution cleanly. When using a structural analogy (as GAN introduces the counterfeiter/police roles), distinguish clearly between the intuition set by the analogy and the extra structure established only by the formal objective and analysis. If a paper solves a clear open engineering or theoretical barrier without a paradox, state the exact bottleneck directly—never inject rhetorical question spam or artificial drama.
- *Primary-source anchors*: ResNet (deeper training error paradox), GAN (role-setting analogy + formal minimax), Grokking.

### 3. Competing-Explanation Discrimination Ladder

Structure sections and experiments to discriminate among plausible competing explanations while preserving honest uncertainty where mechanisms remain open. In ResNet, higher training error rules out overfitting as the explanation, and the authors argue normalized initialization makes vanishing gradients unlikely before proposing an optimization-difficulty hypothesis and constructive residual reformulation—without claiming a uniquely proven causal mechanism. Every section handoff should name which explanation was weakened or ruled out under stated conditions, and which uncertainty remains open.
- *Primary-source anchors*: ResNet, Double Descent, Lottery Ticket Hypothesis.

### 4. Conceptual Compression & Exact Baseline Reduction

Collapse redundant notation, overlapping definitions, and auxiliary modules until the minimal generating principle stands alone. Whenever possible, show the exact limiting case where the new mechanism reduces strictly to the baseline (identity shortcut F=0, LoRA B=0, ControlNet zero-conv, FlashAttention exact equivalence, DPO closed-form substitution), then ask what changes when that one degree of freedom is released. Note that comparative tradeoff tables (such as Attention's Table 1 in §4) can also follow the mechanism's clear definition (§3.2.1 Eq. 1) rather than preceding it.
- *Primary-source anchors*: Attention (§3.2.1 Eq. 1 → §4 Table 1), DPO, LoRA, ControlNet, Score SDE.

### 5. Progressive Disclosure & 90-Second Skim-Stack

Ensure the 90-second skim path — Title -> Abstract -> Figure 1 & Caption -> Main Comparison Table -> Section Headings -> Conclusion — stands alone as a coherent, falsifiable scientific argument. Keep main-body cognitive load lean by introducing each symbol only when needed, pairing formal equations with a crisp pre-motivation and post-limit check, and moving routine lemmas or exhaustive grids to appendices.
- *Primary-source anchors*: Attention Is All You Need, FlashAttention, AlphaFold 2.

### 6. Epistemic Figure Roles & Non-Redundant Captions

Every figure or table must earn its page space by playing an irreplaceable epistemic role: phenomenon paradox, baseline-vs-mechanism diff, unified mental model, decisive ablation, or honest failure boundary. Write self-contained captions that specify visual encodings, comparison conditions, and the visible conditional takeaway—while keeping sibling figures in the same experimental family at symmetric depth and leaving mechanistic explanation to body prose so readers never read the same sentence twice.
- *Primary-source anchors*: ResNet Fig 1, Attention Fig 1 & Table 1, NeRF Fig 2, AlphaFold 2 Fig 1 & 4.

### 7. Restrained Author Voice, Subtractive Discipline & Honest Boundaries

Prefer surgical subtraction over additive padding: cut posture disclaimers ('it is worth noting', 'we make no claim'), chronological Related Work laundry lists (reorganize along challenged assumptions), and cross-section repetition. NEVER strip genuine epistemic priority or scope qualifiers ('to the best of our knowledge', 'does not necessarily imply') without independent verification; keep uniform author voice across adjacent paragraphs and sections, and report negative results and failure boundaries plainly.
- *Primary-source anchors*: ResNet (1202-layer degradation), GPT-3 (contamination & limitation analysis), CLIP.

## 2. Empirical Structural Priors by Research Track

| Track | N | Body Pages (Med) | Intro Words (IQR) | Fig 1 in Pages 1–2 | Explicit Questions (Med) |
|---|---:|---:|---:|---:|---:|
| Natural Science & AI4Science (`nature_science_ai4s`) | 20 | 14.5 | 611.5–1034 | 50.0% | 0 |
| Theory & Foundations (`theory`) | 30 | 11.5 | 687.25–1541 | 20.0% | 1 |
| Architecture & Mechanism (`architecture_mechanism`) | 30 | 10 | 429.75–750.25 | 50.0% | 0 |
| Generative & Vision (`generative_vision`) | 24 | 10 | 457–771 | 75.0% | 0 |
| LLM, RL & Empirical (`llm_rl_empirical`) | 30 | 11 | 532.5–816.5 | 56.7% | 1 |
| All Verified Classics (`overall`) | 134 | 11 | 519–953 | 49.3% | 0 |

## 3. Classics vs. Ordinary Control Group (Discriminative Power)

Measured with the **exact same unified parser** (`paperstudio.editorial.pdf_metrics` + v14 live geometry/TOC reconciliation on overlapping metrics) across 134 verified classics and ordinary arXiv controls (two-sided Mann–Whitney U + Holm–Bonferroni correction):

> Important confounders: 134 classics span 1948-2026 (including 2025-2026 award winners & 6 published Nature PDFs) whereas controls are 2024 arXiv preprints capped at 6-32pp. Treat all comparisons strictly as advisory priors, never auto-rewrite triggers or causal predictors.

| Metric | Classics (Med / Rate) | Controls (Med / Rate) | Cliff's δ (95% CI) | p_raw / p_adj | Interpretation |
|---|---:|---:|---:|---:|---|
| `fig1_page` | 2 | 2 | -0.009 [-0.20, +0.20] | 0.9304 / 1.0000 | Lower = earlier hero visual anchor — negligible (δ=-0.009, 95% CI [-0.202, +0.195], p_adj=1.0000; not statistically significant) |
| `fig1_area_pct` | 11.7 | 10.3 | +0.096 [-0.12, +0.31] | 0.3598 / 1.0000 | Hero figure visual prominence — negligible (δ=+0.096, 95% CI [-0.116, +0.311], p_adj=1.0000; not statistically significant) |
| `caption_words_median` | 48 | 27.5 | +0.491 | 0.0000 / 0.0000 | Self-contained figure caption alpha-word depth (v14 live geometry+TOC) — distinguishable (descriptive, NOT causal quota) (p_holm=0.0000) |
| `max_visual_drought_pages` | 3 | 3 | +0.119 [-0.08, +0.31] | 0.2346 / 1.0000 | Lower = fewer visual-free text walls — negligible (δ=+0.119, 95% CI [-0.081, +0.310], p_adj=1.0000; not statistically significant) |
| `main_body_figures` | 5 | 4 | +0.111 [-0.09, +0.30] | 0.2705 / 1.0000 | Visual anchors in main body — negligible (δ=+0.111, 95% CI [-0.086, +0.301], p_adj=1.0000; not statistically significant) |
| `intro_share_pct` | 10.83 | 13.54 | -0.201 [-0.39, -0.00] | 0.0516 / 0.5741 | Introduction proportion of main body — small (δ=-0.201, 95% CI [-0.391, -0.001], p_adj=0.5741; not statistically significant) |
| `first_tension_intro_pct` | 24.18 | 17.65 | +0.179 [-0.04, +0.38] | 0.1171 / 0.8195 | Lower = earlier epistemic tension hook — small (δ=+0.179, 95% CI [-0.035, +0.380], p_adj=0.8195; not statistically significant) |
| `tension_per_1k_words` | 1.53 | 1.57 | -0.090 | 0.3506 / 1.0000 | Epistemic contrast signal density (v14 live classifier) — no significant difference after Holm adjustment (p_holm=1.0000) |
| `defensive_phrase_per_1k_words` | 0 | 0 | -0.083 [-0.23, +0.06] | 0.1941 / 1.0000 | Lower = cleaner anti-defense voice — negligible (δ=-0.083, 95% CI [-0.232, +0.059], p_adj=1.0000; not statistically significant) |
| `explicit_questions_main` | 0 | 0 | +0.192 [+0.02, +0.35] | 0.0368 / 0.4784 | Explicit interrogative sentences in main body — small (δ=+0.192, 95% CI [+0.024, +0.346], p_adj=0.4784; exploratory (p_raw<0.05, not significant after Holm-Bonferroni)) |
| `abstract_has_quant_result_pct` | 40.0% (52/130) | 23.4% (11/47) | +0.166 | 0.0507 / 0.0507 | Quantitative/rate signal in parsed abstracts (v14 live) — Fisher p=0.0507 (descriptive prior only) |
| `short_punch_sentence_pct` | 16.14 | 16.89 | -0.100 | 0.2958 / 1.0000 | Short punchy sentence share (v14 live) — no significant difference after Holm adjustment (p_holm=1.0000) |
| `long_sentence_pct` | 15.35 | 14.77 | +0.090 [-0.11, +0.28] | 0.3738 / 1.0000 | Very long sentence share — negligible (δ=+0.090, 95% CI [-0.114, +0.282], p_adj=1.0000; not statistically significant) |
| `sentence_length_cv` | 0.58 | 0.56 | +0.182 [-0.02, +0.40] | 0.0739 / 0.6651 | Sentence length variation (CV) — small (δ=+0.182, 95% CI [-0.017, +0.397], p_adj=0.6651; not statistically significant) |

> **Format stratum note**: n=6 published Nature open-access journal PDFs (AlphaFold 2, AlphaFold 3, AlphaGeometry, FunSearch, GenCast, GNoME); real multi-paper journal stratum (small-N, interpret medians alongside IQRs).

## 4. Ten Composable Scientific Reasoning Operations (Anti-Template Primitives)

Use ONLY the operations justified by the manuscript's verified evidence. `OP10_direct_explanation` (Original / Quiet Clarity) is ALWAYS eligible to win.

- **`OP01_constructive_baseline` (Constructive Baseline)**: Show what a simpler construction can already represent or achieve before exposing where optimization or practice falls short.
- **`OP02_diagnostic_contrast` (Diagnostic Contrast)**: Reveal a decisive difference hidden by an aggregate average (e.g., training vs. test error, per-token entropy, memory IO vs. FLOPs).
- **`OP03_alternative_discrimination` (Alternative Discrimination)**: Separate two plausible competing explanations with a test or observation whose predictions diverge.
- **`OP04_failure_localization` (Failure Localization)**: Pinpoint the exact step in a proof, algorithm, or assumption where standard reasoning breaks down.
- **`OP05_exact_reduction` (Exact Baseline Reduction)**: Show the exact parameter/limit substitution under which the proposed formulation recovers an established baseline, then expose the freed degree of freedom.
- **`OP06_constraint_exposure` (Constraint Exposure)**: Expose the binding computational, statistical, or physical constraint that makes a design choice meaningful.
- **`OP07_representation_change` (Representation Change)**: Reframe an intractable or opaque objective into an equivalent or better-conditioned parameterization whose structure is transparent.
- **`OP08_worked_instance` (Worked Mini-Instance)**: Let the reader mentally compute one minimal, concrete example (distinct from empirical evidence) right before a key formula so every symbol becomes self-evident.
- **`OP09_boundary_disclosure` (Boundary & Failure Disclosure)**: State cleanly where the theorem, analogy, or empirical advantage ceases to hold and what remains unresolved.
- **`OP10_direct_explanation` (Direct Quiet Clarity (Baseline Floor))**: State the strongest supported contribution cleanly and economically without manufactured suspense—always eligible to win when the original or a quiet phrasing is best.

## 5. Reproducibility & Provenance

- Schema version: `2.2` · Corpus binding: `v14.0-live-13.0` (`d9ba80ec3662`, cohort `classics_134`) · PyMuPDF `2.0`
- Unified runtime & corpus parser: `paperstudio/editorial/pdf_metrics.py` + `paperstudio/corpus/data/descriptive_style_stats.json` (single source of truth across CLI, Web API, handbooks, and wheel)
- Rebuild cleanly from any checkout: `python scripts/rebuild_corpus_v14.py`
