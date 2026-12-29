# The Best Paper — Scientific Writing & Structural Standard (v7.0 · N=110 Verified Classics)

Distilled from **110 SHA-256 verified primary-source papers** across five research tracks and benchmarked against **45 ordinary control papers** to separate true classic signals from baseline academic prose.

> **Methodological principle**: Quantitative distributions below are *descriptive structural priors*, never rigid acceptance quotas. High-leverage paper elevation comes from the **7 Deep Epistemic Construction Laws**, not lexical gaming.

## 1. Seven Deep Epistemic Construction Laws

### 1. Promise–Evidence Conservation

Every promise made in the Title, Abstract, Introduction, and Conclusion must map one-to-one onto a proven theorem, controlled experiment, or diagnostic ablation. Remove unbacked superlatives and orphan experiments that do not advance the central claim; never overclaim scope beyond the evidence.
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

Every figure or table must earn its page space by playing an irreplaceable epistemic role: phenomenon paradox, baseline-vs-mechanism diff, unified mental model, decisive ablation, or honest failure boundary. Write self-contained captions that specify visual encodings, comparison conditions, and the visible conditional takeaway—while leaving mechanistic explanation to the body prose so readers never read the same sentence twice.
- *Primary-source anchors*: ResNet Fig 1, Attention Fig 1 & Table 1, NeRF Fig 2, AlphaFold 2 Fig 1 & 4.

### 7. Restrained Author Voice, Subtractive Discipline & Honest Boundaries

Prefer surgical subtraction over additive padding: cut posture disclaimers ('it is worth noting', 'we make no claim'), chronological Related Work laundry lists (reorganize along challenged assumptions), and cross-section repetition. Keep true validity conditions tight next to each claim, preserve uniform author voice across all sections, and report negative results and failure boundaries plainly.
- *Primary-source anchors*: ResNet (1202-layer degradation), GPT-3 (contamination & limitation analysis), CLIP.

## 2. Empirical Structural Priors by Research Track

| Track | N | Body Pages (Med) | Intro Words (IQR) | Fig 1 in Pages 1–2 | Explicit Questions (Med) |
|---|---:|---:|---:|---:|---:|
| Natural Science & AI4Science (`nature_science_ai4s`) | 11 | 14 | 519–938.5 | 27.3% | 0 |
| Theory & Foundations (`theory`) | 23 | 14 | 718–1427 | 17.4% | 2 |
| Architecture & Mechanism (`architecture_mechanism`) | 29 | 10 | 442–815 | 48.3% | 0 |
| Generative & Vision (`generative_vision`) | 23 | 9 | 455.5–883.5 | 82.6% | 0 |
| LLM, RL & Empirical (`llm_rl_empirical`) | 24 | 10 | 527.25–887.25 | 45.8% | 1 |
| All Verified Classics (`overall`) | 110 | 11 | 528–985.5 | 46.4% | 0 |

## 3. Classics vs. Ordinary Control Group (Discriminative Power)

Measured with the **exact same unified parser** (`paperstudio.editorial.pdf_metrics`) across 110 verified classics and 45 ordinary control papers:

| Metric | Classics Median | Control Median | Cliff's Delta | Interpretation |
|---|---:|---:|---:|---|
| `fig1_page` | 3 | 2 | -0.01 | Lower = earlier hero visual anchor — negligible (baseline academic English — sanity prior only) (δ=-0.010) |
| `fig1_area_pct` | 11.6 | 10.7 | +0.06 | Hero figure visual prominence — negligible (baseline academic English — sanity prior only) (δ=+0.064) |
| `caption_words_median` | 43 | 40 | +0.24 | Self-contained figure caption depth — small (δ=+0.243) |
| `max_visual_drought_pages` | 3 | 3 | +0.05 | Lower = fewer visual-free text walls — negligible (baseline academic English — sanity prior only) (δ=+0.052) |
| `main_body_figures` | 5 | 5 | +0.07 | Visual anchors in main body — negligible (baseline academic English — sanity prior only) (δ=+0.075) |
| `intro_share_pct` | 10.31 | 12.99 | -0.24 | Introduction proportion of main body — small (δ=-0.244) |
| `first_tension_intro_pct` | 24.5 | 18.1 | +0.16 | Lower = earlier epistemic tension hook — small (δ=+0.157) |
| `tension_per_1k_words` | 1.46 | 2.06 | -0.24 | Epistemic contrast word density — small (δ=-0.239) |
| `defensive_phrase_per_1k_words` | 0 | 0 | -0.03 | Lower = cleaner anti-defense voice — negligible (baseline academic English — sanity prior only) (δ=-0.028) |
| `explicit_questions_main` | 1 | 0 | +0.19 | Interrogative sentence restraint — small (δ=+0.193) |
| `abstract_has_quant_result_pct` | 0 | 0 | +0.20 | Quantitative evidence in abstract — small (δ=+0.196) |
| `short_punch_sentence_pct` | 30.55 | 28.9 | +0.16 | Short punchy sentence share — small (δ=+0.158) |
| `long_sentence_pct` | 11.4 | 11.2 | +0.09 | Very long sentence share — negligible (baseline academic English — sanity prior only) (δ=+0.085) |
| `sentence_length_cv` | 0.66 | 0.62 | +0.15 | Sentence length variation (CV) — small (δ=+0.149) |

## 4. Reproducibility & Provenance

- Measured at: `2026-12-29T19:12:47.902496+00:00` · PyMuPDF `2.0`
- Unified runtime & corpus parser: `paperstudio/editorial/pdf_metrics.py`
- Rebuild cleanly from any checkout: `python scripts/measure_best_paper_laws.py`
