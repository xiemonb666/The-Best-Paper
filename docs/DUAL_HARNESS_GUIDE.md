# Paper Studio v16.0 — Dual-Harness & Single-Harness Operating Guide

This guide defines how **Antigravity** and **Codex** (via Counterpoint Pure-MCP) — or a **single harness using two isolated contexts** — operate **Paper Studio v16.0** through the **exact same unified CLI, Web API, and installed wheel logic**, with **unlimited lossless reading during dev & normal reading** (matched-budget caps reserved strictly for isolated B vs C confirmatory evaluations).

---

## 1. Core Operating Principles

1. **Single Source of Truth Across All Entrypoints**:
   - Never run ad-hoc regex scripts that contradict `paperstudio`. Both harnesses call the exact same `paperstudio` Python package (`paperstudio.cli`, `paperstudio.service.PaperStudioService`, `paperstudio.server.app`, `paperstudio.corpus`, `paperstudio.research`, `paperstudio.visuals`, `paperstudio.evaluation`).
   - Every artifact MUST preserve `analysis_binding` (`manuscript_sha256`, `corpus_version`, `denominator_definition`, `template_version`, `algorithm_version`).
2. **Proposer Never Self-Signs-Off**:
   - In dual-harness mode: one harness proposes a scientific derivation, code fix, or prose/figure rewrite; the peer harness independently re-derives, re-compiles, or blind-evaluates before sign-off.
   - In single-harness mode: launch a fresh, isolated session/subagent with zero access to the author's design rationale or answer keys to perform independent verification and blind evaluation.
3. **Strict Isolation & Authorization Boundaries**:
   - Keep public system development strictly isolated from private manuscripts (`0` private paths, filenames, project IDs, or unpublished drafts inside the public repository, tests, docs, or wheels).
   - Never execute `git push`, venue submission, or edits to author-disclosure or anonymity placeholders without explicit user authorization.

---

## 2. Recommended Division of Labor (Antigravity ↔ Codex via Counterpoint Pure-MCP)

| Track | Primary Owner | Independent Peer Verifier | Shared Contract / Handoff |
|---|---|---|---|
| **DocGraph, TeX/PDF ingestion, stratified metrics, storage, atomic rollback, anonymous export, release gates** | Codex (`max` effort, isolated git worktree) | Antigravity (clean-venv wheel & browser QA) | Disjoint file ownership + posted JSON API contracts in shared room |
| **Primary-source classic reading, 5-pass whole-paper reconstruction, Figure-as-Argument, Web Studio UI, 3-arm eval harness** | Antigravity (isolated git worktree) | Codex (`read-only`, `max` effort final audit) | Shared `analysis_binding` + exact API contract parity |
| **Mathematical & empirical verification on a target manuscript** | Codex (`read-only`, exact symbolic/rational + fresh-seed Monte Carlo scripts) | Antigravity (independent cross-check & LaTeX diff audit) | Reproducible standalone verification scripts pinned to manuscript SHA-256 |
| **Sealed 3-Arm Blind Evaluation (`Arm A` vs `Arm B` vs `Arm C`)** | Isolated blind-reader contexts (zero access to authoring rationale or blind keys) | Peer harness independent cold-read on exact final PDF SHA-256 | Frozen protocol & task bank opened strictly ONCE after system freeze |

---

## 3. End-to-End Executable Workflow (Identical Across CLI, Web & Wheel)

### Stage 0 — Immutable Baseline & Intake
```bash
paperstudio doctor --json
paperstudio open ./main.tex --project ./paper.paperproject
```
- Verify `analysis_binding.manuscript_sha256` and confirm original files (`.tex`, `.bib`, binary figures, figure scripts) are snapshotted for 1-action rollback.
- Check `GET /api/projects/{id}/metrics?mode=preview` (or CLI) for stratified `main_body` / `references` / `appendix` counts and any `REVIEW_REQUIRED` / `UNCONFIRMED` flags before editing.

### Stage 1 — Pass 1 (Science-Only) & Stop-Gate
```bash
paperstudio research ./paper.paperproject --json
```
- Reconstruct falsifiable claims, strongest baseline, cost axes, and assumptions.
- If `STOP_EVIDENCE_GAP` fires, resolve missing derivations/experiments in a separate verification branch first. Sync verified facts identically across Arms A, B, and C before competing writing routes.
- Preview evidence-change propagation safely with `POST /api/projects/{id}/research-propagation` (`{"dry_run": true}`) before applying freezes, and clear resolved freezes via `POST /api/projects/{id}/research-propagation/clear`.

### Stage 2 — Passes 2–4 (Multi-Route Competition & Figure-as-Argument)
- Compete **>=3 distinct routes** (`Arm A` science-fixed original, `Arm B` skilled editor control, `Arm C1`/`Arm C2` Paper Studio v15 reconstructions). `ORIGINAL_WINS` is always legal.
- Build figures strictly via reproducible code (PDF/SVG). Verify every figure with `FigureArgumentContract` (hard-blocking AI/diffusion media), 3-type CVD + grayscale audit, and `audit_figure_geometry_v15` (collision/clipping/tiny-font/duplicate-legend checks).
- Record any voluntarily retracted edit where an experiment worsened reader comprehension or introduced misreads.

### Stage 3 — Pass 5 (Compiled Venue Audit, Review & Rollback Readiness)
```bash
paperstudio v11-audit ./paper.paperproject --venue ICML --year 2027 --phase initial --track theory --json
paperstudio studio ./paper.paperproject
```
- Inspect side-by-side compiled PDFs, stratified metrics drilldown, 4-state proposal governance (`preview_status` / `author_decision` / `verification_status` / `author_signoff`), and keep-original rationales in Web Studio v15.
- Accept dependency-closed proposal groups atomically (`POST /api/projects/{id}/accept-group`) or roll back the entire managed tree in one action (`POST /api/projects/{id}/rollback`).

### Stage 4 — Sealed 3-Arm Blind Evaluation & Privacy-Safe Export
- Run 3-arm (`A` vs `B` vs `C`) blind evaluation on the **exact frozen final compiled PDF SHA-256** (`paperstudio.evaluation.v15_harness`). Report all 8 dimensions separately — NEVER collapse into a composite average and NEVER convert task accuracy into subjective 9.5 scores.
- Label all model blind reads `INTERNAL_SIMULATION_ONLY`; generate an offline balanced-block human blind-read kit (`paperstudio.evaluation.human_kit`) keeping `KEEP_PRIVATE.csv` physically isolated and status `HUMAN_UNVERIFIED` until real human records arrive.
- Export with `export_mode="anonymous"` (default) for sharing or peer review; verify zero local path/username leaks across nested ZIPs, PDF metadata, and JSON:
```bash
paperstudio export ./paper.paperproject ./release_out --export-mode anonymous --compile
```
