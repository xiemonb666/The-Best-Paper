# The Best Paper — Scientific Writing & Structural Standard (v7.1 · Schema 2.1 · N=110 Verified Classics)

Distilled from **110 SHA-256 verified primary-source papers** across five research tracks and benchmarked against **43 cleaned ordinary arXiv control papers** using the **exact same unified measurement engine** (`paperstudio.editorial.pdf_metrics`) so all summary tables and control comparisons agree 100%.

> **Methodological principle**: Quantitative distributions below are *descriptive structural priors*, never rigid acceptance quotas or acceptance predictors. High-leverage paper elevation comes from the **7 Deep Epistemic Construction Laws**, not lexical gaming.

## 1. Seven Deep Epistemic Construction Laws

### 1. Promise–Evidence Conservation

Every claim made in the Title, Abstract, Introduction, and Conclusion must map (one-to-one or many-to-many) onto proven theorems, controlled experiments, or diagnostic ablations. Never round table figures without explicit approximation markers (~), never generalize a subset metric across untested benchmarks, and never hardcode literal section numbers (use \ref{...}).
- *Primary-source anchors*: Attention Is All You Need, FlashAttention, AlphaFold 2.

### 2. Epistemic Belief-Update Arc (Never Fake Conflict)

Pull the reader forward by staging a genuine update in belief: state what a strong domain researcher reasonably expects, present the concrete empirical anomaly or mathematical obstruction that breaks it, and deliver the resolution cleanly. If a paper solves a clear open engineering or theoretical barrier without a paradox, state the exact bottleneck directly—never inject rhetorical question spam or artificial drama.
- *Primary-source anchors*: ResNet (deeper training error paradox), GAN (adversarial counterfeiter intuition), Grokking.

### 3. Competing-Explanation Elimination Ladder

Structure sections and experiments to close off plausible alternative explanations one by one before claiming causality or novelty. Just as ResNet eliminates vanishing gradients (via normalization) and overfitting (via higher training error) before introducing residual shortcuts, every section handoff should name which competing hypothesis was ruled out and which remains open.
- *Primary-source anchors*: ResNet, Double Descent, Lottery Ticket Hypothesis.

### 4. Conceptual Compression & Exact Baseline Reduction

Collapse redundant notation, overlapping definitions, and auxiliary modules until the minimal generating principle stands alone. Whenever possible, show the exact limiting case where the new mechanism reduces strictly to the baseline (identity shortcut F=0, LoRA B=0, ControlNet zero-conv, FlashAttention exact equivalence, DPO closed-form substitution), then ask what changes when that one degree of freedom is released.
- *Primary-source anchors*: Attention (Table 1 orthogonal axes), DPO, LoRA, ControlNet, Score SDE.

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
| Natural Science & AI4Science (`nature_science_ai4s`) | 11 | 15 | 445–713 | 27.3% | 0 |
| Theory & Foundations (`theory`) | 23 | 14 | 481.5–906 | 17.4% | 1 |
| Architecture & Mechanism (`architecture_mechanism`) | 29 | 10 | 458–872 | 48.3% | 0 |
| Generative & Vision (`generative_vision`) | 23 | 10 | 435–751.5 | 78.3% | 0 |
| LLM, RL & Empirical (`llm_rl_empirical`) | 24 | 10 | 534–763.75 | 45.8% | 0 |
| All Verified Classics (`overall`) | 110 | 11 | 449–798.5 | 45.5% | 0 |

## 3. Classics vs. Ordinary Control Group (Discriminative Power)

Measured with the **exact same unified parser** (`paperstudio.editorial.pdf_metrics`) across 110 verified classics and 43 cleaned ordinary arXiv control papers (two-sided Mann–Whitney U + Holm–Bonferroni correction + 95% bootstrap CI):

> Important confounders: classics span 1948–2026 (28% double-column; 31 papers >32pp) whereas controls are 2024 arXiv preprints capped at 6–32pp (58% double-column). Treat all comparisons as exploratory priors, not causal predictors.

| Metric | Classics (Med / Rate) | Controls (Med / Rate) | Cliff's δ (95% CI) | p_raw / p_adj | Interpretation |
|---|---:|---:|---:|---:|---|
| `fig1_page` | 3 | 2 | +0.015 [-0.19, +0.21] | 0.8857 / 1.0000 | Lower = earlier hero visual anchor — negligible (δ=+0.015, 95% CI [-0.187, +0.214], p_adj=1.0000; not statistically significant) |
| `fig1_area_pct` | 11.3 | 10.3 | +0.049 [-0.16, +0.27] | 0.6530 / 1.0000 | Hero figure visual prominence — negligible (δ=+0.049, 95% CI [-0.164, +0.271], p_adj=1.0000; not statistically significant) |
| `caption_words_median` | 40 | 40 | +0.192 [-0.03, +0.40] | 0.0728 / 0.7276 | Self-contained figure caption depth — small (δ=+0.192, 95% CI [-0.028, +0.400], p_adj=0.7276; not statistically significant) |
| `max_visual_drought_pages` | 3 | 3 | +0.096 [-0.11, +0.28] | 0.3523 / 1.0000 | Lower = fewer visual-free text walls — negligible (δ=+0.096, 95% CI [-0.109, +0.279], p_adj=1.0000; not statistically significant) |
| `main_body_figures` | 4.5 | 4 | +0.084 [-0.12, +0.26] | 0.4173 / 1.0000 | Visual anchors in main body — negligible (δ=+0.084, 95% CI [-0.121, +0.261], p_adj=1.0000; not statistically significant) |
| `intro_share_pct` | 10.39 | 13.54 | -0.234 [-0.43, -0.01] | 0.0273 / 0.3551 | Introduction proportion of main body — small (δ=-0.234, 95% CI [-0.434, -0.015], p_adj=0.3551; exploratory (p_raw<0.05, not significant after Holm-Bonferroni)) |
| `first_tension_intro_pct` | 24.51 | 17.65 | +0.210 [+0.00, +0.41] | 0.0735 / 0.7276 | Lower = earlier epistemic tension hook — small (δ=+0.210, 95% CI [+0.001, +0.415], p_adj=0.7276; not statistically significant) |
| `tension_per_1k_words` | 1.46 | 2.06 | -0.254 [-0.44, -0.06] | 0.0150 / 0.2095 | Epistemic contrast word density — small (δ=-0.254, 95% CI [-0.441, -0.055], p_adj=0.2095; exploratory (p_raw<0.05, not significant after Holm-Bonferroni)) |
| `defensive_phrase_per_1k_words` | 0 | 0 | -0.079 [-0.23, +0.06] | 0.2317 / 1.0000 | Lower = cleaner anti-defense voice — negligible (δ=-0.079, 95% CI [-0.228, +0.055], p_adj=1.0000; not statistically significant) |
| `explicit_questions_main` | 0 | 0 | +0.149 [-0.02, +0.31] | 0.1076 / 0.8604 | Explicit interrogative sentences in main body — small (δ=+0.149, 95% CI [-0.021, +0.306], p_adj=0.8604; not statistically significant) |
| `abstract_has_quant_result_pct` | 29.9% (29/97) | 14.6% (6/41) | +0.153 [+0.01, +0.30] | 0.0610 / 0.6867 | Quantitative evidence rate in parsed abstracts — small (δ=+0.153, 95% CI [+0.010, +0.302], p_adj=0.6867; not statistically significant) |
| `short_punch_sentence_pct` | 19.3 | 17.09 | +0.148 [-0.07, +0.35] | 0.1560 / 1.0000 | Short punchy sentence share — small (δ=+0.148, 95% CI [-0.073, +0.347], p_adj=1.0000; not statistically significant) |
| `long_sentence_pct` | 15.84 | 14.77 | +0.136 [-0.07, +0.33] | 0.1940 / 1.0000 | Very long sentence share — negligible (δ=+0.136, 95% CI [-0.069, +0.325], p_adj=1.0000; not statistically significant) |
| `sentence_length_cv` | 0.58 | 0.56 | +0.198 [-0.04, +0.41] | 0.0572 / 0.6867 | Sentence length variation (CV) — small (δ=+0.198, 95% CI [-0.041, +0.407], p_adj=0.6867; not statistically significant) |

> **Format stratum note**: n=1 (AlphaFold 2 Nature PDF); illustrative single-case reference only, not a population distribution.

## 4. Reproducibility & Provenance

- Schema version: `2.1` · Measured at: `2026-12-30T05:19:28.974531+00:00` · PyMuPDF `2.0`
- Unified runtime & corpus parser: `paperstudio/editorial/pdf_metrics.py`
- Rebuild cleanly from any checkout: `python scripts/build_empirical_standard_v7.py`
