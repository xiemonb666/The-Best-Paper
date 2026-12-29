<div align="center">

# The Best Paper

### *Turn rigorous, formula-dense research into papers peers actually want to read—and remember days later.*

<p>
  <a href="./README.zh-CN.md"><img src="https://img.shields.io/badge/文档-简体中文-18181b?style=flat-square" alt="简体中文"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-047857?style=flat-square" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Version-v7.0.0-0f172a?style=flat-square" alt="Version v7.0.0">
  <img src="https://img.shields.io/badge/Python-3.11%2B-2563eb?style=flat-square" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/Empirical%20Standard-110%20Classics%20%2B%2045%20Controls-7c3aed?style=flat-square" alt="110 Classics + 45 Controls">
  <img src="https://img.shields.io/badge/Tests-725%20Passing-16a34a?style=flat-square" alt="725 Tests Passing">
  <img src="https://img.shields.io/badge/Local--First-Zero%20Telemetry-0f172a?style=flat-square" alt="Local-First">
</p>

**English** · [简体中文](./README.zh-CN.md) · [7 Epistemic Laws & Empirical Standard (EN)](./BEST_PAPER_WRITING_STANDARD.md) · [写作标准 (中文)](./BEST_PAPER_WRITING_STANDARD.zh-CN.md) · [Agent Skill (`SKILL.md`)](./skill/paper-studio/SKILL.md)

</div>

---

> **Why does a deeper plain ResNet have *higher* training error when it strictly contains the shallow solution?**
> That single concrete paradox makes a reader pause, form a prediction, and *want* to see the next formula.
>
> **The Best Paper** (*Paper Studio v7.0*) is a local-first, open-source scientific paper diagnosis, epistemic refactoring, and 1:1 bilateral PDF review workbench. Built around **7 Deep Epistemic Construction Laws**, a **110-classic vs. 45-control empirical benchmark (Cliff's Delta)**, a **deterministic Scientific Claim Guard**, **Gate 1–4 Human-in-the-Loop Approval**, **Native-Host Zero-Key Agent Mode**, and **Air-Gapped Dual-Model Bidirectional Blind Verification**.

<p align="center">
  <img src="./docs/assets/studio-dual-pdf.png" alt="Paper Studio v7.0 1:1 Bilateral PDF Review Workbench with Left Accent Bar and Pinned Popover" width="96%" />
  <br />
  <sub><b>1:1 Bilateral Original-vs-Revised PDF Studio (EN / 中文 · Paper / Warm / Dark):</b> real Tectonic-compiled PDFs side by side, clean Okabe-Ito Left Accent Bar annotations (plus Outer Frame / Ink Tint / Clean toggles), pinnable floating review popover with inline red→green sentence diffs, Gate 3 independent scores, Scientific Claim Guard checks, and one-click refinement prompts.</sub>
</p>

---

## Why Generic AI Polishers Ruin Strong Research (and How v7.0 Fixes It)

Ask a generic LLM to "improve my paper" and you routinely get four silent failure modes:

| Failure Mode of Generic AI Editing | How **The Best Paper (v7.0)** Prevents It |
|---|---|
| **Surface Polishing Without Elevation** — tweaks adjectives or injects fake rhetorical `?` questions instead of surfacing the real intellectual paradox | **7 Deep Epistemic Construction Laws** (`SCIENTIFIC_CRAFT_CODEX`) + explicit **Paper Epistemic Model** (core question, belief-update tension steps, notation ledger, claim-evidence links, figure roles, 90-second skim-stack audit) + tunable `architectural_lift` vs. `surgical_polish` intensity. |
| **Silent Scientific Drift** — drops assumptions, flips quantifiers ($\forall\exists \leftrightarrow \exists\forall$), alters numbers/denominators, or hallucinates citations | **Deterministic Scientific Claim Guard** (hard syntax/LaTeX/ref/citation/bundle checks that can *never* be bypassed + author-signable heuristic checks) + **Anti-Hallucination Citation Verifier** (CrossRef / OpenAlex / arXiv) + **Factual-Error-First Veto** across isolated reviews. |
| **Broken Multi-Section Coherence** — rewrites paragraph 3 while stranding paragraph 4's antecedent or leaving half the paper in a different voice | **Atomic Co-Required Upgrade Bundles** (`bundle_id` + `co_required` dependencies), **Whole-Manuscript Coherence Charter + Running Ledger**, **Stage 5.5 Post-Merge Stitcher**, and deterministic seam checks (dangling anaphora, caption-body duplication, cold handoffs, voice splits). |
| **Black-Box Overwrites & Self-Grading** — edits your `.tex` without approval and grades its own edits in the same conversation | **Gate 1–4 Closed Loop**: Gate 1 lists every issue for selective approval (`paperstudio approve --skip ...` is **code-enforced** at Gate 2!) → Gate 2 produces coherent elevations + real bilateral Tectonic PDFs → Gate 3 scores every edit in a **fresh isolated context** (1-harness or 2-harness per config) → Gate 4 exports lossless `.tex` + `.diff` + reverse patch + `review-bundle.zip` for external discussion. |

---

## 7 Deep Epistemic Construction Laws (Beyond Surface Word-Counts)

Real classic papers (*ResNet*, *Attention Is All You Need*, *GAN*, *AlphaFold 2*, *FlashAttention*, *GraphCast*, *LoRA*, *DPO*, *GPT-3*) do not win because of magical word counts. Paper Studio v7.0 organizes diagnosis and rewriting around seven transferable epistemic laws:

<p align="center">
  <img src="./docs/assets/studio-360-standard.png" alt="Paper Studio v7.0 — 7 Deep Epistemic Construction Laws" width="96%" />
  <br />
  <sub><b>First-Principles Elevation Engine:</b> Promise–Evidence Conservation, Epistemic Belief-Update Arc (Never Fake Conflict), Competing-Explanation Elimination Ladder, Conceptual Compression & Exact Baseline Reduction, Progressive Disclosure & 90-Second Skim-Stack, Epistemic Figure Roles & Non-Redundant Captions, and Restrained Author Voice & Honest Boundaries.</sub>
</p>

### Empirical Control-Group Validation: 110 Verified Classics vs. 45 Ordinary arXiv Controls

We measured **110 SHA-256 verified landmark papers** across **5 clean research tracks** (plus **170 indexed primary-source exemplars** total) alongside **45 ordinary arXiv control papers** using **one single unified parser** (`paperstudio/editorial/pdf_metrics.py`) and computed non-parametric **Cliff's Delta ($\delta$)** to separate genuine classic signals from ordinary academic baseline noise:

| Track | N | Main Pages (Med) | Intro Words (IQR) | Fig. 1 on pp. 1–2 | Explicit `?` (Med) |
|---|---:|---:|---:|---:|---:|
| **All Verified Classics (`overall`)** | **110** | 11 | `528–985.5` | 46.4% | **0** |
| **Natural Science & AI4Science (`nature_science_ai4s`)** | **11** | 14 | `519–938.5` | 27.3% | 0 |
| **Theory & Foundations (`theory`)** | **23** | 14 | `718–1427` | 17.4% | 2 |
| **Architecture & Mechanism (`architecture_mechanism`)** | **29** | 10 | `442–815` | 48.3% | 0 |
| **Generative & Vision (`generative_vision`)** | **23** | 9 | `455.5–883.5` | 82.6% | 0 |
| **LLM, RL & Empirical (`llm_rl_empirical`)** | **24** | 10 | `527.3–887.3` | 45.8% | 1 |

> **Honest Control-Group Finding (Cliff's Delta, 110 Classics vs. 45 Ordinary Controls):**
> - **Genuine separation ($|\delta| \ge 0.147$):** self-contained caption depth (`43` vs `40` words, $\delta = +0.243$), tighter intro share (`10.31%` vs `12.99%`, $\delta = -0.244$), lower contrast-word bloat (`1.46` vs `2.06` per 1k words, $\delta = -0.239$), quantitative abstract evidence ($\delta = +0.196$), restrained interrogative count ($\delta = +0.193$), short punchy sentence share ($\delta = +0.158$), and sentence length variation ($\delta = +0.149$).
> - **Baseline sanity priors ONLY ($|\delta| < 0.147$):** `fig1_page` ($\delta = -0.010$), `defensive_phrase_per_1k` ($\delta = -0.028$), `max_visual_drought_pages` ($\delta = +0.052$), `fig1_area_pct` ($\delta = +0.064$), and `main_body_figures` ($\delta = +0.075$). Paper Studio labels these honestly as **Sanity Prior Only**—never optimizing surface counters blindly.

<p align="center">
  <img src="./docs/assets/studio-cliffs-delta.png" alt="110 Classics vs 45 Ordinary arXiv Controls Cliff's Delta Validation Table" width="96%" />
  <br />
  <sub><b>Control-Group Statistical Transparency:</b> live Swiss IQR range bars paired with explicit Cliff's Delta discriminative tags (<code>Discriminative</code> vs. <code>Sanity Prior Only</code>) computed offline by the same unified extractor.</sub>
</p>

---

## Honest End-to-End Validation on 3 Brand-New Unseen Cross-Domain Papers

To avoid cherry-picking or benchmark leakage, we validated Paper Studio v7.0 end-to-end on **three completely unseen 2024–2025 arXiv LaTeX papers** across three distinct domains (**zero overlap with our 110-paper corpus**). Every paper ran the real v7.0 CLI workflow from raw multi-file `.tex` source through online CrossRef/OpenAlex/arXiv citation audits, Gate 1 selective approval (`--skip` enforcement verified by negative control!), Gate 2 coherent elevation, Scientific Claim Guard validation, real Tectonic 1:1 bilateral PDF compilation, lossless `export --compile`, external source `sync` + `undo`/`redo`, cross-harness Gate 3 per-edit scoring, and **36 strictly air-gapped bidirectional blind judgments** (**2 independent model families × 3 adversarial roles [`Area Chair`, `Hostile Reviewer #2`, `Cross-Field Reader`] × Forward `X=Orig/Y=Rev` & Swapped `X=Rev/Y=Orig` in separate isolated contexts**):

| Unseen arXiv Paper (Zero Corpus Overlap) | Domain / Size | Bilateral Tectonic PDF & BBox Hits | Raw Blind Preference *(12 Judgments, 0/18 Flips)* | Curiosity Pull Δ | Memorability Δ | Intro Pacing Δ | Formula & Visual Δ | Coherence Δ | Restrained Voice Δ | Scientific Fidelity Δ *(100% Honest)* |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| **`arXiv:2510.21945`** *Generalization Bounds for Rank-Sparse Neural Networks* | Theory (64 pp, 12 files) | `64 → 63 pp` · `10/11` hits | **9 Rev / 3 Tie / 0 Orig** *(0 flips)* | **`+1.73`** (`5.71→7.44`) | **`+1.79`** (`5.82→7.61`) | **`+1.59`** (`5.33→6.92`) | **`+1.19`** (`4.93→6.12`) | **`+1.35`** (`5.78→7.13`) | **`+0.90`** (`5.73→6.63`) | **`-0.12`** (`5.82→5.70`) |
| **`arXiv:2410.11842`** *MoH: Multi-Head Attention as Mixture-of-Head Attention* | Architecture (24 pp, 9 figs) | `24 → 23 pp` · `19/19` hits | **11 Rev / 1 Tie / 0 Orig** *(0 flips)* | **`+1.69`** (`6.08→7.77`) | **`+1.66`** (`6.35→8.01`) | **`+1.80`** (`5.84→7.64`) | **`+1.87`** (`6.17→8.04`) | **`+1.50`** (`6.13→7.63`) | **`+2.55`** (`4.78→7.33`) | **`+1.16`** (`5.61→6.77`) |
| **`arXiv:2507.23428`** *Merging Memory and Space: A State Space Neural Operator* | AI for Science (38 pp, 11 figs) | `38 → 39 pp` · `12/12` hits | **9 Rev / 2 Tie / 1 Orig** *(0 flips)* | **`+1.66`** (`6.21→7.87`) | **`+1.72`** (`6.20→7.92`) | **`+1.33`** (`6.28→7.61`) | **`+1.31`** (`6.03→7.34`) | **`+0.73`** (`6.15→6.88`) | **`+1.16`** (`4.91→6.07`) | **`-0.14`** (`5.33→5.19`) |
| **Combined Across All 3 Unseen Papers** | **36 Judgments / 18 Pairs** | **3/3 Compiled & Exported** | **29 Rev / 6 Tie / 1 Orig (0/18 flips)** | **`+1.69`** | **`+1.72`** | **`+1.57`** | **`+1.46`** | **`+1.19`** | **`+1.54`** | **`+0.30` mean** *(+1.16 / -0.12 / -0.14)* |

<p align="center">
  <img src="./docs/assets/studio-blind-eval.png" alt="Paper Studio v7.0 Bidirectional Blind Evaluation Dumbbell Plot on Unseen Architecture Paper MoH" width="96%" />
  <br />
  <sub><b>Bidirectional Blind Evaluation Dashboard (Unseen Architecture Paper <code>arXiv:2410.11842</code>):</b> 0 position flips, consistent +1.16 to +2.55 gains across all 7 axes (including Scientific & Math Fidelity via table-to-claim calibration), plus transparent Factual-Error-First Veto tracking.</sub>
</p>

> **Why We Report Every Regression and Veto Transparently (`-0.12` on `U1b`, `-0.14` on `U3`):**
> - **When claim calibration is disciplined (`U2` *MoH*):** air-gapped Gate 3 passed **19/19** edits (`8.30/10` mean, `0` factual fails) and Scientific Fidelity jumped **`+1.16`**, because edits actively tightened four prose-vs-table overclaims (`TransNeXt-B` 75% vs 50%, matched-budget DiT FID, Acc/FID vs sFID, and sparse-matmul absolute latency).
> - **When Round-1 edits over-sharpened (`U1b` & `U3`):** our air-gapped Gate 3 scorer and Factual-Error-First Veto **immediately caught** exact differential slips—such as omitting Theorem 3's additive $L^3$ term in a `U1b` contribution summary, writing `"Section 3"` instead of `Section 4` in `U3` Fig. 2's caption, and escalating `"subsumes"` to `"strictly subsumes"`—so authors catch them *before* accepting!
> - **Real pre-existing published-paper errata surfaced as `scientific_gap` / blind vetoes:** `rank(M_1) <= tau` (instead of index $T$) in `U1b`'s proof sketch, `+1M` router parameters vs. `"without increasing parameters"` in `U2`, and `p = 2.2 × 10^-15` summarized as `p < 10^-15`, `"squared norm"` for Euclidean $\|\cdot\|_2$, leaked `\sam{...}` coauthor macro, uncaptioned Table 1, raw `memory_0..3` legend keys, and Burgers `"temporal"` vs. `"spatial"` resolution mismatch in `U3`.
> - *Scientific disclosure:* Blind panels are strictly tagged `model_simulation` and never replace real human 48–72h delayed-recall studies (supported via `paperstudio blind probe`).

---

## Architecture: Gate 1–4 Workflow & Native-Host Zero-Key Mode

```mermaid
flowchart LR
    A["Original Paper\n(.tex / .zip / .md / .pdf)"] --> B["Gate 1: Epistemic Diagnosis\n7 Laws + PaperEpistemicModel\n+ Citation & 360° Audit"]
    B --> C{"Gate 1 Human Approval\nWeb Checklist / CLI --skip\n(Code-Enforced Skip Guard)"}
    C -->|Approved Plan| D["Gate 2: Coherent Elevation\nAtomic Bundles + Stage 5.5 Stitcher\n+ Deterministic Claim Guard\n+ 1:1 Tectonic Bilateral PDF"]
    D --> E["Gate 3: Isolated Per-Edit Scoring\nFresh Context (1 or 2 Harnesses)\nFidelity Veto + 4-Axis 1–10 Score"]
    E --> F["Gate 4: Visual Studio & Export\nLossless .tex + .diff + reverse.json\n+ review-bundle.zip + External Sync"]
```

- **Native-Host Mode (Zero Extra API Keys!):** Already inside Antigravity, Codex, or Claude Code? Export a deterministic, schema-validated packet with `paperstudio packet <proj> --stage diagnose|optimize|score --out packet.json`, let your active host agent inspect the full paper & figures directly, and round-trip via `paperstudio ingest-plan` → `paperstudio approve` → `paperstudio ingest-proposals` → `paperstudio ingest-scores`.
- **Direct Provider Mode:** Supports local offline deterministic mode (`--provider offline`), local Ollama (`--provider ollama`), local Codex CLI (`--provider codex_cli`), and OpenAI-compatible / Anthropic / Gemini endpoints (all behind explicit privacy disclosure and budget caps).

---

## 30-Second Quickstart (Zero API Keys Required)

### 1. Install

```bash
git clone https://github.com/xiemonb666/The-Best-Paper.git
cd The-Best-Paper

# Base installation (CLI + Web Studio + offline deterministic diagnostics + lossless LaTeX/MD patcher)
pip install -e .

# Optional: enable 1:1 PDF visual overlay rendering & PyMuPDF layout metrics (AGPL-3.0 optional extra)
pip install -e ".[pdf]"

# Check local Python, PyMuPDF, LaTeX compiler (tectonic/pdflatex/latexmk), corpus & frontend bundle
paperstudio doctor
```

### 2. Run on the Bundled Self-Contained Sample Paper (`examples/mini_residual_study`)

```bash
# 1. Import the sample LaTeX manuscript (immutable SHA-256 original archive)
paperstudio open examples/mini_residual_study/main.tex --project ./mini.paperproject

# 2. Gate 1: Run offline deterministic diagnosis (zero external calls, zero edits)
paperstudio diagnose ./mini.paperproject --provider offline

# 3. Inspect or export Gate 1 approval bundle (or approve selectively via --skip)
paperstudio bundle ./mini.paperproject --kind diagnosis --out ./mini_diagnosis.zip
paperstudio approve ./mini.paperproject --all

# 4. Launch the Bilingual Visual Web Studio (EN / 中文 · Paper / Warm / Dark)
paperstudio studio ./mini.paperproject

# 5. Export lossless .tex + changes.diff + reverse.json + offline HTML report (and verify compilation)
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
paperstudio bundle ./my_paper.paperproject --kind review --out ./review_bundle.zip
paperstudio studio ./my_paper.paperproject
```

---

## Project Layout & Engineering Quality

- **Core Engine (`paperstudio/`):** `models.py` (v7 epistemic & bundle schemas), `ingest/` (multi-file LaTeX/MD/PDF + exact bbox locator), `guard/` (deterministic science + merged + syntax guards), `citation/` (CrossRef/OpenAlex/arXiv anti-hallucination verifier), `patch/` (lossless byte-span patcher, Tectonic/LaTeX compiler, reverse recovery), `storage/` (SQLite append-only Undo/Redo + external source `sync`), `editorial/` (7-stage pipeline, unified `pdf_metrics.py`, whole-paper coherence, Cliff's Delta benchmark audit), `corpus/` (170 verified exemplars + schema 2.0 empirical laws), `eval/` (11-point blind probes + bidirectional blind panel), `server/` (FastAPI offline-bundled API), `cli.py` (30 commands).
- **Bilingual Web Studio (`frontend/`):** React + TypeScript + locally bundled KaTeX, Inter, and JetBrains Mono (zero CDN calls), EN/中文 switcher, Paper/Warm/Dark reading themes, 1:1 bilateral PDF overlay canvas (`Accent Bar` / `Outer Frame` / `Ink Tint` / `Clean`), `Ctrl+F` search, resizable drawer, Gate 1 Approval modal, Export Preflight guard, and Blind Lab Dumbbell Plot.
- **Agent Skill (`skill/paper-studio/SKILL.md`):** Native English-first skill specification with built-in Native-Host Mode, Gate 1–4 protocol, and 7 Deep Epistemic Construction Laws (`paperstudio package-skill` packages a SHA-256 verified ZIP).
- **Verification:** `725` pytest unit & integration tests passing, `ruff` clean, clean isolated `venv` install verified, live multi-viewport (`1280×800`, `1440×900`, `1920×1080`) browser QA passing with 0 console errors and 0 failed requests.

## License

MIT License — see [LICENSE](./LICENSE). Third-party scholarly papers referenced in the empirical benchmark are cited by metadata/URL/SHA-256 only; zero copyrighted PDFs are redistributed in this repository. Optional PyMuPDF rendering (`pip install -e ".[pdf]"`) is a separate AGPL-3.0 dependency installed only when opted in.
