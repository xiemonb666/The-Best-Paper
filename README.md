<div align="center">

# The Best Paper

### *Turn rigorous, formula-dense research into papers peers actually want to read—and remember days later.*

<p>
  <a href="./README.zh-CN.md"><img src="https://img.shields.io/badge/文档-简体中文-18181b?style=flat-square" alt="简体中文"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-047857?style=flat-square" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-2563eb?style=flat-square" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/Empirical%20Standard-110%20Verified%20Papers-7c3aed?style=flat-square" alt="110 Verified Papers">
  <img src="https://img.shields.io/badge/Dual--Model%20Blind%20Eval-16%2F16%20Clean%20Sweep-059669?style=flat-square" alt="16/16 Blind Verified">
  <img src="https://img.shields.io/badge/Tests-432%20Passing-16a34a?style=flat-square" alt="432 Tests Passing">
  <img src="https://img.shields.io/badge/Local--First-Zero%20Telemetry-0f172a?style=flat-square" alt="Local-First">
</p>

**English** · [简体中文](./README.zh-CN.md) · [110-Paper 360° Writing Standard](./BEST_PAPER_WRITING_STANDARD.zh-CN.md) · [Agent Skill (`SKILL.md`)](./skill/paper-studio/SKILL.md)

</div>

---

> **Why does ResNet's deeper network have *higher* training error when it strictly contains the shallow solution?**
> That single concrete paradox makes a reader pause, form a prediction, and *want* to see the next formula.
>
> **The Best Paper** (*Paper Studio*) is a local-first open-source scientific paper diagnosis, refactoring, and bilateral PDF review workbench. It distills **360° structural and prose laws from 110 verified elite papers** (including *ResNet*, *Attention*, *GAN*, *AlphaFold 2*, *GraphCast*, *GPT-3*, *ControlNet*, *VAR*, *Flow Matching*, and 17 *Nature / Science / AI4Science* landmarks) into a reusable, zero-template writing engine—protected by a **deterministic Scientific Claim Guard**, a **Two-Gate Human Approval Loop**, and **Dual-Model Bidirectional Blind Verification**.

<p align="center">
  <img src="./docs/assets/studio-dual-pdf.png" alt="Paper Studio 1:1 Bilateral Colored-Ink PDF Review Workbench" width="96%" />
  <br />
  <sub><b>1:1 Bilateral Original-vs-Revised PDF Studio:</b> colored-ink sentence-level highlights (9 problem dimensions on left, emerald upgrades on right), synchronized continuous scroll, inline red→green diffs, independent per-edit scorecards, multi-select refinement prompts, and one-click approval/comparison bundles.</sub>
</p>

---

## Why Generic AI Polishers Ruin Great Papers (and How We Solve It)

Ask a generic LLM to "improve my paper" and you usually get four silent disasters:

| Failure Mode of Generic AI Editing | How **The Best Paper** Prevents It |
|---|---|
| **AI Tutor & FAQ Spam** — injects 20–30 rhetorical `?` questions before trivial derivations and flattens sharp author hooks | **Empirically calibrated on 110 elite papers**, where the median explicit `?` count across the entire main body is **`0` (IQR `0–2`)**. Deterministic `question_flood_ai_tone` detector + author-voice preservation rules. |
| **Silent Scientific Drift** — subtly swaps quantifier order ($\forall\exists \leftrightarrow \exists\forall$), drops assumptions, flips units/denominators, or fabricates citations | **Deterministic Scientific Claim Guard** + **Anti-Hallucination Citation Verifier** (CrossRef / OpenAlex / arXiv) + **Factual-Error-First Veto** across isolated review passes. |
| **Isolated Patch Seams** — polishes paragraph 3 while deleting the antecedent needed by paragraph 4 (`"such a concept"`), or leaves voice split across sections | **Whole-Manuscript Coherence Engine** (`Coherence Charter` + cross-wave `Running Ledger` + `Stage 5.5` post-merge stitcher + deterministic seam detectors for dangling anaphora, caption-body duplication, cold handoffs, and voice splits). |
| **Black-Box Rewrites** — edits your entire `.tex` without asking, leaving you unable to audit or debate changes with coauthors | **Two-Gate Human-in-the-Loop Workflow**: Gate 1 diagnoses & lists ALL issues (reviewed by 2 sessions or 2 harnesses) → **you approve** → Gate 2 executes coherent optimization → Gate 3 scores every edit independently → Gate 4 exports a self-contained comparison bundle for ChatGPT / Codex / Gemini / coauthors. |

---

## The 110-Paper 360° Empirical Writing Standard (Pre-Distilled, O(1) Reusable)

Instead of guessing vague "writing tips" or querying raw databases on every run, we downloaded, SHA-256 verified, and measured **110 unique primary-source elite PDFs** across **5 research tracks** (59 structural, narrative, visual, mathematical, and stylistic metrics + 18 page-anchored deep close reads + `CRAFT_CODEX_12D`), packaged offline right inside the repo:

| Research Track | N | Main Pages / Sections (Med) | Body Word Budget (`Intro / RW / Method / Exp / Disc %`) | Related Work Placement (`Sec 2 / Late / Inline`) | Explicit `?` (Med) | Caption-Body 5-Gram Overlap | Post-Formula Unpacking |
|---|---:|---:|---|---|---:|---:|---:|
| **All Elite Papers (`overall`)** | **110** | 11 pp / 6 sec | `12.7 / 6.0 / 39.0 / 27.3 / 5.3` | `23.6% / 20.0% / 37.3%` | **0** *(0–2)* | **2.21%** | **44.4%** |
| **Nature / Science / AI4Science** | **17** | 13 pp / 5 sec | `12.0 / 0.0 / 40.2 / 31.0 / 6.3` | `11.8% / 17.7% / 58.8%` | 0 | 2.77% | 66.7% |
| **Theory / Math / Stats** | **22** | 14.5 pp / 6 sec | `14.6 / 0.0 / 56.6 / 15.4 / 3.3` | `18.2% / 9.1% / 54.6%` | 2 | 1.70% | 31.3% |
| **Architecture & Mechanism** | **29** | 10 pp / 6 sec | `12.7 / 6.2 / 40.8 / 27.5 / 5.0` | `17.2% / 20.7% / 37.9%` | 0 | 2.19% | 55.0% |
| **Generative & Vision** | **23** | 9 pp / 6 sec | `11.2 / 9.7 / 36.2 / 28.9 / 5.6` | `43.5% / 17.4% / 21.7%` | 0 | 1.56% | 47.2% |
| **LLM / RL / Empirical** | **19** | 10 pp / 6 sec | `13.8 / 7.1 / 26.4 / 43.0 / 7.1` | `26.3% / 36.8% / 15.8%` | 1 | 2.31% | 43.8% |

> **Key empirical discoveries baked into the engine:**
> - **Curiosity without question spam:** Elite papers drive pull-through via expectation-vs-observation paradoxes and minimal concrete counterexamples—median `0` explicit `?` marks, median `0.0 / 1k` defensive filler phrases.
> - **Zero caption copy-paste:** Captions decode visual legends and takeaways with only `2.21%` median 5-gram overlap against adjacent prose.
> - **Track-specific architecture (never one rigid template):** Vision/Generative papers put Figure 1 on pages 1–2 (`82.6%`) and Related Work in Section 2 (`43.5%`); LLM/RL papers defer Related Work late (`36.8%`); Theory papers allocate `56.6%` to formal method/proofs and can replace decorative figures with a single sharp counterexample; Nature/Science landmarks (`AlphaFold 2`, `GraphCast`, `NeuralGCM`, `RFdiffusion`, `DreamerV3`, `DeepSeek-R1`) weave context inline (`58.8%`) and foreground scientific evidence first.

<p align="center">
  <img src="./docs/assets/studio-360-standard.png" alt="110-Paper 360-Degree Structural Anatomy & 12-Dimension Craft Codex" width="96%" />
  <br />
  <sub><b>360° Curiosity & Empirical Benchmark Lab:</b> live comparison of your manuscript (Before → After) against its matched research track, Intro 6-slot budget, 5-act tension curve, whole-manuscript coherence audit, 5-track macro-structure table, and <code>CRAFT_CODEX_12D</code>.</sub>
</p>

---

## Architecture: Two-Gate Human-in-the-Loop & Configurable 1/2-Harness Audits

```mermaid
flowchart LR
    A["Original Paper\n(.tex / .md / .pdf)"] --> B["Gate 1: Diagnose Only\n(Zero Text Edits)"]
    B --> B2["Peer Cross-Review\n1 Harness: 2 Isolated Sessions\n2 Harnesses: Dual-Model Audit"]
    B2 --> C{"User Approval\nIn-Chat or Export\ndiagnosis-bundle.zip"}
    C -->|Approved Plan| D["Gate 2: Coherent Optimization\nCoherence Charter + Stage 5.5 Stitcher\n+ Tectonic 1:1 Bilateral PDF"]
    D --> E["Gate 3: Isolated Per-Edit Scoring\n(1-Harness or 2-Harness per Config)\nFidelity Veto + 4-Axis 1-10 Score"]
    E --> F["Gate 4: Visual Studio & Export\nreview-bundle.zip for ChatGPT/Codex/Gemini\n+ Multi-Select Refinement Prompts"]
```

- **Strict Harness-Count Discipline:** By default (when you do not ask for two harnesses), every review gate automatically runs a **brand-new isolated conversation on your single harness** (`single_harness_two_session` / `single_harness_isolated`)—never grading its own homework in the same context. Only when you explicitly request two harnesses (`--harnesses 2` / *"use two harnesses"*) does it invoke dual-harness peer review.
- **Lossless Source Round-Trip:** Immutable SHA-256 source storage + exact byte/char span anchors (`\input`, `\include`, custom macros, comments, labels, BibTeX preserved byte-for-byte) + local SQLite Undo/Redo history.

---

## Empirical Validation: Honest Round 1 → Round 2 → Round 3 Dual-Model Blind Evaluation

To avoid cherry-picking, we tested Paper Studio end-to-end on a real, already-polished **COLT 2026 theory paper** (`H1_theory`, *Proper Sample Compression Requires Exponential Size*) using **strictly air-gapped, order-swapped, 4-role × 2-model bidirectional blind evaluation** (`Area Chair`, `Cross-Field Reader`, `Hostile Reviewer #2`, `Exposition Editor` × **Codex Astra 6.3** & **Antigravity Gemini Neon** × Forward `X=Orig/Y=Rev` & Swapped `X=Rev/Y=Orig` = **16 isolated blind judgments per round**, with hard **Factual-Error-First Veto**):

| Blind Round | What Happened (100% Honest Evidence) | Codex Astra 6.3 (4 pairs / 8 reviews) | Antigravity Gemini Neon (4 pairs / 8 reviews) | Factual Fidelity Pass | Consistent Revised Wins |
|---|---|---:|---:|---:|---:|
| **Round 1** *(v5.0 draft)* | **Caught over-editing:** old draft injected ~30 mechanical FAQ questions and flattened author hooks | 4/8 rev *(2 flips)* | 1/8 rev *(1 flip)* | 16 / 16 | 1 / 8 pairs |
| **Round 2** *(v6.2 initial)* | Eliminated FAQ spam (`5 → 5` `?`). **Astra 6.3 Factual Veto + our Per-Edit Scorer caught 2 real quantifier slips** (omitted tag budget `M`; conflated fixed 2-set family with single `J`) & a TikZ divider spacing collision | 0/8 *(Veto worked!)* | 5/8 rev | 7 / 16 *(vetoed!)* | 0 / 8 pairs |
| **Round 3** *(v6.2 final)* | Fixed both quantifiers & TikZ clearance (`Coherence 96/100`, `0` em-dashes, `+3.8%` surgical delta) | **8 / 8 rev (4/4 pairs, 0 flips)** | **8 / 8 rev (4/4 pairs, 0 flips)** | **16 / 16 (100%)** | **8 / 8 pairs (100% Clean Sweep)** |

**Round-3 7-Dimension Mean Score Delta across all 16 independent blind judgments (1–10 scale, `model_simulation` channel):**
- **Formula & Visual / Example Clarity:** `8.08 → 9.21` (**`+1.13`**)
- **Memorability & Lunch-Retell Charm:** `8.53 → 9.17` (**`+0.64`**)
- **Whole-Paper Contextual Coherence:** `8.51 → 9.14` (**`+0.63`**)
- **Curiosity Pull-Through:** `8.52 → 9.05` (**`+0.53`**)
- **Scientific Rigor & Mathematical Fidelity:** `9.32 → 9.54` (**`+0.22`**)
- **Intro Pacing & Structural Focus:** `8.51 → 8.69` (**`+0.18`**)
- **Restrained Author Voice:** `8.94 → 8.69` (`-0.25`, preserved near untouched COLT baseline)

> *Scientific honesty note:* Model blind panels are tagged `model_simulation` and never substituted for real human 48–72h delayed-recall studies (supported separately via `paperstudio blind probe`).

<p align="center">
  <img src="./docs/assets/studio-blind-eval.png" alt="Dual-Model Multi-Role Bidirectional Blind Review Dashboard" width="96%" />
  <br />
  <sub><b>Bidirectional Blind Evaluation Dashboard:</b> position-invariant pairing across 4 reviewer roles and 2 independent model families, factual-veto counter, 7-axis score bars, and transparent flaw disclosure.</sub>
</p>

---

## 30-Second Quickstart

### 1. Install

```bash
git clone https://github.com/xiemonb666/The-Best-Paper.git
cd The-Best-Paper

# Core install (MIT license, includes bundled offline React + KaTeX Studio UI)
pip install -e .

# Optional: enable native PDF rendering & bbox overlays (PyMuPDF, AGPL-3.0)
pip install -e ".[pdf]"

# Verify local environment (Python, Tectonic/LaTeX, Codex CLI, Ollama, 110-paper standard)
paperstudio doctor
```

### 2. Inspect the Pre-Distilled 110-Paper 360° Standard (Offline, O(1))

```bash
# Tracks: overall | theory | architecture | generative | llm | nature_science_ai4s
paperstudio standard --type theory
paperstudio standard --type nature_science_ai4s
```

### 3. Run the Two-Gate Workflow on Your Own Paper

```bash
# Step 1: Import manuscript (lossless SHA-256 snapshot) & verify bibliography online
paperstudio open ./my_paper/main.tex --project ./my_paper.paperproject
paperstudio citations ./my_paper.paperproject --online
paperstudio compile-pdf ./my_paper.paperproject --mode preview

# Step 2 (Gate 1): Diagnose ONLY — list all issues + independent 2-session (or 2-harness) review
# Zero edits applied to your paper until you approve!
paperstudio diagnose ./my_paper.paperproject \
  --provider codex_cli --model gpt-6.3-astra --harnesses 1 --consent

# Step 3 (Gate 2 — after approval): Whole-manuscript coherent optimization + 1:1 bilateral PDF
paperstudio analyze ./my_paper.paperproject \
  --provider codex_cli --model gpt-6.3-astra --depth standard --consent
paperstudio compile-pdf ./my_paper.paperproject --mode preview

# Step 4 (Gate 3): Independent-context per-edit scoring (1 harness by default; 2 if requested)
paperstudio score-edits ./my_paper.paperproject \
  --provider codex_cli --model gpt-6.3-astra --harnesses 1 --consent

# Step 5 (Gate 4): Launch Local Web Studio (inspect PDFs, export ChatGPT/Codex/Gemini review bundles)
paperstudio studio ./my_paper.paperproject
```

**Supported Providers (with explicit data-flow consent):** `offline` (100% local deterministic rules, \$0), `ollama` (local weights), `codex_cli` (reuses local authenticated Codex CLI), `openai_compat` (OpenAI / DeepSeek / OpenRouter / vLLM), `anthropic`, `gemini`.

### 4. Use as an Agent Skill (Antigravity / Codex / Claude Code / Cursor)

Package or load [`skill/paper-studio/SKILL.md`](./skill/paper-studio/SKILL.md) directly into your AI coding agent:

```bash
paperstudio package-skill ./dist/paper-studio-skill.zip
```

---

## Repository Layout

```text
The-Best-Paper/
├── paperstudio/
│   ├── corpus/             # 110-paper 360° empirical snapshot, CRAFT_CODEX_12D & FTS5 exemplar store
│   ├── editorial/          # 6.5-stage pipeline, coherence engine, 360° benchmark audit, diagnostics
│   ├── citation/           # Anti-hallucination CrossRef / OpenAlex / arXiv BibTeX verifier
│   ├── eval/               # Bidirectional blind-review protocol & 11-probe human study kit
│   ├── guard/              # Deterministic Scientific Claim Guard (quantifiers, units, labels, scope)
│   ├── ingest/             # Lossless multi-file LaTeX / Markdown / PDF span AST & PDF bbox locator
│   ├── patch/              # Atomic reversible PatchSet engine & LaTeX compiler integration
│   ├── server/             # FastAPI backend + bundled offline React/KaTeX static build
│   └── cli.py              # Unified Typer CLI (open, diagnose, analyze, score-edits, studio, standard)
├── frontend/               # React + TypeScript + Vite + local KaTeX Studio source
├── skill/paper-studio/     # Drop-in Agent Skill (SKILL.md)
├── scripts/                # Reproducible 110-PDF empirical measurement script
├── tests/                  # 432 automated tests (incl. 161 110-paper benchmark checks)
└── BEST_PAPER_WRITING_STANDARD.zh-CN.md  # Full 110-paper 360° handbook
```

---

## Scientific Honesty & License

- **What this tool guarantees:** Lossless byte-level source preservation, transparent separation of `computed` vs `model_simulation` vs `human` evidence, deterministic claim/citation/coherence checks, and honest flagging (`scientific_gap`) whenever a paper lacks actual proofs or baselines—never hiding weak science behind flashy prose.
- **What it does NOT guarantee:** Writing polish cannot rescue flawed theorems or missing experiments; empirical quartiles across 110 papers are diagnostic reference distributions, never rigid quotas or causal acceptance guarantees.
- **License:** Core project is released under the [**MIT License**](./LICENSE). The optional `[pdf]` extra installs **PyMuPDF (`fitz`)**, which is licensed under **AGPL-3.0**; core CLI, LaTeX/Markdown parsing, deterministic guards, and offline diagnostics work without installing PyMuPDF. Third-party benchmark PDFs are never bundled in this repository—only derived statistics, SHA-256 provenance records, and primary-source links.

---

<div align="center">
<sub>Co-engineered by <b>xiemonb666</b>, <b>Antigravity (Gemini Neon)</b>, and <b>Codex (gpt-6.3-astra)</b> via Counterpoint Pure-MCP.<br/>If this project helps you turn hard-won research into a paper peers remember over lunch, consider giving it a ⭐!</sub>
</div>
