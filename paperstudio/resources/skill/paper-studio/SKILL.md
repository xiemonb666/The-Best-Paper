---
name: paper-studio
description: >-
  Universal AI research writing & verification workbench (Paper Studio v16.0,
  upgrading Paper Studio v15.0): unlimited lossless reading, science-first
  claim/condition/denominator verification, 8-contribution x 22-domain multi-label
  routing, 5-column venue resolution, strict 5-pass closure ledger, code-rendered
  visual verification, strict provenance 3-arm blind evaluation, and context-aware
  anonymous release.
---

# The Best Paper (`Paper Studio` v16.0) — Universal Decision-Changing Scientific Reading & Writing Workbench

> **Core Mission**: Serve ALL AI research domains (top conferences, top journals, and venue-TBD works). Judge scientific claims first, then layer contribution types, multiple research domains, target readers, and exact venue/year/track/article-type/phase rules. Never sacrifice scientific truth, hide scope conditions, or game internal metrics.

---

## 1. Non-Negotiable v16.0 Architecture & Epistemic Laws

1. **Unlimited Lossless Reading Policy (Dev & Normal Reading)**:
   - Zero artificial Paper Studio caps on reading tokens, model counts, reading passes, first-N nodes (no 18-node cap), assumption counts (no 24-assumption cap), character slices (no 280/320-char truncation), short-sentence drops (no `<4`-word premise filter), or response lengths.
   - `title`, `abstract`, `footnotes`, `tables`, `figures`, and `appendix` stay in the lossless visibility stream; physical provider limits (e.g. HTTP `finish_reason == "length"`) trigger verifiable continuation or explicit `HOLD`, NEVER silent `PASS` or cache poisoning.
   - Matched-budget caps apply ONLY inside isolated B vs C confirmatory experiments.
2. **Science-First Multi-Label Understanding & Non-Bypassable Stop-Gate (`paperstudio.research.science_track`)**:
   - Classify each manuscript/claim across 8 contribution types and 22 AI domains (multi-label, body-corroborated so a single incidental abstract mention never hijacks domain routing).
   - Separate four verification states: exact verbatim grounding, semantic/mathematical condition equivalence (`paperstudio.guard.compare_edit`), denominator/scope-aware evidence support (`check_claim_against_evidence`), and independent falsification (`run_independent_falsification`).
   - Empty inputs, dangling `Section N` / `Table N` / `Figure N` / `Appendix` references, `\iffalse`-hidden proofs, and missing evidence halt polishing (`STOP_EVIDENCE_GAP` / `execution_status="halted_stop_gate"`) and NEVER emit `complete`.
3. **Strict 5-Pass Closure & Single-Source Stratified Metrics (`paperstudio.research.five_pass`, `paperstudio.corpus.benchmarks`)**:
   - `audit_five_pass_ledger` and `audit_closure_record` verify all 5 passes are populated, zero open gaps remain, the selected route exists, delivery passed, and the delivered artifact digest matches the current manuscript.
   - `ExemplarCorpus` strictly separates `PRIMARY_PAGE_VERIFIED_4TESTS` (sourced solely from `primary_deep_reads_v15.json`, dropping to 0 if absent) from `V8_DOSSIER_EXTRACTED`.
   - `compute_stratified_metrics` and live `descriptive_style_stats.json` reconciliation guarantee identical single-source statistics across CLI, Web, handbooks, and prompts (counting `0`, excluding `None` from medians while retaining in `applicable`, excluding `"NA"` from `applicable`).
4. **Exact 5-Column Venue Resolution & Cross-Platform TeX/Export Integrity (`paperstudio.venue`, `paperstudio.ingest`, `paperstudio.release.anonymity`)**:
   - Resolve venues only on exact canonical `(venue, year, track, article_type, phase)` match; conflicts, unlisted editions, future years, or multi-match ambiguities return `REVIEW`.
   - Portable TeX ingestion enforces exact match vs unique `HOLD / CASE_MISMATCH` vs `BLOCK / AMBIGUOUS_PATH` vs `HOLD / MISSING_TARGET`, excluding `\iffalse` branches and stripping `%` comments before sentence parsing.
   - Context-aware anonymous export (`scan_export_bytes`) distinguishes TeX math operators/set-builder notation and compressed PDF image streams from real local paths (including verbatim paths, PDF `/Info` metadata, nested ZIPs, and GBK/UTF-16 encoded paths), flagging unreadable PDFs as `HOLD / UNREADABLE`.
5. **Strict Provenance 3-Arm Blind Evaluation (`paperstudio.evaluation.v15_harness`)**:
   - Compare **Arm A** (science-fixed original), **Arm B** (matched-budget strong editor without Paper Studio), and **Arm C** (Paper Studio v16) separately per provenance (`SYNTHETIC`, `INTERNAL_SIMULATION_ONLY`, `HUMAN_UNVERIFIED`, `HUMAN_VERIFIED`), reader stratum, and phase (`immediate` vs `followup`).
   - Permanently bans composite 8-dimension averaging, accuracy-to-9.5 conversion, cross-provenance pooling, self-declared `HUMAN_VERIFIED` (without external 64-hex custodian seal), fake 48h recall, and claiming cross-paper generalization from a single manuscript. `ORIGINAL_WINS` is always legal.
6. **Governance, Atomic Rollback & Zero Unauthorized External Actions**:
   - **Proposer never self-signs-off**; never `git push`, submit to venues, contact humans, send private drafts externally, or alter author/disclosure placeholders without explicit author approval.
   - Default export is `anonymous`; 1-action rollback restores the full managed tree atomically.

---

## 2. Unified v16.0 CLI, Web API & Dual-Harness Workflow

```bash
paperstudio doctor --json
paperstudio open ./main.tex --project ./paper.paperproject
paperstudio research ./paper.paperproject --json
paperstudio v11-audit ./paper.paperproject --venue ICML --year 2027 --phase initial --track theory --json
paperstudio studio ./paper.paperproject
paperstudio assess ./paper.paperproject --mode accepted --compile-pdf --json
paperstudio certify ./paper.paperproject --compile-pdf --json
paperstudio export ./paper.paperproject ./out_dir --export-mode anonymous --compile
paperstudio rollback ./paper.paperproject
```

For coordinated **Antigravity ↔ Codex** dual-harness execution via Counterpoint Pure-MCP (or standalone single-harness operation), see `docs/DUAL_HARNESS_GUIDE.md`.
