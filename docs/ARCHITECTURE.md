# Paper Studio v8.0 Architecture & Joint Engineering Decisions

## High-Level System Architecture

```text
  CLI (paperstudio · 31 cmds)    Local Web Studio (React+TS+KaTeX)      Agent Skill (SKILL.md)
             │                                  │                                 │
             └──────────────────┬───────────────┴────────────────┬────────────────┘
                                ▼                                ▼
                       FastAPI Local Server              Direct Python / Native-Host
                     (REST + SSE + Safe ZIP)              Packet Round-Trip Engine
                                │                                │
                                └───────────────┬────────────────┘
                                                ▼
                               PaperStudioService (Single Source of Truth)
  ┌─────────────────────────┬───────────────────┴──────────────────┬─────────────────────────┐
  ▼                         ▼                                      ▼                         ▼
v8.0 Compiler & P1       LLM-Led Editorial & 134-Classic        Deterministic Claim Guard  Air-Gapped Blind Lab
(ExpositionPlan AST,     Corpus (4-Pass Dossiers, 612 Anon      (Clause-level metric/dir,  (Physically Isolated
 7-Part Fingerprint H_C, Operators, OP01-OP10 Primitives,        quantifier/negation/latex, Temp Trial Folders,
 Materialized Re-Ingest, Stage 1.5 Contradictions, Schema 2.2    Gate 3 Hard Veto, Honest   Leakage Scanner,
 Many-to-Many Provenance 134 Classics vs 43 Controls, 6 Nature   verified vs draft Export,  2-Model Swapped
 & Reverse Restoration)  PDFs, Isolated Discovery Workbench)     Signoff Preflight)         Position Debiasing)
                                                │
                                                ▼
                     .paperproject/ (SQLite WAL + Immutable SHA-256 Object Store
                                     + artifacts/v8/{tournament,discovery,materialized,certificate})
```

## Core Engineering Decisions (Joint Codex × Antigravity v8.0)

1. **LLM-Led, Program-Assisted Split (Zero Artificial Quality Caps)**:
   - Removed artificial context-truncation, image-count, and proposal-count caps in the native/direct editorial layers (`unlimited_compute` defaults), and removed surface-quantile auto-rewrite triggers.
   - Creative scientific framing is governed by **Stage 1 Deep Archaeology**, **Stage 2 Multi-Route Architecture Tournament** (with **`R0_original` always eligible to win** and fidelity-unsafe routes eliminated before ranking), **10 Composable Scientific Reasoning Operations (`OP01–OP10`)**, and **612 anonymized obstacle-indexed operators** distilled from 134 classics (author/title identities stripped during drafting to prevent template mimicry).

2. **P0 Reversible `ExpositionPlan` Structural Compiler & 7-Component Candidate Fingerprint ($H_C$)**:
   - `paperstudio/v8/compiler.py` compiles macro structural operations (move, merge, split, replace, insert) safely over multi-file LaTeX/Markdown manuscripts with byte-exact reverse restoration (`reverse_ok=True`) and strict collision/overlap/non-editable guards.
   - `paperstudio/v8/fingerprint.py` binds every candidate state to a deterministic 7-component SHA-256 fingerprint $H_C$ (source tree, structural plan, proposals, decisions, custom edits, materialization mode, compiler version).

3. **P1 Materialized Revised-Source Re-Ingestion & Many-to-Many Provenance**:
   - `paperstudio/v8/materialize.py` eliminates the classic original-order overlay blind spot by materializing the actual revised files into a workspace, re-parsing the revised AST, running bidirectional claim verification (`original -> revised` and `revised -> original`), emitting `BlockAlignmentEdge` provenance links (with bilateral PDF page fallback in `/api/projects/{id}/state`), optionally compiling the revised Tectonic/LaTeX PDF, and binding a `ReleaseCertificate` to the exact $H_C$.
   - **Certified `verified` vs. Honest `draft` Export:** `export_kind="verified"` fails closed unless `claim_audit.certified == True` and `ReleaseCertificate.candidate_fingerprint == H_C`. Conservative prose-rewrite checks emit `draft` bundles with an explicit `UNVERIFIED_DRAFT_WARNING.txt` under `export_kind="auto"`—never forging certification.

4. **Isolated Author Discovery Workbench (`PROPOSED_NOT_MEASURED`)**:
   - Follow-up scientific hypotheses, diagnostic ablations, and storyboard panel proposals live strictly in `artifacts/v8/discovery_workbench.json` tagged `PROPOSED_NOT_MEASURED` and are structurally blocked from entering manuscript patches.

5. **134-Classic 4-Pass Dual-Model Corpus & Unified Schema 2.2 Measurement Engine**:
   - All 134 verified classics (`3,864` PDF pages, including 24 new 2025–2026 award winners & AI4S landmarks and **6 published *Nature* PDFs**) were read independently by Antigravity (Pass A) and Blind Codex (Pass B) and deterministically adjudicated (`work_editions.json`, `deep_craft_dossiers_v8.json`, `transferable_operators_v8.json`).
   - One canonical engine (`paperstudio/editorial/pdf_metrics.py`) benchmarks all 134 classics vs. 43 cleaned ordinary controls (`0/14` surface metrics survive Holm–Bonferroni correction, $p_{\text{adj}} \ge 0.2499$ — proving surface lexical counters are advisory priors only).

6. **Physically Isolated Air-Gapped Blind Lab, 14 Counterfactual Certification Tests & Wheel-Safe Packaging**:
   - `paperstudio/eval/blind_lab.py` materializes isolated temporary evaluation directories containing only clean manuscript A/B pairs with automated leakage scanning (`leakage_warnings == []`), Forward + Swapped dual-model position debiasing, and strict `model_simulation` provenance tagging.
   - `tests/test_v8_counterfactual_14.py` certifies 14 critical invariants (stale certificate rejection, uncertified verified-export failure, `PROPOSED_NOT_MEASURED` isolation, blind-lab leakage blocking, macro move/split reversibility, JHEP preamble `\abstract{...}` parsing, etc.).
   - `paperstudio/resources.py` resolves `SKILL.md` and bilingual Schema 2.2 handbooks identically in editable checkouts (`pip install -e .`) and isolated non-editable wheel installs (`pip install .`), with zero-CDN local frontend bundling (`paperstudio/server/static/`).
