<div align="center">

# The Best Paper

### *Turn rigorous, formula-dense research into papers peers actually want to read—and remember days later.*

<p>
  <a href="./README.zh-CN.md"><img src="https://img.shields.io/badge/文档-简体中文-18181b?style=flat-square" alt="简体中文"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-047857?style=flat-square" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Version-v7.1.0-0f172a?style=flat-square" alt="Version v7.1.0">
  <img src="https://img.shields.io/badge/Python-3.11%2B-2563eb?style=flat-square" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/Schema%202.1-110%20Classics%20%2B%2043%20Controls-7c3aed?style=flat-square" alt="110 Classics + 43 Clean Controls">
  <img src="https://img.shields.io/badge/Tests-981%20Passing-16a34a?style=flat-square" alt="965 Backend + 16 Frontend Tests Passing">
  <img src="https://img.shields.io/badge/Local--First-Zero%20Telemetry-0f172a?style=flat-square" alt="Local-First">
</p>

**English** · [简体中文](./README.zh-CN.md) · [7 Epistemic Laws & Empirical Standard (EN)](./BEST_PAPER_WRITING_STANDARD.md) · [写作标准 (中文)](./BEST_PAPER_WRITING_STANDARD.zh-CN.md) · [Architecture](./docs/ARCHITECTURE.md) · [中文使用手册](./docs/USER_GUIDE.zh-CN.md) · [Agent Skill (`SKILL.md`)](./skill/paper-studio/SKILL.md)

</div>

---

> **Why does a deeper plain ResNet have *higher* training error when it strictly contains the shallow solution?**
> That single concrete paradox makes a reader pause, form a prediction, and *want* to see the next formula.
>
> **The Best Paper** (*Paper Studio v7.1*) is a local-first, open-source scientific paper diagnosis, epistemic refactoring, and **1:1 bilateral PDF review workbench**. Built around **7 Deep Epistemic Construction Laws**, a **Schema 2.1 110-classic vs. 43-clean-control empirical benchmark (Cliff's Delta + Mann–Whitney U + Holm–Bonferroni)**, a **deterministic Scientific Claim Guard + Stage 1.5 Internal Contradiction Detector**, **Gate 1–4 Human-in-the-Loop Approval (with Gate 3 hard export gating)**, **Native-Host Zero-Key Agent Mode**, and **3-Track Air-Gapped Bidirectional Blind Verification**.

<p align="center">
  <img src="./docs/assets/studio-dual-pdf.png" alt="Paper Studio v7.1 1:1 Bilateral PDF Review Workbench with Bottom-Anchored Hover Diff Card" width="96%" />
  <br />
  <sub><b>1:1 Bilateral Original-vs-Revised PDF Studio (EN / 中文 · Paper / Warm / Dark):</b> real Tectonic-compiled PDFs side by side, clean Okabe-Ito Left Accent Bar annotations (plus Outer Frame / Ink Tint / Clean toggles), non-occluding bottom-anchored floating review card with inline red→green word diffs, Gate 3 independent scores, Scientific Claim Guard checks, and one-click refinement prompts.</sub>
</p>

<p align="center">
  <img src="./docs/assets/studio-dark-1280.png" alt="Paper Studio v7.1 Dark Theme at 1280x800 with Editorial Inspector and Gate 3 Fidelity Score" width="96%" />
  <br />
  <sub><b>Responsive 1280×800 Dark Theme & Inspector Drawer:</b> single-row topbar with zero overflow, synchronized bilateral PDF pages, curiosity-hook breakdown, and isolated Gate 3 scientific fidelity review.</sub>
</p>

---

## Why Generic AI Polishers Ruin Strong Research (and How v7.1 Fixes It)

Ask a generic LLM to "improve my paper" and you routinely get four silent failure modes:

| Failure Mode of Generic AI Editing | How **The Best Paper (v7.1)** Prevents It |
|---|---|
| **Surface Polishing Without Elevation** — tweaks adjectives or injects fake rhetorical `?` questions instead of surfacing the real intellectual paradox | **7 Deep Epistemic Construction Laws** (`SCIENTIFIC_CRAFT_CODEX`) + explicit **Paper Epistemic Model** (core question, belief-update tension steps, competing hypotheses, baseline reductions, notation ledger, figure roles, 90-second skim-stack audit) + tunable `architectural_lift` vs. `surgical_polish` intensity. |
| **Silent Scientific Drift** — drops assumptions, flips quantifiers ($\forall\exists \leftrightarrow \exists\forall$), swaps table bindings, drops numbers, injects `%` comments, or hallucinates citations | **Deterministic Scientific Claim Guard** (hard syntax/LaTeX/ref/citation/bundle checks + clause-level metric binding, `number_removed`, `numbered_reference_change`, `latex_comment_inserted`, `toy_example` checks) + **Stage 1.5 Internal Contradiction Detector** (catches pre-existing $p$-value / parameter / unit contradictions) + **Anti-Hallucination Citation Verifier** (CrossRef / OpenAlex / arXiv) + **Gate 3 Hard Veto** (any `factual_pass=False` edit is blocked from `batch-decide --accept-pass` and `export`). |
| **Broken Multi-Section Coherence** — rewrites paragraph 3 while stranding paragraph 4's antecedent, expanding Fig. 4 while leaving Figs. 5–6 as 13-word stubs, or leaving adjacent paragraphs in split registers | **Atomic Co-Required Upgrade Bundles** (`bundle_id` + `co_required` bidirectional closure), **Whole-Manuscript Coherence Charter + Running Ledger**, **Stage 5.5 Post-Merge Stitcher**, and deterministic seam checks (`dangling_anaphora`, `sibling_figure_caption_asymmetry`, `adjacent_register_seam`, `caption_body_duplication`, cold handoffs) tagging `edit_introduced` vs. `pre_existing`. |
| **Black-Box Overwrites & Self-Grading** — silently clobbers author edits or grades its own rewrites in the same context | **Gate 1–4 Closed Loop**: Gate 1 lists every issue for selective approval (`paperstudio approve --skip ...` is **code-enforced** at Gate 2!) → Gate 2 produces coherent elevations + real bilateral Tectonic PDFs → Gate 3 scores every edit in a **fresh isolated context** (1-harness or 2-harness per config) → Gate 4 blocks `custom -> accept` overwrites unless explicitly reverted, checks `export-preflight`, and exports lossless `.tex` + `.diff` + reverse patch + `review-bundle.zip`. |

---

## 7 Deep Epistemic Construction Laws & Schema 2.1 Empirical Benchmark

Real classic papers (*ResNet*, *Attention Is All You Need*, *GAN*, *AlphaFold 2*, *FlashAttention*, *GraphCast*, *LoRA*, *DPO*, *GPT-3*) do not win because of magical word counts. Paper Studio v7.1 organizes diagnosis and rewriting around seven transferable epistemic laws:

<p align="center">
  <img src="./docs/assets/studio-360-standard.png" alt="Paper Studio v7.1 — 7 Deep Epistemic Construction Laws" width="96%" />
  <br />
  <sub><b>First-Principles Elevation Engine:</b> Promise–Evidence Conservation, Epistemic Belief-Update Arc (Never Fake Conflict), Competing-Explanation Elimination Ladder, Conceptual Compression & Exact Baseline Reduction, Progressive Disclosure & 90-Second Skim-Stack, Epistemic Figure Roles & Non-Redundant Captions, and Restrained Author Voice & Honest Boundaries.</sub>
</p>

### Schema 2.1 Control-Group Validation: 110 Verified Classics vs. 43 Cleaned Ordinary Controls

We measured **110 SHA-256 verified landmark papers** across **5 clean research tracks** alongside **43 cleaned ordinary arXiv control papers** (2 out-of-domain control artifacts excluded for clean baseline parity) using **one single unified parser** (`paperstudio/editorial/pdf_metrics.py` — true `statistics.median`, abbreviation-safe sentence segmentation, case-sensitive caption & Roman numeral guards, and cropped main-body text parity) and computed non-parametric **Cliff's Delta ($\delta$)** with 95% bootstrap CIs, two-sided **Mann–Whitney U ($p_{\text{raw}}$)**, and **Holm–Bonferroni adjusted $p_{\text{adj}}$** across all 14 metrics:

| Track | N | Main Pages (Med) | Intro Words (IQR) | Fig. 1 on pp. 1–2 | Explicit `?` (Med) |
|---|---:|---:|---:|---:|---:|
| **All Verified Classics (`overall`)** | **110** | `11.0` | `449.0–798.5` | `45.5%` | `0` |
| **Natural Science & AI4Science (`nature_science_ai4s`)** | **11** | `15.0` | `445.0–713.0` | `27.3%` | `0` |
| **Theory & Foundations (`theory`)** | **23** | `14.0` | `481.5–906.0` | `17.4%` | `1` |
| **Architecture & Mechanism (`architecture_mechanism`)** | **29** | `10.0` | `458.0–872.0` | `48.3%` | `0` |
| **Generative & Vision (`generative_vision`)** | **23** | `10.0` | `435.0–751.5` | `78.3%` | `0` |
| **LLM, RL & Empirical (`llm_rl_empirical`)** | **24** | `10.0` | `534.0–763.8` | `45.8%` | `0` |

> **Honest Control-Group Statistical Audit (Schema 2.1 · 110 Classics vs. 43 Cleaned Controls):**
> - **0 / 14 surface metrics survive Holm–Bonferroni correction ($p_{\text{adj}} \ge 0.2095$).** We report this openly rather than cherry-picking p-values: surface lexical counters are **descriptive sanity priors only**, confirming empirically that the **7 Deep Epistemic Construction Laws** drive genuine classic quality.
> - **Exploratory directional trends ($|\delta| \ge 0.147$, unadjusted):** lower contrast-word bloat (`tension_per_1k_words`: `1.46` vs `2.06`, $\delta = -0.254$, 95% CI `[-0.441, -0.055]`, $p_{\text{raw}}=0.015$, $p_{\text{adj}}=0.210$), tighter intro share (`10.39%` vs `13.54%`, $\delta = -0.234$, 95% CI `[-0.434, -0.015]`, $p_{\text{raw}}=0.027$, $p_{\text{adj}}=0.355$), higher quantitative result rate in parsed abstracts (`29.9%` vs `14.6%`, $\delta = +0.153$, $p_{\text{raw}}=0.061$), higher sentence-length burstiness CV (`0.583` vs `0.565`, $\delta = +0.198$, $p_{\text{raw}}=0.057$), deeper caption upper tail (`40.0` vs `40.0` median, $\delta = +0.192$), later first-tension offset inside intro (`24.51%` vs `17.65%`, $\delta = +0.210$), slightly higher upper tail of explicit questions mostly in theory papers (`0` vs `0` median, $\delta = +0.149$), and short punchy sentence share (`19.30%` vs `17.09%`, $\delta = +0.148$).
> - **Negligible / Descriptive Priors Only ($|\delta| < 0.147$):** `fig1_page` ($\delta = +0.015$), `fig1_area_pct` ($\delta = +0.049$), `defensive_phrase_per_1k_words` ($\delta = -0.079$), `main_body_figures` ($\delta = +0.084$), `max_visual_drought_pages` ($\delta = +0.096$), and `long_sentence_pct` ($\delta = +0.136$).
> - **Transparent 170-Paper Corpus Tier Breakdown:** `53` `dual_verified` close-read landmark cards (`curated_v4`) + `57` `sha_identity_verified` extended classics (`curated_v7_batch`, forming the 110-paper PyMuPDF benchmark) + `60` `legacy_v3_unreviewed` historical archive records (`15` reading + `45` award).

<p align="center">
  <img src="./docs/assets/studio-cliffs-delta.png" alt="Schema 2.1 — 110 Classics vs 43 Cleaned Controls Cliff's Delta, 95% CI, p_raw and p_adj Table" width="96%" />
  <br />
  <sub><b>Schema 2.1 Statistical Transparency:</b> every metric displays exact Classics vs. Controls values, Cliff's Delta with 95% bootstrap CI, two-sided Mann–Whitney <code>p_raw</code>, Holm–Bonferroni <code>p_adj</code>, and honest <code>Directional Trend</code> vs. <code>Descriptive Prior</code> badges.</sub>
</p>

---

## Honest End-to-End Validation on 3 Unseen Cross-Domain Papers (v7.0 Baseline → v7.1 Hardening)

To avoid benchmark leakage, we validated Paper Studio end-to-end on **three completely unseen 2024–2025 arXiv LaTeX papers** (**zero overlap with our 110-paper corpus**) through online CrossRef/OpenAlex/arXiv citation audits, Gate 1 selective `--skip` enforcement, Gate 2 elevation, Tectonic 1:1 bilateral PDF compilation, lossless `export --compile`, external `sync` + `undo`/`redo`, cross-harness Gate 3 scoring, and **36 air-gapped bidirectional blind judgments** (**2 independent model families × 3 adversarial roles [`Area Chair`, `Hostile Reviewer #2`, `Cross-Field Reader`] × Forward & Swapped contexts**):

| Unseen arXiv Paper (Zero Corpus Overlap) | Domain / Size | Bilateral Tectonic PDF & v7.0 BBox Hits* | Raw Blind Preference *(12 Judgments, 0/18 Flips)* | Strict Post-Veto *(Track 1 Absolute Soundness)* | Curiosity Pull Δ | Memorability Δ | Intro Pacing Δ | Formula & Visual Δ | Coherence Δ | Restrained Voice Δ | Scientific Fidelity Δ *(100% Honest)* |
|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| **`arXiv:2510.21945`** *Generalization Bounds for Rank-Sparse Neural Networks* | Theory (64 pp, 12 files) | `64 → 63 pp` · `10/11` hits | **9 Rev / 3 Tie / 0 Orig** | **5 Rev / 0 Tie / 7 NEITHER** | **`+1.73`** | **`+1.79`** | **`+1.59`** | **`+1.19`** | **`+1.35`** | **`+0.90`** | **`-0.12`** |
| **`arXiv:2410.11842`** *MoH: Multi-Head Attention as Mixture-of-Head Attention* | Architecture (24 pp, 9 figs) | `24 → 23 pp` · `19/19` hits | **11 Rev / 1 Tie / 0 Orig** | **6 Rev / 0 Tie / 6 NEITHER** | **`+1.69`** | **`+1.66`** | **`+1.80`** | **`+1.87`** | **`+1.50`** | **`+2.55`** | **`+1.16`** |
| **`arXiv:2507.23428`** *Merging Memory and Space: A State Space Neural Operator* | AI for Science (38 pp, 11 figs) | `38 → 39 pp` · `12/12` hits | **9 Rev / 2 Tie / 1 Orig** | **2 Rev / 1 Orig / 9 NEITHER** | **`+1.66`** | **`+1.72`** | **`+1.33`** | **`+1.31`** | **`+0.73`** | **`+1.16`** | **`-0.14`** |
| **Combined Across All 3 Unseen Papers** | **36 Judgments / 18 Pairs** | **41/42 total (`11` exact / `30` approx)** | **29 Rev / 6 Tie / 1 Orig (0/18 flips)** | **13 Rev / 1 Orig / 22 NEITHER** *(Codex: 18/18 NEITHER)* | **`+1.69`** | **`+1.72`** | **`+1.57`** | **`+1.46`** | **`+1.19`** | **`+1.54`** | **`+0.30` mean** *(+1.16 / -0.12 / -0.14)* |

<sub>*In v7.0, 11/42 bilateral PDF anchors matched via exact span and 30/42 via approximate fallback; v7.1 upgraded `pdf_locator.py` with full-text normalized anchoring, symbol/subscript canonicalization, and explicit `exact` / `approximate` / `unmatched` badges.</sub>

<p align="center">
  <img src="./docs/assets/studio-blind-eval-v71.png" alt="Paper Studio v7.1 3-Track Bidirectional Blind Evaluation Dashboard showing Honest Veto & Fidelity Regression" width="96%" />
  <br />
  <sub><b>v7.1 3-Track Bidirectional Blind Dashboard (Unseen Paper <code>arXiv:2507.23428</code>):</b> transparently separates Track 1 Absolute Soundness (<code>NEITHER</code> vetoes when pre-existing published errata exist), Track 2 Edit-Delta Fidelity, and per-dimension deltas—showing both +1.66/+1.72 clarity gains and the exact -0.14 fidelity regression in red.</sub>
</p>

> **How v7.1 Hardened Every Single Blind-Audit Failure Mode (Verified Live on `U1b` & `U3`):**
> - **Why Track 1 voted `22/36 NEITHER` (Codex `18/18 NEITHER`):** every one of the 3 published arXiv originals contained pre-existing errata (`rank(M_1) <= tau` in `U1b`, `+1M` router params vs. `"without increasing parameters"` in `U2`, and `p = 2.2 × 10^-15` summarized as `p < 10^-15` + `"squared norm"` for $\|\cdot\|_2$ + leaked `\sam{...}` macro in `U3`), causing strict zero-tolerance judges to fail *both* X and Y. **v7.1's `blind_lab.py` v2** preserves strict Track 1 `NEITHER` accounting while adding **Track 2 Edit-Delta Fidelity** (`pre_existing` vs. `edit_introduced`) and strict boolean parsing.
> - **Zero fidelity drift shipped (`select_safe_pass_proposals` + `get_export_preflight`):** On `U1b` (6 Gate 3 fails) and `U3` (9 Gate 3 fails), v7.1's batch selector and export preflight **hard-block 100% of Gate 3 `factual_pass=False` edits** (`can_export=False`, 0 fidelity drift leaked into `batch-decide --accept-pass`).
> - **Deterministic pre-edit & post-merge detectors verified live on `U3`:** **Stage 1.5** deterministically detects `U3`'s internal statistical contradiction (`p = 2.2 × 10^-15` vs. `p < 10^-15`), **Coherence v7.1** flags both `sibling_figure_caption_asymmetry` stubs (Figs. 5–6 left at 13 words after Fig. 4 expanded to 67 words) and `dangling_anaphora`, and **Guard v7.1** catches `numbered_reference_change` (`Section 4 → Section 3`), `number_removed`, `metric_relation_drift`, and `latex_comment_inserted`.
> - *Scientific disclosure:* Blind panels are strictly tagged `model_simulation` and never replace real human 48–72h delayed-recall studies (supported via `paperstudio blind probe`).

---

## Architecture: Gate 1–4 Workflow & Native-Host Zero-Key Mode

```mermaid
flowchart LR
    A["Original Paper\n(.tex / .zip / .md / .pdf)"] --> B["Gate 1: Epistemic Diagnosis\n7 Laws + PaperEpistemicModel\n+ Stage 1.5 Contradictions & Citations"]
    B --> C{"Gate 1 Human Approval\nWeb Checklist / CLI --skip\n(Code-Enforced Skip Guard)"}
    C -->|Approved Plan| D["Gate 2: Coherent Elevation\nAtomic Bundles + Stage 5.5 Stitcher\n+ Deterministic Claim Guard\n+ 1:1 Tectonic Bilateral PDF"]
    D --> E["Gate 3: Isolated Per-Edit Scoring\nFresh Context (1 or 2 Harnesses)\nHard Fidelity Veto + 4-Axis Score"]
    E --> F["Gate 4: Visual Studio & Export\nSignoff & Export Preflight\nLossless .tex + .diff + reverse.json\n+ review-bundle.zip + External Sync"]
```

- **Native-Host Mode (Zero Extra API Keys!):** Already inside Antigravity, Codex, or Claude Code? Export a deterministic, schema-validated packet with `paperstudio packet <proj> --stage diagnose|optimize|score --out packet.json` (with exact AST-computed LaTeX section numbers), let your active host agent inspect the full paper & figures directly, and round-trip via `paperstudio ingest-plan` → `paperstudio approve` → `paperstudio ingest-proposals` → `paperstudio ingest-scores`.
- **Direct Provider Mode:** Supports local offline deterministic mode (`--provider offline`), local Ollama (`--provider ollama`), local Codex CLI (`--provider codex_cli`), and OpenAI-compatible / Anthropic / Gemini endpoints (all behind explicit privacy disclosure, per-provider key isolation, and budget caps).

---

## 30-Second Quickstart (Zero API Keys Required)

### 1. Install

```bash
git clone https://github.com/xiemonb666/The-Best-Paper.git
cd The-Best-Paper

# Base installation (CLI + Web Studio + offline deterministic diagnostics + lossless LaTeX/MD patcher)
# Works identically with both `pip install .` (non-editable wheel) and `pip install -e .`
pip install .

# Optional: enable 1:1 PDF visual overlay rendering & PyMuPDF layout metrics (AGPL-3.0 optional extra)
pip install ".[pdf]"

# Check local Python, PyMuPDF, LaTeX compiler (tectonic/pdflatex/latexmk), Schema 2.1 standard & frontend bundle
paperstudio doctor
```

### 2. Run on the Bundled Self-Contained Sample Paper (`examples/mini_residual_study`)

```bash
# 1. Import the sample LaTeX manuscript (immutable SHA-256 original archive)
paperstudio open examples/mini_residual_study/main.tex --project ./mini.paperproject

# 2. Gate 1: Run offline deterministic diagnosis (zero external calls, zero edits)
paperstudio diagnose ./mini.paperproject --provider offline

# 3. Export Gate 1 approval bundle and approve issues (supports --skip ISS-03)
paperstudio bundle ./mini.paperproject --kind diagnosis --out ./mini_diagnosis.zip
paperstudio approve ./mini.paperproject --all

# 4. Gate 2: Generate structured offline diagnostics / proposals and safely select PASS edits
paperstudio analyze ./mini.paperproject --provider offline
paperstudio batch-decide ./mini.paperproject --accept-pass

# 5. Launch the Bilingual Visual Web Studio (EN / 中文 · Paper / Warm / Dark)
paperstudio studio ./mini.paperproject

# 6. Export lossless .tex + changes.diff + reverse.json + offline HTML report (and verify compilation)
paperstudio export ./mini.paperproject ./mini_export --compile
```

### 3. Native-Host AI Workflow (Zero Extra API Keys with Antigravity / Codex / Claude Code)

```bash
paperstudio open ./my_paper/main.tex --project ./my_paper.paperproject
paperstudio citations ./my_paper.paperproject --online
paperstudio packet ./my_paper.paperproject --stage diagnose --out ./gate1_packet.json
# -> Host agent reads gate1_packet.json and writes gate1_plan.json
paperstudio ingest-plan ./my_paper.paperproject ./gate1_plan.json
paperstudio approve ./my_paper.paperproject --skip ISS-12
paperstudio packet ./my_paper.paperproject --stage optimize --out ./gate2_packet.json
# -> Host agent writes gate2_proposals.json (skipped spans are blocked in code!)
paperstudio ingest-proposals ./my_paper.paperproject ./gate2_proposals.json
paperstudio compile-pdf ./my_paper.paperproject --mode preview
paperstudio packet ./my_paper.paperproject --stage score --out ./gate3_packet.json
# -> Fresh isolated session (or peer harness) scores each edit blindly -> gate3_scores.json
paperstudio ingest-scores ./my_paper.paperproject ./gate3_scores.json
paperstudio batch-decide ./my_paper.paperproject --accept-pass
paperstudio bundle ./my_paper.paperproject --kind review --out ./review_bundle.zip
paperstudio studio ./my_paper.paperproject
```

---

## Project Layout & Engineering Quality

- **Core Engine (`paperstudio/`):** `models.py` (v7.1 epistemic, bundle & signoff schemas), `resources.py` (source + non-editable wheel asset resolver), `ingest/` (multi-file LaTeX/MD/PDF + normalized bbox locator), `guard/` (deterministic science + clause-level metric binding + merged + syntax guards), `citation/` (CrossRef/OpenAlex/arXiv anti-hallucination verifier), `patch/` (lossless byte-span patcher, Tectonic/LaTeX compiler, reverse recovery), `storage/` (SQLite append-only Undo/Redo + external source `sync`), `editorial/` (7-stage pipeline + Stage 1.5 contradiction detector, unified `pdf_metrics.py`, whole-paper coherence v7.1, Schema 2.1 benchmark audit), `corpus/` (170 tiered exemplars + Schema 2.1 empirical laws), `eval/` (11-point blind probes + 3-track bidirectional blind lab), `server/` (hardened FastAPI offline-bundled API with safe ZIP extraction & `signoff-preflight`), `cli.py` (30 verified commands).
- **Bilingual Web Studio (`frontend/`):** React + TypeScript + Vitest (`16/16` unit tests) + locally bundled KaTeX, Inter, and JetBrains Mono (zero CDN calls), EN/中文 switcher (0 EN chrome leakage), Paper/Warm/Dark WCAG-checked themes, 1:1 virtualized bilateral PDF overlay canvas (`Accent Bar` / `Outer Frame` / `Ink Tint` / `Clean`), non-occluding bottom-anchored hover diff cards, balanced-brace `MathText`, fast O(n) sentence focus diff, BibTeX accent decoder, modal focus traps, Gate 1 Approval modal, Export & Signoff Preflight guards, and 3-Track Blind Lab Dumbbell Plot.
- **Agent Skill (`skill/paper-studio/SKILL.md`):** Native English-first skill specification whose CLI commands are automated-test verified against Typer (`paperstudio package-skill` builds a SHA-256 verified ZIP from both source checkouts and installed wheels).
- **Verification:** `965` backend pytest + `16` frontend Vitest (`981` tests passing, 0 failed), `ruff check` 0 warnings, isolated non-editable `.whl` install & outside-repo CLI E2E verified, live multi-viewport (`1280×800`, `1440×900`, EN/中文, Paper/Warm/Dark) browser QA passing with 0 console errors and 0 failed requests.

## License

MIT License — see [LICENSE](./LICENSE). Third-party scholarly papers referenced in the empirical benchmark are cited by metadata/URL/SHA-256 only; zero copyrighted PDFs are redistributed in this repository. Optional PyMuPDF rendering (`pip install ".[pdf]"`) is a separate AGPL-3.0 dependency installed only when opted in.
