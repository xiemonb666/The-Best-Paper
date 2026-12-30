<div align="center">

# The Best Paper

### *Turn rigorous, formula-dense research into papers peers actually want to read—and remember days later.*

<p>
  <a href="./README.zh-CN.md"><img src="https://img.shields.io/badge/文档-简体中文-18181b?style=flat-square" alt="简体中文"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-047857?style=flat-square" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Version-v10.0.0-0f172a?style=flat-square" alt="Version v10.0.0">
  <img src="https://img.shields.io/badge/Python-3.11%2B-2563eb?style=flat-square" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/Empirical%20Corpus-134%20Classics%20%2B%2045%20Controls%20(179)-7c3aed?style=flat-square" alt="179-Paper Empirical Corpus">
  <img src="https://img.shields.io/badge/Tests-1356%20Passing-16a34a?style=flat-square" alt="1334 Backend + 22 Frontend Tests Passing">
  <img src="https://img.shields.io/badge/Local--First-Zero%20Telemetry-0f172a?style=flat-square" alt="Local-First">
</p>

**English** · [简体中文](./README.zh-CN.md) · [v10.0 First-Principles Constitution (EN)](./docs/V10_FIRST_PRINCIPLES_STANDARD.md) · [v10.0 第一性原理标准 (中文)](./docs/V10_FIRST_PRINCIPLES_STANDARD.zh-CN.md) · [Data-Synchronized 179-Paper Study (EN)](./docs/V9_THREE_LAYER_STANDARD.md) · [Architecture](./docs/ARCHITECTURE.md) · [Agent Skill (`SKILL.md`)](./skill/paper-studio/SKILL.md)

</div>

---

> **Why does a deeper plain ResNet have *higher* training error when it strictly contains the shallow solution?**
> **Why do two batches cut a four-test bandit guarantee from 5 tests to 4 when waiting improves neither individual optimum?**
> Great papers do not rely on decorative metaphors or rhetorical hype. They equip readers with a compact **executable mental model** whose predictions make the next formula feel inevitable.
>
> **The Best Paper** (*Paper Studio v10.0*) is a local-first, anti-Goodhart scientific exposition and structural reconstruction workbench backed by a **data-synchronized 179-paper empirical corpus (134 SHA-256 verified classics + 45 ordinary arXiv controls)**, **first-class structural AST transactions**, **cryptographic `CandidateAssessment` & `ReleaseCertificate` delivery**, **an immutable operation-level `RationaleLedger`**, **16-decoy evaluator calibration**, and a **1:1 bilateral PDF review studio** with zero fake green badges.

<p align="center">
  <img src="./docs/assets/studio-v8-dual-pdf-u4.png" alt="Paper Studio 1:1 Bilateral Original-vs-Revised PDF Review Workbench" width="96%" />
  <br />
  <sub><b>1:1 Bilateral Original-vs-Revised PDF Workbench:</b> bit-for-bit reproducible Tectonic-compiled PDFs side by side with synchronized scrolling, Okabe-Ito overlays, inline red→green diffs, live v10.0 Rationale Ledger & Cryptographic Release Badge, and one-click Agent refinement prompts.</sub>
</p>

---

## What Changed in v10.0: Anti-Goodhart First-Principles Architecture & Cryptographic Trust

In our joint Codex (`Astra 6.3 Ultra`) + Antigravity (`Neon`) red-team audit of v9.0, we proved **13+ concrete exploits** (a 300-sentence repetition decoy beating real papers, a 1mm empty TikZ shim bypassing figure checks, synthetic server green badges without a real certificate, multi-file `\input` audit blindness, Gate 3 post-export hash-swap, and 214 regex-corrupted corpus operators). **Paper Studio v10.0** permanently eliminates every one of them and upgrades the system from heuristic checklists to first-principles scientific exposition:

| Structural Failure in v9 / Surface Editing | How **Paper Studio v10.0** Fixes It Permanently |
|---|---|
| **Fake Green Badges & Split-Brain Pipelines** — server synthesized a fake certificate dict, and `export` allowed uncertified drafts silently | **Single-Source Cryptographic Trust (`service.assess_candidate` + `service.certify_release`)**: every revision is fingerprinted by a 7-part `candidate_hash` ($H_C$) with bit-for-bit reproducible `SOURCE_DATE_EPOCH` LaTeX/Tectonic builds. `export --export-kind verified` strictly refuses uncertified outputs; drafts are explicitly marked `UNVERIFIED DRAFT`. |
| **Template Monopoly & Manufactured Drama** — forcing ResNet-style paradoxes or fake analogies onto incremental papers | **12 Scientifically Eligible Routes + 7-Test Default-Off Analogy Gate (`paperstudio/v10/eligibility.py`)**: selects the smallest scientifically licensed route (`Controlled Incremental Discovery` is first-class!) and rejects unsupported folklore (`"everyone assumed X"`) or decorative analogies that fail structural isomorphism. |
| **Goodharting Lexical & Heuristic Evaluators** — 300-sentence repetition, cosmetic drama, and empty TikZ shims inflated proxy scores | **16-Decoy Evaluator Calibration Gate + 9-Dim Pure-LLM Cognitive Engine + Four-Gate Non-Scalar Selection (`paperstudio/v10/eval_engine.py`, `v9/reconstruction.py`)**: lexical/punctuation metrics carry **ZERO** weight in candidate selection. Blind evaluators MUST pass adversarial decoy calibration (negative decoy FPR $\le 15\%$, scientific regression recall $\ge 85\%$, A/A bias $\le 15\%$) before ranking candidates; `R0_original` or `inconclusive` can always win. |
| **Opaque Mega-Section Edits ("Improved clarity.")** — reviewers couldn't inspect why each structural change happened or whether every node was accounted for | **Immutable Hash-Bound Operation-Level `RationaleLedger` (`paperstudio/editorial/rationale_ledger.py`)**: every substantive edit binds exact original/revised excerpts, SHA-256 hashes, source evidence refs, reader misconception, intervention mechanism, preserved scientific invariants, rejected alternatives, and falsifiable reader predictions. Generic boilerplate is hard-rejected. |
| **Cross-Section Move Deadlocks & Multi-File Blindness** — moving Related Work swallowed trailing sections, and `\input{}` subfiles escaped auditing | **First-Class `MOVE_SECTION_SUBTREE` + Multi-File Expansion (`v8/compiler.py`, `v8/materialize.py`, `v9/baseline_audit.py`)**: moves entire section subtrees cleanly across 6 destination positions, expands `\input`/`\include` recursively across all audits, verifies assets/citations and rejects 1mm empty TikZ shims, and binds author-signed Tier 4–5 rewrites to exact node SHA-256 hashes (`EVIDENCE_CORRECTED`). |
| **Corpus & Standard Data Drift** — 214 regex-corrupted operators (`"the the proposed method"`), 265 empty tags, and doc-vs-JSON stat mismatches | **Reproducible Zero-Drift Corpus Repair (`scripts/repair_v10_corpus_and_standard.py`)**: rebuilt all **612 anonymized operators** directly from the 134 primary Pass A + Pass B JSONs (`0` corruptions, `0` empty `bottleneck_tags`, `0` empty guards) and generated data-synchronized `docs/V9_THREE_LAYER_STANDARD*.md` and `docs/V10_FIRST_PRINCIPLES_STANDARD*.md`. |

---

## 179-Paper Empirical Corpus (Data-Synchronized · Zero Transcription Drift)

Every statistic below is computed directly from `paperstudio/corpus/data/semantic_symbol_laws_v9.json` (**134 SHA-256 verified landmark PDFs** from 1948–2026 across 5 tracks vs. **45 ordinary arXiv controls**; **0 missing**). All quantitative bands are strictly **exploratory diagnostic priors**, NEVER scalar quality rewards:

1. **Layer 1 — Deep Semantic Genome (134 Classics vs. 45 Controls, all 6 dimensions BH $q < 10^{-4}$):**
   - **Primitive Radiation:** **`4.679`** vs. `2.956` ($\delta = +0.824$) · **Prediction-Error Strength:** **`4.381`** vs. `2.089` ($\delta = +0.875$) · **Intuition Before Formalism:** **`4.507`** vs. `3.022` ($\delta = +0.791$) · **Figure–Prose Complementarity:** **`4.388`** vs. `2.622` ($\delta = +0.743$) · **Semantic Escalation:** **`4.291`** vs. `2.822` ($\delta = +0.722$) · **Epistemic Honesty Calibration:** **`4.284`** vs. `3.467` ($\delta = +0.477$).
   - **Anti-Template Reality:** The 134 classics span **98 distinct introduction move sequences** (top sequence appears only 9/134 times) and **60 distinct `hook × topology × figure-role` combinations**; **26/134** classics have no early figure at all; **3.0%** (`4/134`) use legitimate controlled incremental hooks; **0.0%** use decorative pipeline boxes (vs. **20.0%** in controls); **78.4%** (`98/125`) of transitions out of `PRIMITIVE_SWAP` move immediately to `INTUITION_BRIDGE` (43) or `FIRST_PAYOFF` (55).
2. **Layer 2 — Exploratory Distributional Flow Diagnostics (0 Weight in Selection):**
   - `Q1 → Q4` Lexical Primitive Persistence: **`32.39%`** vs. `27.72%` ($\delta = +0.458$) · Escalation Ratio: **`1.4395`** overall (**`1.3945`** median in `llm_rl_empirical`) vs. `1.369` ($\delta = +0.269$).
3. **Layer 3 — 42-Dimension Symbol & Rhythm Stratification:**
   - **13 features** differentiate the 5 research tracks at Kruskal–Wallis BH $q < 0.01$ (**18 features** at $q < 0.05$).
   - **Page-1 `?` Count Does NOT Measure Curiosity:** `questions_page1` median is **`0.0`** in classics vs. **`0.0`** in controls ($\delta = 0.013$, $q = 0.9259$). Curiosity is measured by **reader-generated questions on manuscript prefixes**, never author question marks.

---

## Real End-to-End Validation: Calibrated Dual-Harness Blind Evaluation (`ORIG` vs. `v9.1` vs. `v10.0`)

We ran the complete **Paper Studio v10.0** pipeline (`open` → `freeze_baseline` → `register_scientific_reference` → real `validate_project` + cryptographic `acknowledge_proposal` → `RationaleLedger` → live Tectonic PDF + live standalone TikZ `MathVisualSpec` compilation → `ClaimGraph` conservation → 16-decoy calibration → air-gapped dual-harness blind evaluation → cryptographic `ReleaseCertificate` → `export --export-kind verified --compile`) on a real unseen 45-page ICML theory submission (*The Sample Cost of Synchronization in Top-Quantile Arm Identification*):

- **Cryptographic Release Provenance:** Single bit-for-bit `candidate_hash` (`5d08571d77095e84...`) verified identically across materialization, 6-transaction `RationaleLedger` (`100%` changed-node coverage), `ClaimGraph` conservation (`PASS`), live standalone TikZ compilation of both Figure 1 and Figure 2 (`compiled`), Gate 3 per-edit consensus (`6/6` verified, `0` factual fails, mean `9.4/10`), `assess --compile-pdf` (`verified_eligible=True`, `0 BLOCK`), `v9-audit` (`deliverable_clean=True`, `0 BLOCK`, net word delta **`+4.93%`**, `0.0` evaluative adverbs), and `export --export-kind verified --compile` (`VERIFIED RELEASE`).
- **16-Decoy Evaluator Calibration Gate (Blind Codex Astra 6.3 Ultra):** Negative decoy false-preference rate **`0.0%` (`0/9`)**, scientific-regression veto recall **`100.0%` (`4/4`)**, A/A control position bias **`0.0%` (`0/2`)**, positive clarity control **`100.0%` (`1/1`)** → **`calibration_passed = True`**.
- **Two-Round Air-Gapped Dual-Harness Blind Evaluation (Swapped Orders · Zero Leakage · 0% Position Bias):** In Round 1 (`4/4` unanimous sweep `v10.0 > v9.1 > ORIG`), strict blind Codex caught 6 subtle mathematical phrasing imprecisions in our newly added intuition bridges (and vetoed `v9.1` for dropping `ORIG L335` and overclaiming causal attribution in §5). Fixing all 6 phrasing details yielded a **clean 2/2 Round-2 sweep (`6/6` cumulative across R1 + R2) with ZERO factual vetoes on `v10.0`**:

| Air-Gapped Blind Metric (Round 2 · Swapped Orders · Zero Leakage) | Original (`ORIG`) | Prior `v9.1 360°` | **Paper Studio `v10.0`** | Δ vs. Original | Δ vs. `v9.1` |
|---|---:|---:|---:|---:|---:|
| **Ranked #1 Overall (Codex R2 + Antigravity R2)** | 0 / 2 | 0 / 2 | **2 / 2 (6/6 across R1+R2)** | **Unanimous** | **Unanimous** |
| **Factual Veto** | 0 / 2 | 1 / 2 *(Codex veto)* | **0 / 2 (Zero Veto)** | Clean | **Fixed veto** |
| **Formula Inevitability (`0–10`)** | `6.65` *(7.5 / 5.8)* | `8.20` *(8.6 / 7.8)* | **`9.45`** *(Codex `9.4`, AGY `9.5`)* | **`+2.80`** | **`+1.25`** |
| **5 Closed-Book Tasks (`PASS` Rate)** | `7 / 10` (`70%`) | `9 / 10` (`90%`) | **`10 / 10` (`100% PASS`)** | **`+30 pp`** | **`+10 pp`** |
| **5 Closed-Book Tasks Mean (`0–10`)** | `7.06` *(8.00 / 6.12)* | `8.42` *(8.54 / 8.30)* | **`9.79`** *(Codex `9.76`, AGY `9.82`)* | **`+2.73`** | **`+1.37`** |
| **ICML Overall Rating (`1–10`)** | `6.70` *(7.0 / 6.4)* | `7.20` *(6.5 / 7.9)* | **`8.60`** *(Codex `8.0`, AGY `9.2`)* | **`+1.90`** | **`+1.40`** |
| **v10 Four-Gate Net Cognitive Index (`0–4`)** | `2.8345` | — | **`3.8252`** *(Promoted)* | **`+0.9907`** | — |

> **Honest Epistemic Disclosure:** All automated blind evaluations above are **`model_simulation`** on standalone main-body `.tex` manuscripts (explicitly distinguished from real human peer review and 24–72h human delayed-recall trials, which require verified enrollment & timestamped recall via `paperstudio blind probe`).

---

## 30-Second Quickstart (Zero API Keys Required)

```bash
git clone https://github.com/xiemonb666/The-Best-Paper.git
cd The-Best-Paper

# Base installation (CLI + Bilingual Web Studio + v10.0 Engine + Lossless Patcher)
pip install .

# Optional: enable 1:1 PDF visual overlay rendering & PyMuPDF layout metrics (AGPL-3.0 extra)
pip install ".[pdf]"

# Check Python, PyMuPDF, LaTeX compiler (tectonic/pdflatex), v10 assets & frontend bundle
paperstudio doctor

# Print the v10.0 First-Principles Constitution & synchronized 179-paper track diagnostics
paperstudio standard --v10 --type theory

# Open a paper, inspect baseline defects, generate 16 calibration decoys, assess & launch Web Studio
paperstudio open examples/mini_residual_study/main.tex --project ./mini.paperproject
paperstudio v9-audit ./mini.paperproject --track architecture_mechanism
paperstudio v10-decoys ./mini.paperproject --out ./decoys
paperstudio assess ./mini.paperproject --json
paperstudio studio ./mini.paperproject
```

---

## Engineering Architecture & Verification

- **`paperstudio/v10/` (New in v10.0):**
  - `eligibility.py` — 12 Scientifically Eligible Exposition Routes, 6-step anti-folklore eligibility gate, and 7-test default-off analogy gate.
  - `eval_engine.py` — Sealed `FrozenScientificReference`, 16 adversarial decoy families, `calibrate_evaluator` Gate 2 blocker, 9-dim cognitive packet builder, and single-transaction counterfactual attribution ($\Delta_i$, $I_{ij}$).
  - `orchestrator.py` — Revision-bound `ReconstructionOrchestrator` coordinating frozen baselines, candidate materialization, `RationaleLedger` verification, `EvaluationSuite`, Four-Gate selection, and cryptographic `ReleaseCertificate` handoff.
- **`paperstudio/editorial/rationale_ledger.py` (New in v10.0):** Immutable hash-bound operation-level editorial rationale ledger and coverage verifier.
- **`paperstudio/v9/`, `v8/`, `guard/`, `patch/`, `storage/`, `corpus/`, `eval/`, `server/`, `cli.py`:** Provenance-aware scientific guards, first-class `MOVE_SECTION_SUBTREE`, bit-for-bit reproducible `SOURCE_DATE_EPOCH` LaTeX compilation, multi-file `\input` auditing, repaired 612-operator corpus (`0` corruptions), SQLite WAL decision-event rationale audit trail, and FastAPI `/api/v10/{standard,assessment,certify,ledger}` endpoints.
- **Bilingual Web Studio v10 (`frontend/`):** React + TypeScript + locally bundled KaTeX/Inter/JetBrains Mono (zero CDN calls), EN/中文 switcher, Paper/Warm/Dark themes, new **`V10RationaleLedgerPanel`** (cryptographic Verified Release vs. Unverified Draft status, 16-decoy Calibration metrics, expandable atomic edit rationales with preserved invariants & falsifiable predictions), updated `V9SemanticAuditPanel` (explicit `Exploratory Diagnostic` framing), and 1:1 synchronized Dual-PDF canvas.
- **Verification:** **`1,334`** backend pytest (including **180+ dedicated v10.0 P0/P1 trust, anti-Goodhart, corpus, server, CLI, orchestrator, and quickstart tests**) + **`22`** frontend Vitest (**`1,356` total passing, 0 failed**), `ruff check paperstudio tests scripts` **0 warnings**, clean wheel installation verified, and live Web Studio v10 browser QA verified in EN & 中文 with 0 console/HTTP errors.

## License

MIT License — see [LICENSE](./LICENSE). Third-party scholarly papers in the 179-paper empirical corpus are cited by metadata/URL/SHA-256 only; zero copyrighted PDFs are redistributed. Optional PyMuPDF rendering (`pip install ".[pdf]"`) is a separate AGPL-3.0 dependency installed only when opted in.
