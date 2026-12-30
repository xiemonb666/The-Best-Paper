# Paper Studio v7.1 Architecture & Joint Engineering Decisions

## High-Level System Architecture

```text
  CLI (paperstudio · 30 cmds)    Local Web Studio (React+TS+KaTeX)      Agent Skill (SKILL.md)
             │                                  │                                 │
             └──────────────────┬───────────────┴────────────────┬────────────────┘
                                ▼                                ▼
                       FastAPI Local Server              Direct Python / Native-Host
                     (REST + SSE + Safe ZIP)              Packet Round-Trip Engine
                                │                                │
                                └───────────────┬────────────────┘
                                                ▼
                               PaperStudioService (Single Source of Truth)
       ┌────────────────────────┬───────────────┴──────────────┬────────────────────────┐
       ▼                        ▼                              ▼                        ▼
 Ingest & Patch Engine   7-Stage Editorial & Corpus     Deterministic Claim Guard   3-Track Blind Lab
 (Byte/UTF-16/Line AST,  (Stage 1.5 Contradictions,     (Clause-level metric/dir,   (11-Point Probes,
  occurrence_id, reverse  PaperEpistemicModel, Unified   quantifier/negation/latex,  Track 1 Soundness,
  patch, sweep segments,  pdf_metrics.py Schema 2.1,     Gate 3 hard export veto,    Track 2 Delta-Fid,
  normalized PDF bbox)    Coherence v7.1 & Stitcher)     Signoff & Export Preflight) Position-Swapped)
                                                │
                                                ▼
                     .paperproject/ (SQLite WAL + Immutable SHA-256 Object Store
                                     + Independent Provider Consent/Budget Ledger)
```

## Core Engineering Decisions (Joint Codex × Antigravity v7.1)

1. **Byte-Exact 3-Layer Representation (`Source` / `Syntax` / `Semantic`) & Non-Destructive Custom Edits**:
   - Unmodified bytes are never regenerated from an AST; edits apply strictly via byte/char/UTF-16 spans checked against `original_span_sha256` and `occurrence_id` (preventing silent multi-site mutation of repeated `\input{shared.tex}`).
   - Author manual edits store into `custom_ops` (`status="custom"`); plain `decide("accept")` fails closed (`HTTP 400`) unless `revert_to_suggested=True` is explicitly confirmed, protecting author prose from accidental overwrite.

2. **Gate 1–4 Closed-Loop Governance & Gate 3 Hard Veto**:
   - **Gate 1 (`diagnose` / `approve --skip`)**: Skipped issue spans are stored in `diagnosis_plan.json` and **enforced in code** at Gate 2 (`ingest-proposals` / `analyze`).
   - **Gate 1.5 (`detect_internal_contradictions`)**: Deterministically catches pre-existing manuscript contradictions (e.g., `p = 2.2e-15` vs. `p < 10^{-15}`, parameter-count conflicts) before rewriting starts.
   - **Gate 3 (`ingest-scores` / `select_safe_pass_proposals` / `get_export_preflight`)**: Isolated per-edit scores bind to the edited span hash; any `factual_pass=False` or stale Gate 3 score is **hard-blocked** from `batch-decide --accept-pass` and `export`.

3. **Deterministic Scientific Claim Guard + Signoff Preflight**:
   - Hard structural blockers (syntax, LaTeX command/env/delimiter integrity, `\ref`/`\cite` integrity, dependency/conflict violations, Gate 3 failures) can **never** be bypassed.
   - Heuristic scientific alerts (`quantifier_drift`, `metric_relation_drift`, `number_removed`, `numbered_reference_change`, `latex_comment_inserted`, `toy_example`, etc.) support span-SHA-bound human sign-off validated through `GET /signoff-preflight` (checking bidirectional `co_required` dependency closures and ensuring zero hard blockers exist).

4. **Unified Empirical Measurement Engine (`pdf_metrics.py`, Schema 2.1)**:
   - One canonical engine powers both offline benchmark generation (`110` SHA-verified classics vs. `43` cleaned ordinary controls) and live manuscript auditing—using exact `statistics.median`, abbreviation-safe sentence segmentation, case-sensitive figure/table caption parsing with Roman numerals, single-pass cropped main-body text parity, and Holm–Bonferroni multiple-testing correction (`0/14` significant -> confirms surface lexical metrics are descriptive priors only).

5. **Whole-Manuscript Coherence v7.1 & 3-Track Bidirectional Blind Lab**:
   - `coherence.py` wires `PaperEpistemicModel` into a cross-section charter and detects `dangling_anaphora`, `sibling_figure_caption_asymmetry`, `adjacent_register_seam`, `caption_body_duplication`, and cold section handoffs, separating `edit_introduced` from `pre_existing` seams.
   - `blind_lab.py` v2 enforces strict boolean parsing and separates **Track 1 Absolute Soundness** (`NEITHER` when pre-existing errata exist) from **Track 2 Edit-Delta Fidelity** (`pre_existing` vs. `edit_introduced` drift).

6. **Wheel-Safe Packaging, Hardened Server & Zero-CDN Web Studio**:
   - `paperstudio/resources.py` resolves `SKILL.md` and both empirical handbooks cleanly in both editable checkouts (`pip install -e .`) and isolated wheel installs (`pip install .`).
   - FastAPI upload extraction rejects ZIP path traversal (`../`), symlinks, and zip bombs; `review-bundle.zip?mode=accepted` never mislabels a preview PDF as `revised_accepted.pdf`.
   - Frontend assets (React, TypeScript, KaTeX, Inter, JetBrains Mono) bundle locally into `paperstudio/server/static/` with zero CDN calls, virtualized dual-PDF scrolling, balanced-brace `MathText`, modal focus traps, and full EN/中文 localization. Optional PyMuPDF (`AGPL-3.0`) remains cleanly isolated under `.[pdf]`.
