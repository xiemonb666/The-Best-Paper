<div align="center">

# The Best Paper

### *Turn rigorous, formula-dense research into papers peers actually want to read—and remember days later.*

<p>
  <a href="./README.zh-CN.md"><img src="https://img.shields.io/badge/文档-简体中文-18181b?style=flat-square" alt="简体中文"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-047857?style=flat-square" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Version-v9.0.0-0f172a?style=flat-square" alt="Version v9.0.0">
  <img src="https://img.shields.io/badge/Python-3.11%2B-2563eb?style=flat-square" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/3--Layer%20Study-134%20Classics%20%2B%2045%20Controls%20(179)-7c3aed?style=flat-square" alt="179-Paper 3-Layer Study">
  <img src="https://img.shields.io/badge/Tests-1177%20Passing-16a34a?style=flat-square" alt="1159 Backend + 18 Frontend Tests Passing">
  <img src="https://img.shields.io/badge/Local--First-Zero%20Telemetry-0f172a?style=flat-square" alt="Local-First">
</p>

**English** · [简体中文](./README.zh-CN.md) · [v9.0 Three-Layer Standard (EN)](./docs/V9_THREE_LAYER_STANDARD.md) · [v9.0 三层标准 (中文)](./docs/V9_THREE_LAYER_STANDARD.zh-CN.md) · [Schema 2.2 Snapshot Handbook](./BEST_PAPER_WRITING_STANDARD.md) · [Architecture](./docs/ARCHITECTURE.md) · [Agent Skill (`SKILL.md`)](./skill/paper-studio/SKILL.md)

</div>

---

> **Why does a deeper plain ResNet have *higher* training error when it strictly contains the shallow solution?**
> That single concrete paradox makes a reader pause, form a prediction, and *want* to see the next formula.
>
> **The Best Paper** (*Paper Studio v9.0*) upgrades scientific paper optimization from sentence polishing to **proposition-level 360° structural, visual, proof, and voice reconstruction**, backed by a **179-paper (134 SHA-256 verified classics + 45 ordinary arXiv controls) three-layer empirical study** and a **1:1 bilateral PDF review workbench**. Instead of local adjective swaps that leave broken diagrams, proof cliffs, and word bloat intact, v9.0 pairs **Layer 0 Whole-Manuscript Deliverability Auditing**, **Layer 1 Proposition `ClaimGraph` & Epistemic Conservation**, **Layer 2 Constrained Dual-Gate Structural Competition**, **Layer 3 Math-Driven Vector Visual Contracts (`safe_eval_math_assertion` + live TikZ/`tectonic`/`pdflatex` compilation)**, and **Layer 4–5 Proof Self-Containment, Distributional Semantic Flow, Symbol Forensics & Mandatory Subtraction**.

<p align="center">
  <img src="./docs/assets/studio-v8-dual-pdf-u4.png" alt="Paper Studio 1:1 Bilateral Original-vs-Revised PDF Review Workbench" width="96%" />
  <br />
  <sub><b>1:1 Bilateral Original-vs-Revised PDF Workbench:</b> real Tectonic-compiled PDFs side by side with synchronized scrolling, Okabe-Ito Left Accent Bar overlays, inline red→green diffs, live v9.0 Three-Layer Semantic Audit Panel (EN / 中文), and one-click Agent refinement prompts.</sub>
</p>

<p align="center">
  <img src="./docs/assets/studio-v8-tournament-en.png" alt="Paper Studio Architecture Tournament, Isolated Discovery & Many-to-Many Provenance (1440x900 EN Paper)" width="96%" />
  <br />
  <sub><b>Whole-Paper Architecture Tournament & Provenance Console (EN · Paper · 1440×900):</b> compare full structural routes (including <code>R0_original</code> and fidelity-eliminated candidates) with disposable prototypes, isolated <code>PROPOSED_NOT_MEASURED</code> discovery blueprints, and cryptographic <code>H_C</code> release fingerprints.</sub>
</p>

---

## What Changed in v9.0: From Sentence Polishing (Tier 3) to Proposition-Level 360° Reconstruction (Tier 4–5)

Our own strict blind post-mortem of v8.0 exposed why local prose polishing hits a Tier 3 ceiling: it can add local intuition while leaving inherited baseline defects (tabular-only placeholder figures, diagrammatic boundary bugs, dangling figure references, opaque appendix-tag walls, missing main-body proof transitions) and uncompensated word bloat untouched. **Paper Studio v9.0** closes every one of those gaps with five deterministic + LLM-led engineering layers (`paperstudio/v9/`):

| Bottleneck in Surface/Local Editing | How **Paper Studio v9.0** Solves It |
|---|---|
| **Inherited Defects Hide Behind "0 Edit Regressions"** — dangling `Figure 4`/`Figure 5`, fake tabular figures, and 40+ opaque appendix tags survive untouched | **Layer 0 Whole-Manuscript Baseline Audit (`baseline_audit.py`)**: separates *incremental edit fidelity* from *whole-manuscript deliverability*. Explicitly blocks dangling `\ref`, hardcoded missing `Figure N`/`Table N` (while properly allowing qualified `Appendix~Figure~N`), layout hacks, and appendix-tag cliffs, and flags tabular-only fake figures. |
| **Silent Epistemic Escalation & Unchecked Proof Transitions** — prose gets smoother while hypotheses silently turn into theorems or key proof steps remain unstated | **Layer 1 & 4 `ClaimGraph` & Epistemic Conservation (`claim_graph.py`)**: enforces acyclic dependency DAGs, tracks narrative debt-payoff latency, requires indispensable proof obligations in the main body, and strictly forbids escalating epistemic strength (`open_problem < definition < future_prediction < mechanistic_hypothesis < data_supported_inference < empirical_observation < proved_theorem`) or dropping assumptions/limitations. |
| **Fake Text-Box Figures & Unverified Diagram Math** — decorative multi-box pipelines or slot-allocation bugs (`d=0` overflow) slip past prose-only checks | **Layer 3 Math-Driven Vector Visual Contracts (`visual_spec.py`)**: hard-rejects `DECORATIVE_PIPELINE_BOXES` (`0.0%` in 134 classics vs. `20.0%` in controls!), evaluates numerical boundary assertions (`d=0`, `d=s`, degenerate limits) via a strictly whitelisted, bounded AST interpreter (`safe_eval_math_assertion`), verifies TikZ structure, and compiles real vector PDFs via `pdflatex` or `tectonic`. |
| **Local Bloat, Hype Adverbs & Cross-Section Repetition** — adding `+8.6%` prose, `Surprisingly/Remarkably`, title-duplicate questions, and 4× rate recaps | **Layer 2 & 5 Distributional Semantic Flow, Symbol Forensics & Subtraction Pass (`semantic_flow.py`)**: measures zero-LLM `Q1→Q4` primitive persistence and Escalation Ratio, runs LaTeX-aware symbol forensics (distinguishing ResNet/Attention mid-sentence `, however,` from sentence-initial `However,`), enforces the Parenthesis Deletion Test, catches evaluative adverbs and title-duplicate questions, and flags uncompensated bloat (`> +5%`). |
| **Structural Routes Never Compete Under Hard Gates** — macro reordering stays a plan instead of a verified candidate | **Layer 2 Constrained Dual-Gate Structural Competition (`reconstruction.py`)**: ranks full structural candidates against `R0_original` under five mandatory gates (`incremental_fidelity`, `epistemic_conservation`, `reverse_verified`, `visual_boundary`, `within_page_limit`) plus paired 4-version ablation (`A_original`, `B_surface_only`, `C_structure_only`, `D_full_360_v9`). |

---

## 179-Paper Three-Layer Empirical Study (134 Classics vs. 45 Controls · 0 Missing)

Packaged directly in `paperstudio/corpus/data/semantic_symbol_laws_v9.json` and exposed via `paperstudio standard --v9 --type <track>` and `GET /api/v9/laws`:

1. **Layer 1 — Deep Semantic Genome (179/179 Full-Prose Readers, all 6 ordinal scores $q < 10^{-10}$):**
   - **Primitive Radiation** (`4.43` vs `2.69`, $\delta = +0.873$), **Intuition Before Formalism** (`4.32` vs `2.71`, $\delta = +0.840$), **Figure–Prose Complementarity** (`4.25` vs `2.78`, $\delta = +0.785$), **Prediction-Error Strength** (`4.14` vs `2.53`, $\delta = +0.779$), **Semantic Escalation Discipline** (`4.29` vs `2.91`, $\delta = +0.761$), **Epistemic Honesty Calibration** (`4.21` vs `3.04`, $\delta = +0.684$).
   - **Zero Decorative Pipeline Boxes** (`0.0%` Classics vs `20.0%` Controls, $q < 10^{-4}$); **Single Unifying Primitive** (`85.8%` vs `46.7%` Multi-Module Pipelines, $q < 10^{-8}$); **Zero Incremental Gap-Fill Hooks** (`0.0%` vs `42.2%`, $q < 10^{-12}$); **Markov `PRIMITIVE_SWAP → INTUITION_BRIDGE / FIRST_PAYOFF`** (`89.6%`).
2. **Layer 2 — Zero-LLM Distributional Semantic Flow (Track-Invariant Universal Laws):**
   - **`Q1 → Q4` Core Primitive Persistence:** **`32.39%`** vs. **`27.72%`** ($\delta = +0.458$, $q < 10^{-4}$, **5-track Kruskal–Wallis $p_{\text{KW}} = 0.9976$**).
   - **Escalation Ratio (Local Cohesion / Distant Redundancy):** **`1.440`** vs. **`1.369`** ($\delta = +0.269$, $q = 0.0345$).
3. **Layer 3 — 42-Dimension Symbol & Rhythm Forensics (7 BH-FDR Universal Laws + 18 Kruskal–Wallis $q < 0.01$ Track Differentiators):**
   - Lower sentence-initial `However,` (`0.49` vs `0.87`/1k, $\delta = -0.418$, $q = 0.0012$), higher semantic parenthetical asides `()` (`9.07` vs `5.63`/1k, $\delta = +0.359$, $q = 0.0068$), em-dashes `—` (`0.54` vs `0.18`/1k, $\delta = +0.300$, $q = 0.0328$), main-body `?` (`1` vs `0`, $\delta = +0.275$, $q = 0.0331$), explicit hypothesis voice ($\delta = +0.254$, $q = 0.0368$), ultra-short $\le 8$-word punch sentences ($\delta = +0.273$, $q = 0.0384$), and comma-free declarative sentences ($\delta = +0.272$, $q = 0.0384$).
   - **18 features stratify the 5 tracks at $q < 0.01$** (e.g., Theory uses `31.03` formula `()`/1k and late Related Work; Architecture/Nature use `17.2–18.2` hyphenated compounds/1k and `0` median questions; LLM/RL Empirical uses `2.5` median questions).

---

## Real End-to-End Validation: 3-Way Dual-Model Air-Gapped Blind Evaluation

### 1. v9.0 360° Five-Surgery Reconstruction on a 45-Page ICML Theory Submission (*Synchronization in Top-Quantile Arm Identification*)

We ran a **full Tier 4–5 five-surgery reconstruction** on a real unseen 45-page ICML theory paper:
- **Deterministic Layer 0–5 Transformation:** `deliverable_clean: False (2 BLOCK, 1 WARN) → True (0 BLOCK, 0 WARN)`; tabular-only fake figures `3 → 0` (replaced with 2 compiled, visually verified vector TikZ diagrams: Page-1 2-panel Decision Tree + 5-Partition Impossibility Chart, and §4 Unified Commitment/Cancellation Timeline + Menu-Exponent Derivation fixing the original Fig. 2 `d=0` slot-overflow bug!); opaque main-body appendix tags `40 → 5`; added §3.2 4-Stage Algorithm Table 2, promoted formal `Proposition 1` (deadline-cancellation ablation), closed both main-body proof gaps (`t > l* ⇒ n_{t-1} ≤ n_{l*} ≤ z` and `Z_i = min(P_i/H_0, z_{i+1}) ⇒ z_{i+1+r} ≥ 4^r z`), and kept net length strictly flat (`+0.23%` vs. v8.0's `+8.57%` bloat; `0.0` evaluative adverbs).
- **Honest Two-Round Adversarial Verification:** In Round 1, blind Codex (Astra 6.3 Ultra) caught localized rewrite precision slips (e.g., `"separate minima each have order s"` vs. `"maximum of separate minima"`, `D_J = J^{1-d/s}` vs. `D_J ≥ J^{1-d/s}`, and distinguishing `s - w_i` full-rate slots from `s - max(0, t_i - d)` unpaid post-`t_i` slots). Fixing all 12 localized catches yielded a **100% unanimous 4/4 sweep** in Round 2 across **4 physically air-gapped, position-swapped evaluators** (2 fresh Codex Astra 6.3 Ultra + 2 fresh Antigravity Neon; zero metadata leakage, `0%` position bias):

| 3-Way Blind Metric (4 Air-Gapped Evaluators · Swapped Orders · Zero Leakage) | Original | v8.0 (Local Polish) | **v9.1 360° (5 Surgeries)** | Δ vs. Original |
|---|---:|---:|---:|---:|
| **Ranked #1 Overall (Codex ×2 + Antigravity ×2)** | 0 / 4 | 0 / 4 | **4 / 4 (100% Sweep)** | **Unanimous** |
| **Whole-Manuscript Factual Veto** | 0 / 4 | 0 / 4 | **0 / 4 (Clean)** | — |
| **5 Closed-Book Comprehension Tasks (`PASS` Rate)** | `4 / 20` (`20%`) | `4 / 20` (`20%`) | **`20 / 20` (`100% PASS`)** | **`+80 pp`** |
| **5 Closed-Book Comprehension Mean (0–10)** | `4.73` | `5.04` | **`9.14`** *(Codex `9.05`, AGY `9.22`)* | **`+4.41`** |
| **ICML Overall Rating (1–10)** | `5.13` | `4.90` | **`7.40`** *(Codex `6.35`, AGY `8.45`)* | **`+2.27`** |
| **Refactoring Tier (1–5)** | `2.65` | `2.60` | **`4.35`** *(Codex `4.15`, AGY `4.55`)* | **`+1.70`** |
| **Scientific Fidelity & Proof Checkability (0–10)** | `5.15` | `5.23` | **`7.95`** | **`+2.80`** |
| **Curiosity Pull & Momentum (0–10)** | `5.23` | `5.45` | **`8.73`** | **`+3.50`** |
| **Memorability & Unifying Primitive (0–10)** | `5.28` | `5.38` | **`8.90`** | **`+3.62`** |
| **Visual & Structural Clarity (0–10)** | `3.78` | `3.35` | **`8.55`** | **`+4.77`** |
| **Author Voice Restraint (0–10)** | `8.05` | `4.88` *(regressed)* | **`8.30`** *(beats Orig!)* | **`+0.25`** *(+3.42 vs v8)* |

> **Honest Disclosure:** All automated blind evaluations are `model_simulation` (not human peer review or 48–72h human delayed-recall trials, which are supported separately via `paperstudio blind probe`). Because standalone main-body `.tex` trials intentionally omit the external appendix proofs, Codex conservatively caps standalone ICML overall ratings around `6.3–6.4` without full appendix certification while awarding `9.05/10` (`10/10 PASS`) on all five main-body comprehension & verification tasks.

### 2. Prior Unseen Multi-Domain Validation (`arXiv:2603.20987`, `2510.21945`, `2410.11842`, `2507.23428`)

Previously verified end-to-end across 4 unseen arXiv manuscripts spanning Theory, Diffusion Transformer Interpretability, Architecture, and AI4Science (`4/4` sweep on `U4 arXiv:2603.20987` with `0%` position bias, `+3.50` Curiosity, `+4.25` Boundary Honesty; `29 Rev / 6 Tie / 1 Orig` across 36 prior cross-domain trials).

---

## 30-Second Quickstart (Zero API Keys Required)

```bash
git clone https://github.com/xiemonb666/The-Best-Paper.git
cd The-Best-Paper

# Base installation (CLI + Bilingual Web Studio + v9.0 5-Layer Engine + Lossless Patcher)
pip install .

# Optional: enable 1:1 PDF visual overlay rendering & PyMuPDF layout metrics (AGPL-3.0 extra)
pip install ".[pdf]"

# Check Python, PyMuPDF, LaTeX compiler (tectonic/pdflatex), v9.0 179-paper laws & frontend bundle
paperstudio doctor

# Print the v9.0 179-paper Three-Layer Scientific Writing Constitution for your track
paperstudio standard --v9 --type theory

# Run Layer 0 Deliverability + Layer 2/5 Semantic Flow & Subtraction Audit on any .paperproject
paperstudio open examples/mini_residual_study/main.tex --project ./mini.paperproject
paperstudio v9-audit ./mini.paperproject --track architecture_mechanism
paperstudio studio ./mini.paperproject
```

---

## Project Layout & Engineering Verification

- **`paperstudio/v9/` (New in v9.0):**
  - `baseline_audit.py` — Layer 0 Whole-Manuscript Deliverability & inherited defect auditor.
  - `claim_graph.py` — Layer 1 & 4 Proposition DAG, Proof Obligations, Debt-Payoff Latency & Epistemic Conservation.
  - `visual_spec.py` — Layer 3 Math-Driven Vector Visual Contracts, whitelisted bounded AST `safe_eval_math_assertion`, decorative pipeline veto & TikZ (`pdflatex`/`tectonic`) compiler.
  - `reconstruction.py` — Layer 2 Dual-Gate Constrained Candidate Ranking (`R0_original` always eligible) & Paired 4-Version Ablation scorer.
  - `semantic_flow.py` — Layer 2 & 5 Zero-LLM Distributional Semantic Flow, LaTeX-Aware 42-Dim Symbol Forensics, Parenthesis Deletion Test & Subtraction Pass.
- **`paperstudio/v8/`, `corpus/`, `ingest/`, `guard/`, `citation/`, `patch/`, `storage/`, `editorial/`, `eval/`, `server/`, `cli.py` (32 commands):** Reversible structural AST compiler, P1 materialized re-ingestion & 7-part fingerprint $H_C$, packaged `semantic_symbol_laws_v9.json` (179-paper 3-layer laws) + `deep_craft_dossiers_v8.json` (134 classics) + `transferable_operators_v8.json` (612 anonymized operators), CrossRef/OpenAlex/arXiv citation verifier, SQLite WAL undo/redo, and FastAPI `/api/v9/laws` + `/api/projects/{id}/v9-audit`.
- **Bilingual Web Studio (`frontend/`):** React + TypeScript + locally bundled KaTeX/Inter/JetBrains Mono (zero CDN calls), EN/中文 switcher, Paper/Warm/Dark themes, new **`V9SemanticAuditPanel`** (Layer 0 Deliverability before/after + Layer 2 Flow + Layer 5 Subtraction & Voice), `V8TournamentPanel`, 1:1 synchronized Dual-PDF canvas, and Blind Lab Dashboard.
- **Verification:** **`1,159`** backend pytest (including **89 v9.0 unit/API/CLI/live-TikZ tests** + **14 v8.0 counterfactual tests**) + **`18`** frontend Vitest (**`1,177` total passing, 0 failed**), `ruff check` 0 warnings, `paperstudio package-skill` verified (`dist/paper-studio-skill-v9.0.0.zip`), and live `1440×900` EN/中文 browser QA passing with 0 console errors and 0 HTTP 4xx/5xx responses.

## License

MIT License — see [LICENSE](./LICENSE). Third-party scholarly papers in the 179-paper empirical benchmark are cited by metadata/URL/SHA-256 only; zero copyrighted PDFs are redistributed. Optional PyMuPDF rendering (`pip install ".[pdf]"`) is a separate AGPL-3.0 dependency installed only when opted in.
