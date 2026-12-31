---
name: paper-studio
description: >-
  Evidence-preserving scientific paper analysis, stratified TeX/PDF forensics,
  5-pass whole-paper reconstruction, Figure-as-Argument code-rendered visual
  verification, 3-arm A/B/C per-dimension blind evaluation, and anonymous-safe
  release workbench (Paper Studio v15.0).
---

# The Best Paper (`Paper Studio` v15.0) — Decision-Changing Scientific Exposition & Verification Workbench

> **Core Mission**: When a reader closes the paper, what **concrete scientific or engineering judgment** can they now make that they could not make before? Every title, hook, equation, figure, table, proof, and caption must serve that verified judgment without sacrificing mathematical truth, distorting scope, or gaming internal metrics.

---

## 1. Non-Negotiable v15.0 Architecture & Epistemic Laws

1. **Single-Source Version-Bound Measurement (`paperstudio.manuscript.binding`, `paperstudio.ingest.tex_metrics`, `paperstudio.corpus.benchmarks`)**:
   - NEVER aggregate `main_body`, `references`, and `appendix` into one opaque count. Always report stratified regional counts (`display_environments`, `equation_lines`, `numbered_equations`, `inline_math`, `prose_words`, `sections`) with clickable source/page drilldown (`GET /api/projects/{id}/metrics?mode=preview|accepted`).
   - Every analysis artifact, audit, export, and report MUST carry `analysis_binding` (`manuscript_sha256`, `corpus_version`, `denominator_definition`, `template_version`, `algorithm_version`). CLI, Web API, handbooks, and wheel share one live source of truth (`descriptive_style_stats.json`).
   - Unresolved macros, missing `\input` targets, or PDF-only sources MUST flag `REVIEW_REQUIRED` / `UNCONFIRMED` rather than silently reporting `0` or fabricating precision.
2. **Primary-Source 4-Test Classic Deep Reading (`paperstudio.corpus.primary_deep_reads`)**:
   - Distinguish `PRIMARY_PAGE_VERIFIED_4TESTS` (verified on rendered `page_image` + `page_text` across Test A Page Accuracy, Test B Reconstructed Mechanism, Test C Stress-Test Deformations, Test D Transfer & Counterexamples) from `COLLECTED_STATS_ONLY` or `SHA_IDENTITY_ONLY`.
   - Descriptive corpus quantiles are sanity priors, NEVER acceptance quotas or causal writing laws.
3. **5-Pass Whole-Paper Reconstruction (`paperstudio.research.five_pass`, `paperstudio.research.science_track`, `paperstudio.research.expression_track`)**:
   - **Pass 1 (Science-Only)**: Reconstruct falsifiable claims (object, visible information, action, comparator, cost, quantifier, evidence, exceptions). Find the strongest alternative explanation and test counterexamples. Genuine scientific gaps trigger `STOP_EVIDENCE_GAP` and move into a separate derivation/experiment branch—never patched over with rhetoric.
   - **Pass 2 (Multi-Route Competition)**: Compete **>=3 genuinely distinct routes** on identical shared facts, always including a restrained-edit baseline and allowing `keep_original` (`ORIGINAL_WINS`) whenever the original is clearer. Never splice flashy lines from different routes into one incoherent hybrid.
   - **Pass 3 (Strongest Objection Drives Next Paragraph)**: Let an independent reader stop at each page and state what they next need to know; answer the strongest objection (e.g., strongest single-batch baseline) directly before introducing machinery.
   - **Pass 4 (End-to-End Payoff & Keep-Original Discipline)**: Verify every promise in title/abstract pays off in main text; preserve strong original sentences verbatim; check upstream motivation, downstream consequences, symbol consistency, and caption parity after every edit.
   - **Pass 5 (Final Compiled Artifact Read)**: Render every page under the venue's official style package and verify column width, line numbers, page limits, float placement, math breaks, and mandatory statements. Never cheat margins, font sizes, or spacing.
4. **Figure-as-Argument Verification (`paperstudio.visuals.engine`)**:
   - Every candidate figure requires a `FigureArgumentContract` stating what the reader believed before viewing, what new decision the figure enables, and why a short table or sentence cannot beat it.
   - **Strictly code-rendered PDF / SVG only.** Diffusion models and AI image-generation tools are **hard-blocked** for scientific figures (`ai_generated_media=True` fails closed).
   - Verify data provenance, 3-type CVD (deuteranopia, protanopia, tritanopia) + grayscale legibility, and geometry (`audit_figure_geometry_v15`: text overlaps, edge clipping, tiny fonts, duplicate legends).
5. **Anti-Goodhart 3-Arm Blind Evaluation (`paperstudio.evaluation.v15_harness`, `paperstudio.evaluation.human_kit`)**:
   - Compare **Arm A** (science-fixed original), **Arm B** (skilled editor without Paper Studio on identical frozen facts), and **Arm C** (Paper Studio v15) per dimension across all 8 dimensions (`ml_relevance`, `general_ml_inspiration`, `page1_pull`, `whole_paper_coherence`, `human_readability`, `figure_exposition`, `core_contribution_memorability`, `intellectual_pleasure`).
   - **Strictly prohibited**: composite total-score averaging, converting task accuracy into subjective 9.5 scores, faking 48-hour delayed recall, or transferring blind results across post-hoc SHA changes.
   - Primary behavioral outcome: balanced 3-type transfer decisions (`positive`, `near_counterexample`, `insufficient_info`) with separate **confident-wrong** tracking. Tag all LLM runs `INTERNAL_SIMULATION_ONLY`; human trials stay `HUMAN_UNVERIFIED` until real author-collected responses arrive via the balanced-block offline kit (`build_balanced_block_schedule`).
6. **Strict Four-State Governance, Atomic Rollback & Privacy-Safe Export**:
   - Separate `preview_status`, `author_decision`, `verification_status`, and `author_signoff` (`signoffs_top` counts only actual non-null author waivers). Editing upstream files scopes invalidation strictly to affected proposals/signoffs.
   - Default export is **`anonymous`** (0 local paths, usernames, or private directory strings across nested ZIPs, PDF metadata, JSON, and logs). Use `private_audit` only for local internal review.
   - Full **1-action rollback** (`POST /api/projects/{id}/rollback` / `paperstudio rollback`) restores `.tex` sources, binary figures, figure scripts, `.bib`, and layout in one revision.
   - **Proposer never self-signs-off**; never `git push`, submit to venues, or modify disclosure/author placeholders without explicit author approval.

---

## 2. Unified v15.0 CLI, Web API & Dual-Harness Workflow

CLI, Web Studio, installed wheel, Codex, and Antigravity execute the **exact same backend services**:

```bash
# 1. Verify environment, TeX toolchain, corpus binding & optional PDF backend
paperstudio doctor --json

# 2. Open/resume local project (Mode A multi-file .tex or Mode B PDF)
paperstudio open ./main.tex --project ./paper.paperproject

# 3. Run Two-Track Science + Expression analysis & stratified metrics audit
paperstudio research ./paper.paperproject --json
paperstudio v11-audit ./paper.paperproject --venue ICML --year 2027 --phase initial --track theory --json

# 4. Launch Web Studio v15 (bilateral PDF compare, stratified metrics drilldown, anonymous export & 1-click rollback)
paperstudio studio ./paper.paperproject

# 5. Assess, certify, export cleanly (default: anonymous zero-leak bundle), or roll back entire managed tree
paperstudio assess ./paper.paperproject --mode accepted --compile-pdf --json
paperstudio certify ./paper.paperproject --compile-pdf --json
paperstudio export ./paper.paperproject ./out_dir --export-mode anonymous --compile
paperstudio rollback ./paper.paperproject
```

For coordinated **Antigravity ↔ Codex** dual-harness execution via Counterpoint Pure-MCP (or standalone single-harness two-session operation), see `docs/DUAL_HARNESS_GUIDE.md`.
