# Paper Studio v4 Architecture & Joint Design Decisions

## High-Level System Architecture

```text
  CLI (paperstudio)       Local Web Studio (React+TS+KaTeX)       Agent Skill (SKILL.md)
         │                               │                                  │
         └───────────────┬───────────────┴──────────────────┬───────────────┘
                         ▼                                  ▼
                FastAPI Local Server (REST + SSE)    Direct Python API
                         │                                  │
                         └───────────────┬──────────────────┘
                                         ▼
                        PaperStudioService (Single Source of Truth)
                 ┌───────────────────────┼───────────────────────┐
                 ▼                       ▼                       ▼
     Ingest & Patch Engine    7-Stage Editorial & Corpus   Deterministic Claim Guard
    (LaTeX/MD/PDF byte AST,   (Diagnostics, Claim Ledger,  (Relational metric/dir/unit,
     occurrence_id, reverse    Narrative Arc, FTS5 Corpus,  quantifier/negation/syntax,
     patch, sweep segments)    Real Multi-Provider LLM)     M2/M4 whole-merged checks)
                 │                       │                       │
                 └───────────────────────┼───────────────────────┘
                                         ▼
              .paperproject/ (SQLite WAL + Immutable SHA-256 Object Store
                              + Independent Provider Consent/Budget Ledger)
```

## Key Engineering Decisions Resolved Jointly (Codex × Antigravity)

1. **Byte-Exact 3-Layer Representation (`Source` / `Syntax` / `Semantic`)**:
   - Unmodified bytes are never regenerated from an AST; edits apply strictly via byte-offset spans checked against `original_span_sha256` and `occurrence_id` (preventing silent multi-site mutation of repeated `\input{shared.tex}`).
2. **Sweep-Line Interval Segmentation for Overlapping Multi-Issue Highlights**:
   - Replaces fragile `.split()` string matching (which failed on duplicate sentences, overlaps, deletions, and zero-issue drafts in v3) with atomic non-overlapping `SweepSegment[]` intervals carrying `proposal_ids[]` and structural badges.
3. **Whole-Merged-Manuscript Validation & M2/M4 Cross-Proposal Dependency Atomicity**:
   - Partial acceptance of individually valid edits can break manuscript coherence (demonstrated on v3's M2/M4 pair: 32/128 combinations introduce undefined rule references). `PaperStudioService.decide_proposal(..., accept_dependencies=...)` resolves prerequisite groups atomically in one SQLite revision and immediately re-validates the merged draft.
4. **Relational Scientific Claim Guard + 4 Claim Change Classes**:
   - Checking only number sets misses direction reversals (e.g., FlashAttention p. 6 Fig. 2: swapping 66.6/75.2 GFLOPs or 40.3/4.4 GB HBM). Guard models relational tuples and distinguishes `EQUIVALENT`, `NARROWED` (allowing evidence-backed narrowing of overclaiming originals), `EVIDENCE_CORRECTED`, and `UNSUPPORTED_DRIFT`.
5. **Separated Privacy/Consent Ledger & Local-First Bundling**:
   - `provider.sqlite3` stays independent of manuscript Undo/Redo so consent and usage never roll back. `LOCAL_OFFLINE`, `LOCAL_MODEL` (Ollama), `EXTERNAL_CLI` (`codex exec`), and `EXTERNAL_API` are explicitly disclosed. Frontend assets including KaTeX fonts bundle locally into `paperstudio/server/static/` (zero CDN requests, zero Node.js required for end users). PyMuPDF (`AGPL-3.0`) is cleanly isolated as optional extra `[pdf]`.
