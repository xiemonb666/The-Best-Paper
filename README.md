<div align="center">

# The Best Paper (`Paper Studio` v17.0)

### *Help researchers turn rigorous, dense manuscripts into papers where a reader closes the PDF able to make a concrete scientific judgment they could not make before.*

<p>
  <a href="./README.zh-CN.md"><img src="https://img.shields.io/badge/文档-简体中文-18181b?style=flat-square" alt="简体中文"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-047857?style=flat-square" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Version-v17.0.2-0f172a?style=flat-square" alt="Version v17.0.2">
  <img src="https://img.shields.io/badge/Python-3.11%2B-2563eb?style=flat-square" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/Corpus-3%20edition--bound%20records-7c3aed?style=flat-square" alt="3 edition-bound four-test records">
  <img src="https://img.shields.io/badge/Export-Anonymous%20or%20private-047857?style=flat-square" alt="Anonymous or private export">
</p>

**English** · [简体中文](./README.zh-CN.md) · [Dual-Harness Operating Guide](./docs/DUAL_HARNESS_GUIDE.md) · [Writing Standard Handbook (EN)](./BEST_PAPER_WRITING_STANDARD.md) · [Architecture](./docs/ARCHITECTURE.md) · [Agent Skill (`SKILL.md`)](./skill/paper-studio/SKILL.md)

</div>

---

> **Why does a deeper plain ResNet suffer *higher* training error when its hypothesis class strictly contains the shallow network?**
> **Why does GAN's zero-sum formulation turn implicit distribution matching into an exact Jensen–Shannon divergence equilibrium—and where does Proposition 2 break in practice?**
>
> Great papers do not manufacture suspense with rhetoric, drop caveats to look crisp, or game readability metrics. They build a **decision-changing mental model** inside the target venue's real page budget, backed by verifiable math, code-rendered figures that carry independent arguments, and lossless source-to-PDF accountability.

**The Best Paper** (*Paper Studio v17.0*) is a universal, local-first, evidence-preserving scientific writing, forensic verification, and whole-paper reconstruction workbench built jointly by **Antigravity** and **Codex (`max` reasoning via Counterpoint Pure-MCP)**.

---

## What is new in v17.0

1. Offline research identifies assumptions, binds measurements to experimental conditions and checks denominators and speedup arithmetic. Live research requires consent for each run. Four independent roles assess the science, predict reader misconceptions in reading order, challenge claims and defend the original. Unverified findings go to a separate review pool.
2. Compare the original with subtraction and structural rewrites. Reviving a rejected candidate creates a pending child. Stage 6 drift or a recommendation to revert blocks automatic acceptance. Coverage reports show unread evidence and truncated requests. Image pixels and lossy extraction require separate review.
3. The CLI, Web Studio and MCP share seven linked evidence records. Save the chain digest separately to detect wholesale project replacement. Anonymous packages omit original copies, reverse patches, diffs and private reports. Choose `private_audit` locally for reversible exports.

## Core Foundations (v15.0 → v16.0)

1. **Stratified Regional Metrics & Cryptographic Analysis Binding (`paperstudio/ingest/tex_metrics.py`, `paperstudio/manuscript/binding.py`)**:
   - Separates **`main_body`**, **`references`**, and **`appendix`** cleanly across multi-file TeX trees, counting `display_environments`, `equation_lines`, `numbered_equations`, `inline_math`, `prose_words`, and `sections` with clickable file/line/page drilldown (`GET /api/projects/{id}/metrics?mode=preview|accepted`).
   - Binds every analysis, audit, handbook, and export to exact `manuscript_sha256`, `corpus_version`, `denominator_definition`, `template_version`, and `algorithm_version`—eliminating split-truth drift between CLI, Web Studio, handbooks, and wheel.
   - Explicitly flags unresolved macros, missing includes, or unverified PDF-only sections as `REVIEW_REQUIRED` / `UNCONFIRMED` rather than fabricating zeros.
2. **Primary-Source 4-Test Classic Deep Reading (`paperstudio/corpus/primary_deep_reads.py`)**:
   - Of eight shipped dossiers, three have a valid edition digest, page count and complete four-test record. Two also match the current catalog. Five lack the evidence needed for verified status.
   - Tracks explicit per-paper `DeepReadStatus` (`PRIMARY_PAGE_VERIFIED_4TESTS`, `PRIMARY_EXCERPT_VERIFIED`, `SHA_IDENTITY_ONLY`, `COLLECTED_STATS_ONLY`, `LEGACY_UNREVIEWED`) so descriptive statistics are never conflated with deep primary-source reading.
3. **5-Pass Whole-Paper Reconstruction & Hardened Science Stop-Gate (`paperstudio/research/five_pass.py`, `science_track.py`, `expression_track.py`)**:
   - Structured 5-pass workflow: **Pass 1 Science-Only** (falsifiable claims, strongest baseline, counterexamples, hardened `STOP_EVIDENCE_GAP` unaffected by preamble macros or TeX comments) → **Pass 2 Multi-Route Competition** (≥3 routes including restrained edit and `ORIGINAL_WINS`) → **Pass 3 Objection-Driven Flow** → **Pass 4 End-to-End Payoff & Keep-Original Conservation** → **Pass 5 Final Compiled Artifact Read**.
   - Safe evidence propagation (`dry_run` preview + explicit `apply` / `clear`) with scoped invalidation so untouched sections remain workable.
4. **Figure-as-Argument Code-Rendered Visual Verification (`paperstudio/visuals/engine.py`)**:
   - Enforces a `FigureArgumentContract` (prior belief → post-figure decision → ablation vs table/sentence), **hard-blocks diffusion/AI-generated scientific figures**, checks 3-type CVD (deuteranopia, protanopia, tritanopia) + grayscale legibility, and audits real rendered geometry (`audit_figure_geometry_v15`: text overlaps, edge clipping, tiny fonts, duplicate legends).
5. **Anti-Goodhart 3-Arm Blind Evaluation & Offline Human Kit (`paperstudio/evaluation/v15_harness.py`, `human_kit.py`)**:
   - Evaluates **Arm A** (science-fixed original) vs **Arm B** (skilled editor control) vs **Arm C** (Paper Studio v15) strictly **per dimension** across all 8 dimensions—banning composite averages, accuracy-to-9.5 conversion, and fake 48-hour recall.
   - Measures balanced 3-type behavioral transfer (`positive`, `near_counterexample`, `insufficient_info`) plus **confident-wrong** attributions; clearly isolates `INTERNAL_SIMULATION_ONLY` model runs from `HUMAN_UNVERIFIED` offline balanced-block human kits (`build_balanced_block_schedule`).
6. **Anonymous Export Controls, 4-State Governance, Atomic Group Accept & 1-Action Full Rollback (`paperstudio/release/anonymity.py`, `storage/snapshot.py`, `frontend/`)**:
   - Default **`anonymous`** export strips local paths, usernames, and private workspace metadata across nested ZIPs, PDF metadata, JSON, and logs (`private_audit` remains opt-in for local internal audit).
   - **Web Studio v17** exposes stratified regional metrics with drilldown, 4-state proposal governance (`preview_status`, `author_decision`, `verification_status`, `author_signoff`), Keep-Original rationale inspection, atomic dependency-group accept (`/accept-group`), anonymous/private export toggle, and **1-click full-tree rollback** (`/rollback`: `.tex` + binary figures + figure scripts + `.bib` + layout).

---

## Quickstart (Zero API Keys Required for Local Audits & Studio)

```bash
# Install base CLI + Web Studio v17 + DocGraph + 5-Pass & Evaluation Engine
pip install .

# Optional: enable 1:1 PDF rendering, spatial math/ink forensics & geometry crop audits (AGPL-3.0 extra)
pip install ".[pdf]"

# Verify environment, LaTeX compiler, live corpus binding & optional PDF backend
paperstudio doctor --json

# Open a local LaTeX or PDF manuscript, inspect stratified metrics, and launch Web Studio v17
paperstudio open examples/mini_residual_study/main.tex --project ./mini.paperproject
paperstudio research ./mini.paperproject --mode offline --json
paperstudio trace ./mini.paperproject --json
paperstudio v11-audit ./mini.paperproject --venue ICML --year 2027 --phase initial --track theory --json
paperstudio studio ./mini.paperproject

# Export a privacy-clean anonymous bundle or roll back the entire managed tree in one command
paperstudio export ./mini.paperproject ./out_dir --export-mode anonymous --compile
paperstudio rollback ./mini.paperproject
```

For optional live research, start a local Ollama daemon with cloud access disabled and set `OLLAMA_NO_CLOUD=1` for the client. Replace the model name below with an installed model. Each reading checkpoint uses a separate request.

~~~bash
paperstudio research ./mini.paperproject --mode live --provider ollama --model YOUR_MODEL --consent --json
paperstudio research-get ./mini.paperproject --json
paperstudio mcp
~~~

The MCP command serves newline-delimited JSON-RPC over standard input and output. Check the status and trace if a budget runs out, a response is truncated or coverage is incomplete.

---

## Core Architecture

- **`paperstudio/docgraph/` & `paperstudio/forensics/`**: Executable compositional boolean/objective semantics, spatial 2D math & overline/CMSY/CMEX ink recovery, stratified TeX↔PDF alignment, and 5-state measurement honesty (`MEASURED`, `VERIFIED_ABSENT`, `STRUCTURALLY_NA`, `EXTRACTION_FAILED`, `EVIDENCE_CONFLICT`).
- **`paperstudio/ingest/` & `paperstudio/manuscript/`**: Regional TeX metrics (`tex_metrics.py`), canonical tree/state SHA-256 binding (`binding.py`), immutable `PageInventory`, Mode A multi-file include graph, and Mode B lossless appendix preservation.
- **`paperstudio/corpus/`**: 227-PDF geometry+TOC re-audited descriptive stats (`descriptive_style_stats.json`), 4 separated knowledge tables (`official_venue_rules`, `descriptive_style_stats`, `mechanism_hypotheses`, `reader_tested_interventions` kept empty/`HUMAN_UNVERIFIED`), and eight dossiers with separate edition verification (`primary_deep_reads_v15.json`).
- **`paperstudio/research/` & `paperstudio/visuals/`**: Science Track + Expression Track + 5-Pass Reconstruction Ledger (`five_pass.py`) + Figure-as-Argument code-rendered visual geometry/CVD verifier (`visuals/engine.py`).
- **`paperstudio/evaluation/` & `paperstudio/release/`**: 3-arm A/B/C per-dimension blind harness (`v15_harness.py`), offline balanced-block human trial kit (`human_kit.py`), recursive anonymous export sanitizer (`release/anonymity.py`), public-leak guards (`release/public_leaks.py`), and `G0–G12` release gates.
- **`frontend/`**: Bilingual (EN / 中文) React + TypeScript Web Studio v17 with locally bundled KaTeX & fonts (zero CDN calls), bilateral PDF viewer, stratified metrics & binding drilldown panel, dependency-group accept, anonymous export toggle, and 1-click full-tree rollback.

---

## Epistemic & Privacy Guarantees

- **No Score Gaming**: Descriptive corpus quantiles are never optimization targets; composite averages and accuracy-to-subjective-score conversions are banned.
- **No Unverified Human Claims**: Model blind evaluations are explicitly labeled `INTERNAL_SIMULATION_ONLY`; human reader evaluation tables remain `HUMAN_UNVERIFIED` until real author-collected responses are recorded.
- **Bundled benchmark corpus** includes bibliographic records, source links, SHA-256 digests, derived measurements, editorial annotations and short excerpts from open-access papers. The package omits the source PDFs. The papers and excerpts remain subject to their respective rights and licenses.

## License

MIT License — see [LICENSE](./LICENSE). Optional PyMuPDF rendering (`pip install ".[pdf]"`) is a separate AGPL-3.0 dependency installed only when explicitly requested.
