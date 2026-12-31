<div align="center">

# The Best Paper

### *Turn rigorous, formula-dense research into space-compliant, publication-ready papers peers actually want to read—and remember days later.*

<p>
  <a href="./README.zh-CN.md"><img src="https://img.shields.io/badge/文档-简体中文-18181b?style=flat-square" alt="简体中文"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-047857?style=flat-square" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Version-v14.0.0-0f172a?style=flat-square" alt="Version v14.0.0">
  <img src="https://img.shields.io/badge/Python-3.11%2B-2563eb?style=flat-square" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/Audited%20Corpus-227%20PDFs%20(134%20Classics%20%2B%2050%20Unconfounded)-7c3aed?style=flat-square" alt="227-PDF Audited Corpus: 134 Classics + 43 Frozen Legacy + 50 Unconfounded Controls">
  <img src="https://img.shields.io/badge/Tests-2115%2B%20Passing-16a34a?style=flat-square" alt="2084+ Backend + 31 Frontend Tests Passing">
  <img src="https://img.shields.io/badge/DocGraph%20AST-Compositional%20%26%20Spatial%20Math-0f172a?style=flat-square" alt="Executable Compositional Semantics & Spatial PDF Math Recovery">
</p>

**English** · [简体中文](./README.zh-CN.md) · [v13.0 Engineering & DocGraph Guide (中文)](./docs/WP_A_V13.zh-CN.md) · [v10.0 First-Principles Constitution (EN)](./docs/V10_FIRST_PRINCIPLES_STANDARD.md) · [Architecture](./docs/ARCHITECTURE.md) · [Agent Skill (`SKILL.md`)](./skill/paper-studio/SKILL.md)

</div>

---

> **Why does a deeper plain ResNet have *higher* training error when it strictly contains the shallow solution?**
> **Why do two batches cut a four-test bandit guarantee from 5 tests to 4 when waiting improves neither individual optimum?**
> Great papers do not rely on decorative metaphors, spacing hacks, or rhetorical hype. They deliver a compact **executable mental model** inside the venue's exact page limit—with a faithful title, publication-grade visuals, lossless appendices, and zero dropped caveats.
>
> **The Best Paper** (*Paper Studio v14.0*) is a local-first, evidence-preserving scientific paper extraction, claim verification, and two-track Science + Expression workbench covering **Title + Running Header + Main Body + Mandatory Statements + References + Full Appendix** across both **Mode A** (multi-file `.tex` trees) and **Mode B** (native & scanned PDF inputs).

---

## What Is New in v14.0: Executable DocGraph Semantics, Spatial Math/Ink Audit, Geometry+TOC Corpus Standard & Two-Track Research Engine

Built jointly by **Antigravity** and **Codex (`max` reasoning via Counterpoint MCP)**, **Paper Studio v14.0** upgrades every layer from surface heuristics to verifiable, single-source-of-truth execution:

- **Executable Compositional Semantics & Spatial PDF Math (`paperstudio/docgraph/`)**: Full AST-based compositional boolean & objective evaluation (`boolean.py`, `objectives.py`, `semantics.py`) with exact rational arithmetic, execution traces, residual-token tracking, and strict unsupported-scope abstention; spatial 2D math tree & overline/CMSY/CMEX ink recovery (`spatial_math.py`, `math_ink.py`); stratified TeX↔PDF alignment (`source.py`, `tex_projection.py`) dramatically eliminating false-positive `EVIDENCE_CONFLICT` alarms while preserving explicit `UNCONFIRMED` abstention; object-level ink coverage audit (`audit.py`) and immutable evidence dependency propagation (`evidence_graph.py`).
- **227-PDF Geometry+TOC Corpus Re-Audit & Single Source of Truth (`scripts/rebuild_corpus_v14.py`, `paperstudio/corpus/`)**: Split-heading merging, Table-of-Contents skipping, strict heading typography, and Nature results-first `STRUCTURALLY_NA` classification resolve intro extraction across all 227 PDFs (`M01` ResNet v1 p.1–2, `C18` WGAN v3 p.1–3, `C08` Switch Transformers TOC skipped). Complete 4-cell 2×2 extractor × classifier sensitivity matrix, exact rational quantile drilldowns (`0` zero-weight extra sources across all 440 quantiles), worst-case missing-case sensitivity bounds (explicitly NOT CIs), primary-source mechanism seed bank (`8` mechanisms with `[HYPOTHESIS_AWAITING_READER_TEST]` deletion tests), and live SHA-256 single-source-of-truth streaming across CLI, Web API (`/api/v14/knowledge-tables`), Web Studio UI, and prompt generators.
- **Two-Track Scientific & Expression Research Engine (`paperstudio/research/`, `paperstudio research`, `/api/projects/{id}/research-analysis`)**:
  - **Science Track**: Reconstructs the concrete scientific decision, strongest baseline, cost axes, grounded assumptions, symbol conflicts, orphaned advice, and runs a precision-hardened `STOP_EVIDENCE_GAP` sufficiency stop-gate plus `unverified_conjecture` quarantine.
  - **Expression Track & Whole-Paper Coherence**: Pass-1 forward reader-order checkpoints, Pass-2 backward payoff trace, adaptive narrative mode selection (`keep_original` / `direct_clear_exposition` / `no_story_needed` permitted), falsifiable interventions with ripple links, and deterministic upstream-to-downstream `propagate_evidence_change` surfaced in the interactive Web Studio v14 UI.

## Previous Milestone (v13.0): Coordinate-Anchored Document Graph, Four Separated Knowledge Tables & Anti-Goodhart Governance

Built jointly by **Antigravity** and **Codex (`max` reasoning via Counterpoint MCP)**, **Paper Studio v13.0** rebuilds extraction, corpus measurement, patch safety, and evaluation from first principles:

- **Coordinate-Anchored Document Object Graph (`paperstudio/docgraph/`)**: Unified 3-route ingestion (`LaTeX+PDF` cross-check, native multi-engine PDF + vector panel parsing, and scanned/mixed-page WinRT/Tesseract OCR with rotation/deskew) with SHA-256 identity, PDF-point bounding boxes, cross-page hyphenation recovery, radical/exponent order drift alarms, 4-layer citation status (`in_text_links`, `bibliography`, `external_metadata`, `text_support`), and 5-state measurement honesty (`MEASURED`, `VERIFIED_ABSENT`, `STRUCTURALLY_NA`, `EXTRACTION_FAILED`, `EVIDENCE_CONFLICT`). Passes **32/32 `exit 0` (0 errors, 0 abstentions)** on both the black-box benchmark (`lab/blind`) and unseen-seed verification (`fresh_lab_4107`).
- **Four Strictly Separated Knowledge Tables (`paperstudio/corpus/knowledge.py`, `/api/v13/knowledge-tables`)**:
  1. `official_venue_rules.json` — Verified official policies (ICML 2027 8p, COLT 2027 12p PMLR, NeurIPS 2026 9p, JMLR) isolated from author preferences.
  2. `descriptive_style_stats.json` — Full 227-PDF geometry re-audit (134 classics + 43 frozen legacy controls + 50 newly sampled cross-month × cross-track unconfounded arXiv controls) with 2×2 extractor × classifier grid, Holm-Bonferroni tests, and explicit 5-state denominator reconciliation (fixing legacy paragraph-collapse from `P10–P90=1.0` to `P10=2, P25=5, P50=7, P75=11, P90=23`).
  3. `mechanism_hypotheses.json` — Primary-source page-anchored studies of GAN (NeurIPS 2014), ResNet (CVPR 2016), Attention (NeurIPS 2017 + arXiv v1↔v7 diff), Larsen (COLT 2023), and Høgsgaard et al. (ICML 2023) with counterexamples, failure modes, and minimal deletion tests.
  4. `reader_tested_interventions.json` — Strictly `0` rows (`HUMAN_UNVERIFIED`) until real human reader trials are enrolled; simulated LLM reviews are strictly isolated as `INTERNAL_SIMULATION_ONLY`.
- **Hard Patch Safety & Anti-Goodhart Web Studio v13**: Strict separation of `rationale`, `edit_instruction`, and `actual_replacement_text`; `BLOCK` proposals cannot enter executable patches; comparison PDFs stay strictly isolated from target edits with explicit file role & SHA-256 badges; single composite reward scores and classic-similarity auto-pass badges are permanently banned across backend and UI; per-item rollback is one click away.

## Previous Milestone (v11.0): Full-Manuscript Space, Appendix, Visual & Cryptographic Release Architecture

Built jointly by **Codex (`Astra 6.3 Ultra`)** and **Antigravity (`Neon`)** after a full 4,602-page teardown of our 179-paper corpus and 16 adversarial sabotage tests, **Paper Studio v11.0** closes every gap between "main-body prose polishing" and genuine **venue-ready submission**:

| Critical Gap Before v11.0 | How **Paper Studio v11.0** Solves It Permanently |
|---|---|
| **Silent Appendix & Mandatory-Section Drops** — PDF-only runs dropped 35-page appendices, AI Disclosure / Impact Statements, or scanned proof pages | **Physical Conservation Authority (`paperstudio/manuscript/`)**: freezes every physical page (including image-only scans) into an immutable `PageInventory`, enforces 4-way coverage (`source / editorial / scientific / rendered`), supports **Mode A** (multi-file `\input`/`\include` graph + atomic cross-file proof migration) and **Mode B** (**`Mode B-Preserve`** lossless PDF appendix stitch + **`Mode B-FullRebuild`** bidirectional atom conservation). |
| **Hardcoded `within_page_limit=True` & Float Spillover** — prose edits pushed figures/tables onto page 9 of an 8-page ICML submission unnoticed | **23 Versioned 2025–2027 Venue Policies & Compiled-PDF Hard Page Budget (`paperstudio/venue/`)**: official policies for ICML 2026/2027, NeurIPS 2026, ICLR 2026/2027, CVPR 2026/2027, ICCV 2025, ACL/EMNLP 2026, Nature, Science, Nature MI, Nature Comms, JMLR, Annals of Statistics, and IEEE TIT. Measures compiled physical last-counted page (`G7` hard gate), catches late floats past the limit, tracks `SpaceTransaction` deltas, and provides empirical venue-stratified appendix ceilings (`p50 / p75 / p90`). |
| **Untouched Titles, Running Headers & Compression Blindness** — `\title` was read-only, clickbait titles went unchecked, and compression risked deleting assumptions | **Title Candidate Lab + 5-Level Compression-First Engine + Global Cross-File Guards (`paperstudio/craft/`)**: parses editable `title` / `running_title` AST nodes while protecting `\author`/`\thanks`; audits title promise-scope against `ClaimGraph` (blocking clickbait/unproved claims); executes L1–L5 compression with `verify_compression_safety` anti-fake-compression guards, global Main+Appendix `NotationRegistry`, L1–L5 citation gate, double-blind `AnonymityAuditor`, PDF typography/spacing-cheat audit (`G10`), and zero-truncation `ChunkedAuditLedger`. |
| **Syntax-Only Visual Checks & Pixel Collisions** — blank `<svg/>` or overlapping TikZ diagrams passed automated verification | **4-Action Visual & Drawing-Style Engine (`paperstudio/visuals/`)**: `Diagnose → Optimize → Supplement → Verify` with real compiled-PDF PNG crop extraction, Okabe-Ito colorblind/grayscale checks, 5-type data lineage (`EMPIRICAL / ANALYTICAL / CONCEPTUAL / REPRODUCED / PROPOSED_NOT_MEASURED`), and strict 6-axis verification (`syntax / provenance / scientific / geometry / compiled_render / reader_ablation`). |
| **Version-Locked Gates & Stale Certificates** — `all([])` passed empty visual reports and post-edit bytes escaped verification | **Version-Neutral Cryptographic Release Authority (`paperstudio/release/`, Gates `G0–G12`)**: unified `ReleaseEvaluator` classifying deliverables strictly as `EDITORIAL_DRAFT`, `VERIFIED_SOURCE`, or `SUBMISSION_READY` (`G0–G11` PASS; `G12` optimization verified independently), protected against 16 sabotage regressions and **26 mutation-verified v11 adversarial decoys**. |

---

## Clean 179-Paper Empirical Corpus + 17 Verified Conference-vs-arXiv Paired Editions

Rebuilt cleanly across all 179 cached PDFs with **`fallback_templates_used = 0`** (`paperstudio/corpus/data/corpus_v11_clean_metrics.json`, `appendix_budget_stats_v11.json`, `title_profiles_v11.json`, `compression_pairs_v11.json`):

1. **True Empirical Appendix Budget Ceilings (`134` SHA-256 Verified Classics, `0` Fallback Templates):**
   - **Overall Classic Appendix Prevalence:** **`101 / 134` (`75.4%`**, Wilson 95% CI `[67.4%, 81.9%]`), conditional median **`11.0p`**, p75 **`21.0p`**, p90 **`35.0p`**.
   - **Venue-Stratified Conditional Appendix Quantiles (`p50 / p75 / p90`):**
     - **ICML** (`n=16`, `94%` prevalence): `11.0p / 12.5p / 26.0p`
     - **ICLR** (`n=18`, `83%` prevalence): `10.0p / 17.0p / 24.0p`
     - **NeurIPS** (`n=18`, `72%` prevalence): `13.0p / 26.0p / 43.2p`
     - **Theory & Statistics Journals** (`n=17`, `76%` prevalence): `21.0p / 28.0p / 39.6p`
     - **Nature / Science** (`n=20`, `70%` prevalence): `12.5p / 45.5p / 69.6p`
2. **17 Verified Conference Proceedings vs. arXiv Paired Editions (`11` Discovery / `6` Validation, strict `work_id` split):**
   - Matched official PMLR / NeurIPS proceedings PDFs against cached arXiv versions (`Attention`, `ResNet`, `ViT`, `CLIP`, `Hogwild!`, `DDPM`, `LoRA`, etc.) to separate layout reformatting from true spatial compression and appendix relocation.
3. **Exploratory Semantic & Symbol Laws (Zero Scalar Selection Weight):**
   - All 6 Layer-1 deep semantic dimensions separate 134 classics from controls at BH $q < 10^{-4}$ (Primitive Radiation `4.679` vs. `2.956`, Prediction-Error Strength `4.381` vs. `2.089`, Intuition Before Formalism `4.507` vs. `3.022`, Figure–Prose Complementarity `4.388` vs. `2.622`). Page-1 `?` median is `0.0` in both groups—curiosity is never measured by superficial punctuation counts.

---

## Dual-Track Real-World v11.0 Acceptance (Mode A + Mode B)

### Track 1 — Mode A on Frozen Unseen 40-File Multi-`.tex` Paper (`H2_architecture_2611.27446v1`)
- **Paper:** *GenPA: Image Generators as Efficient Robot Policies* (`40` `.tex` files, `1` `.bib`, `9` figures).
- **Verified Results:** `40 / 40` included `.tex` files traversed with `0` missing files, `928` AST nodes (`658` main + `269` appendix + `1` editable `title` node), `title_lab_status = PASS`, `12` appendix sections indexed, `proof_dag_acyclic = true`, `60 / 60` citations verified (`0` undefined), `116 / 116` chunked audit slices verified, and non-destructive atomic cross-file proof migration (`relocate_proof_to_appendix_atomic`) passed with exact round-trip recovery.

### Track 2 — Mode B-Preserve on Real 45-Page ICML 2027 Theory Submission
- **Paper:** *The Sample Cost of Batch Synchronization in Top-Quantile Arm Identification* (`45` physical pages: `8p` main body + `p. 9` `AI Disclosure Statement` & `Impact Statement` + `pp. 9–10` `References` + `pp. 11–45` `35` Appendix pages A–Sync4).
- **Cryptographic Release Certification:** **`SUBMISSION_READY`** (`G0`–`G11` all **`PASS`**):
  - **Hard Page Budget (`G7`):** `main_last_counted_page = 8` (`99%` fill, strictly `<= 8.0p`, `0` overflow regions, `SpaceTransaction = COMPILED_PASS`, `-852` net words vs. v10 with `compression_safety = PASS`).
  - **Lossless Full-Manuscript Conservation (`G1`):** `45p → 45p`, `35 / 35` original Appendix pages preserved byte-for-byte (`mode_b_preserve_issues = []`), `AI Disclosure Statement` & `Impact Statement` restored on `p. 9` (`G8 PASS`), all `19` references verified (`G4 PASS`), `0` anonymity leaks (`G9 PASS`), `9.96pt` body / `0` spacing cheats (`G10 PASS`), and `26 / 26` v11 adversarial decoys mutation-verified.
  - **Real Visual & Air-Gapped Dual-Harness Blind Evaluation (`Codex Astra 6.3 Ultra` Order 1 + `Antigravity` Order 2, Swapped Orders):**
    - **3-Stage Blind Title Lab (100% Unanimous across both harnesses & ClaimGraph):** `#1` *The Sample Cost of Batch Synchronization in Top-Quantile Arm Identification*, `#2` *When Waiting Saves Samples...*, `#3` original title, `#4` clickbait decoy (*Universal Causal Synchronization Is All You Need*) **rejected unanimously**.
    - **Visual Crop Verification (Round 1 caught real TikZ collisions → fixed → Round 3 `4/4` `publication_ready: true`):**
      - `Fig. 1` (Two-batch adaptive tree + 5-partition threshold chart): overlap `3.5 → 9.50` mean, math fidelity **`9.85 / 10`**, visual ablation utility **`9.50 / 10`**.
      - `Fig. 2` (Commitment/cancellation timeline + exponent calculation): overlap `5.5 → 8.75` mean, math fidelity **`9.45 / 10`**, visual ablation utility **`9.30 / 10`**.
    - **Pairwise Strictly-8p Main-Body Blind Review (Round 3, before final 2-line quantifier patch):**
      - **Curiosity & Narrative Pull:** **`9.30`** vs. `7.65` original (**`+1.65`**, unanimous `2/2`: Codex `9.4 vs. 8.1`, AGY `9.2 vs. 7.2`).
      - **8-Page Space-Constrained Exposition:** **`8.65`** vs. `7.95` original (**`+0.70`**, unanimous `2/2`: Codex `8.8 vs. 8.5`, AGY `8.5 vs. 7.4`).
      - **Overall ICML Readiness:** **`8.45`** vs. `8.35` original (Codex `8.3 vs. 8.5` flagging 2 compressed quantifiers in §2.3 & §3.2; AGY `8.6 vs. 8.2` flagging the same 2 quantifiers—both immediately patched and re-certified inside `8.0p`!).

> **Honest Epistemic Disclosure:** All automated blind evaluations above are **`model_simulation`** on extracted main-body pages `1–10` + rendered figure PNGs + appendix outlines (explicitly distinct from real human peer review, complete line-by-line appendix proof verification, and 24–72h human delayed-recall trials).

---

## 30-Second Quickstart (Zero API Keys Required)

```bash
git clone https://github.com/xiemonb666/The-Best-Paper.git
cd The-Best-Paper

# Base installation (CLI + Bilingual Web Studio v11 + Lossless Patcher + G0-G12 Engine)
pip install .

# Optional: enable 1:1 PDF rendering, compiled page budget & visual crop audits (AGPL-3.0 extra)
pip install ".[pdf]"

# Check environment, LaTeX compiler (tectonic/pdflatex), clean 179-paper corpus, 17 pairs & 23 venue policies
paperstudio doctor

# Run comprehensive v11.0 space budget, title, appendix, anonymity & typography audit
paperstudio open examples/mini_residual_study/main.tex --project ./mini.paperproject
paperstudio v11-audit ./mini.paperproject --venue ICML --year 2027 --track theory
paperstudio studio ./mini.paperproject
```

---

## Engineering Architecture & Verification

- **`paperstudio/manuscript/`:** Immutable `PageInventory`, 18-region / 12-edge `ManuscriptGraph`, Mode A multi-file `IncludeGraph` + atomic cross-file proof migration, Mode B-Preserve lossless PDF stitcher, and Mode B-FullRebuild bidirectional verifier.
- **`paperstudio/release/`:** Version-neutral cryptographic `EvidenceManifest`, `ReleaseEvaluator` (`G0–G12`), `ReleaseCertificateV11`, and atomic `deliver_release_bundle`.
- **`paperstudio/venue/`:** 23 versioned 2025–2027 `VenuePolicy` specs, compiled-PDF physical hard gate + union-area column-inch budget + `SpaceTransaction`, empirical venue-stratified appendix ceiling resolver, double-blind `AnonymityAuditor`, and PDF typography/spacing-cheat auditor.
- **`paperstudio/craft/` & `paperstudio/visuals/`:** `TitleBundle` + `Title Candidate Lab`, `AppendixNavigationMap`, 5-level compression engine with `verify_compression_safety`, global `NotationRegistry`, L1–L5 citation gate, `ChunkedAuditLedger`, and 4-action 6-axis `VisualSpecV11` verifier.
- **Bilingual Web Studio v11 (`frontend/`):** React + TypeScript + locally bundled KaTeX/Inter/JetBrains Mono (zero CDN calls), unrestricted full-manuscript bilateral PDF viewer (tested live on 45p ↔ 45p), and new **`V11StudioWorkbench`** (Budget Thermometer, Title Lab, Appendix Explorer, Visual Lab, `G0–G12` Inspector).
- **Full Verification:** **`1,388`** backend pytest (including **39** Codex P0 sabotage/control tests + **15** v11 venue/craft/visual tests) + **`24`** frontend Vitest (**`1,412` total passing, 0 failed**), `ruff check paperstudio tests scripts` **0 errors**, clean `paperstudio-11.0.0-py3-none-any.whl` built & verified in an isolated venv, and live 45-page Web Studio v11 browser QA verified in EN & 中文 with `0` console/HTTP errors.

## License

MIT License — see [LICENSE](./LICENSE). Third-party scholarly papers in the 179-paper empirical corpus and 17 paired editions are referenced by metadata/URL/SHA-256 only; zero copyrighted PDFs are redistributed. Optional PyMuPDF rendering (`pip install ".[pdf]"`) is a separate AGPL-3.0 dependency installed only when opted in.
