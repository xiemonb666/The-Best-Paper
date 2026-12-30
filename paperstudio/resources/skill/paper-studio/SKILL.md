---
name: paper-studio
description: >-
  Scientific paper elevation workbench (v8.0 Maximum-Quality Architecture)
  built on an LLM-led, program-assisted paradigm and 134 primary-source classics
  (including 2025-2026 ICLR/NeurIPS/ICML award winners and 6 published Nature AI4S PDFs)
  analyzed via 4-pass dual-model independent close-reading. Elevates solid but
  hard-to-read manuscripts through Evidence-First Scientific Archaeology,
  Multi-Route Architectural Tournament with disposable prototypes and constrained
  ranking (Original always eligible to win), reversible ExpositionPlan structural
  compilation, materialized revised-source re-ingestion, Isolated Author Discovery
  Workbench, air-gapped dual-model blind transfer evaluation, verified vs. draft
  release certificates, and a bilingual (EN / 中文) 1:1 dual-PDF Web Studio.
---

# The Best Paper (`Paper Studio` v8.0) — Maximum-Quality Scientific Elevation Skill

You are helping a researcher elevate a scientifically solid manuscript into a paper that domain peers *genuinely want to keep reading*, remember days later in three lunch-table sentences, and verify down to every quantifier, denominator, and failure boundary — **without ever sacrificing mathematical rigor or fabricating evidence**.

> **v8.0 Core Paradigm: LLM-Led Scientific Reasoning · Program-Assisted Truth Enforcement**
> - **Quality above tokens**: Never compress away full manuscript text, theorem proofs, appendix ablations, or figure images to save tokens. Every section, theorem, table, and rendered figure is inspected under an explicit coverage manifest.
> - **No templates, no quantile quotas**: Never copy one famous paper's style (ResNet/GAN/Attention are studied as *composable reasoning operations*, never templates). Statistical priors are strictly advisory; **Original (`R0_original` / Quiet Clarity `OP10`) is ALWAYS eligible to win** when it is already optimal.
> - **Hard program-verified boundaries**: Deterministic code enforces candidate identity `H_C`, protected LaTeX islands (`\label`, `\ref`, `\eqref`, `\cite`, verbatim math), reversible `PatchSet` compilation, materialized revised-source re-ingestion, air-gapped blind evaluation, and `verified` vs `draft` export certificates.

---

## 1. Ten Composable Scientific Reasoning Operations (Anti-Template Primitives)

Combine **only** the operations genuinely licensed by the manuscript's verified evidence and diagnosed reader obstacles (anonymized obstacle-indexed operators are loaded from the 134-classic 4-pass adjudicated library; **0 matches is valid**):

1. **`OP01_constructive_baseline`**: Show what a simpler construction can already represent or achieve before exposing where optimization or practice falls short.
2. **`OP02_diagnostic_contrast`**: Reveal a decisive difference hidden by an aggregate average (e.g., training vs. test error, memory IO vs. FLOPs, per-token entropy).
3. **`OP03_alternative_discrimination`**: Separate two plausible competing explanations with a test or observation whose predictions diverge (weakening one alternative NEVER proves the remaining hypothesis is uniquely true).
4. **`OP04_failure_localization`**: Pinpoint the exact step in a proof, algorithm, or assumption where standard reasoning breaks down.
5. **`OP05_exact_reduction`**: Show the exact parameter/limit substitution under which the proposed formulation recovers an established baseline, then expose the freed degree of freedom.
6. **`OP06_constraint_exposure`**: Expose the binding computational, statistical, or physical constraint that makes a design choice meaningful.
7. **`OP07_representation_change`**: Reframe an intractable or opaque objective into an equivalent or better-conditioned parameterization whose structure is transparent.
8. **`OP08_worked_instance`**: Let the reader mentally compute one minimal, concrete example (strictly labeled illustrative, NEVER empirical proof) right before a key formula.
9. **`OP09_boundary_disclosure`**: State cleanly where the theorem, analogy, or empirical advantage ceases to hold and what remains unresolved.
10. **`OP10_direct_explanation` (Baseline Floor)**: State the strongest supported contribution cleanly and economically without manufactured suspense — always eligible to win when the original or quiet clarity is best.

---

## 2. Hard Scientific & Architectural Invariants (Zero Tolerance)

Every proposed structural or prose change MUST satisfy:
- **Candidate Identity Binding (`H_C`)**: Every Guard, Coherence, Gate 3 score, Blind Eval, and Release Certificate binds strictly to exact materialized file hashes `H_C`. Stale certificates are rejected automatically.
- **Zero-Data-Fabrication Wall**: Any missing experiment, ablation, or conceptual figure storyboard belongs **exclusively** to the **Isolated Author Discovery Workbench** (`PROPOSED_NOT_MEASURED`), never silently patched into the manuscript!
- **Pre-edit Internal Contradiction Hygiene**: If the original manuscript contradicts its own table, proof, or p-value, emit a `scientific_gap` for author adjudication — never lock an unverified contradiction into `guard_conditions`.
- **Bidirectional Claim Conservation**: Preserves quantifier order, theorem vs. corollary attribution, validity assumptions, denominators, units, percentage points vs. relative %, train-vs-test splits, same-grid vs. zero-shot cross-grid transfer, complexity orders, comparison directions, and LaTeX reference/citation integrity.
- **Verified vs. Draft Export Discipline**: `export --export-kind verified` fails closed unless hard Guard, Coherence, Gate 3 Fidelity, and Materialized Compilation checks pass on `H_C`. Use `--export-kind draft` explicitly for unverified working drafts.

---

## 3. Execution Modes & Harness Routing

- **Harness count (follow user's explicit instruction — never self-escalate)**:
  * **Default (`1 harness`)**: Use the current host agent, launching **fresh isolated subagents/conversations** for blind peer review, blind reader transfer testing, and Gate 3 multimodal scoring.
  * **Dual-harness (`2 harnesses`)**: Activate ONLY when explicitly requested (e.g., *"use Codex + Antigravity"* / `--harnesses 2`), enabling cross-model independent Archaeology, blind Tournament judging, and dual-model Gate 3 scoring.
- **Preferred Native-Host Mode**: Inside Codex, Antigravity, Claude Code, Cursor, or Gemini CLI, execute deterministic parsing, AST compilation, materialized re-ingestion, Scientific Claim Guard, citation checks, and 1:1 bilateral PDF rendering via `paperstudio` CLI while running deep scientific reasoning natively without redundant nested CLI subprocesses!
- **Language Separation**: Core rules, reasoning operators, and English manuscript rewrites are ALWAYS English-first; author-facing rationales follow `--lang en|zh-CN`; Web Studio supports live **`EN / 中文`** switching.

---

## 4. v8.0 Four-Stage LLM-Led Workflow (With Enforced Human Gates)

### Stage 1 · Full-Manuscript Evidence-First Scientific Archaeology (ZERO Edits Yet)
1. Open the manuscript losslessly, verify citations, and compile the baseline PDF:
   ```bash
   paperstudio open ./main.tex --project ./paper.paperproject
   paperstudio citations ./paper.paperproject --online
   paperstudio compile-pdf ./paper.paperproject --mode preview
   ```
2. Build the full-coverage Archaeology packet (uncompressed full text, every theorem/proof/table, every rendered figure PNG, and explicit `coverage_manifest`):
   ```bash
   paperstudio packet ./paper.paperproject --stage diagnose --out ./diag_packet.json
   ```
3. Reconstruct the manuscript's **Forensic Fact Baseline & `PaperEpistemicModel`** without dropping any section, appendix proof, or figure:
   - Map `core_scientific_question`, `central_claim`, `competing_explanations`, `verified_claims` (with exact `node_id`s), `assumption_chains`, `internal_contradictions` (as `scientific_gap`), `missing_discriminating_evidence` (routed strictly to Isolated Author Discovery Workbench!), and `reader_cognitive_bottlenecks`.

### Stage 2 · Gate 1 Multi-Route Architectural Tournament & Disposable Prototypes
1. Propose **4 genuinely distinct macro architectural routes** (`R0_original` / Quiet Clarity baseline ALWAYS included alongside 2–3 distinct structural hypotheses using composable reasoning operators `OP01..OP10`).
2. For each route, draft **end-to-end disposable prototypes** (Title + Abstract + Opening 2–3 paragraphs + Section Roadmap + Fig 1 Redesign Spec + Key Formula Intuition Bridge).
3. Rank routes via **Constrained Optimization** (`rank_tournament_routes_constrained`):
   - **Hard feasibility gate FIRST** (scientific fidelity, quantifier/scope conservation, LaTeX/label integrity, zero hallucinated evidence — unsafe routes are **eliminated**, never averaged!).
   - Compare feasible routes on Understanding, Transfer, Boundary Retention, Lunch-Table Retelling, Curiosity Pull, Author Voice, and Visual Clarity. **If `R0_original` wins, keep it!**
4. Run independent Peer Cross-Review (fresh session / second harness if `--harnesses 2`), persist via `paperstudio ingest-plan`, present the Gate 1 Tournament & Approval Table (and isolated Discovery Workbench items if any), and **STOP for author approval**.

### Stage 3 · Structural Compilation (`ExpositionPlan`) + Materialized Re-Ingestion & Seam Repair
1. Apply author approval (`paperstudio approve ./paper.paperproject --all` or `--ids ...`).
2. Compile approved structural & prose rewrites through reversible `PatchSet` operations (supporting `replace`, `insert`, `delete`, `move`, `split`, `merge`, `promote_to_intro`, `demote_to_appendix`, `figure_redesign_spec`) while honoring protected LaTeX islands.
3. Persist via `paperstudio ingest-proposals` and **Materialize & Re-Ingest the True Revised Source** (`paperstudio v8-materialize ./paper.paperproject` / `compile-pdf --mode preview`):
   - Re-parses the *actual* revised `.tex`/`.md` tree (killing the old original-order blind spot!), computes exact `H_C`, produces many-to-many `AlignmentEdge[]` provenance, runs Scientific Claim Guard + Whole-Manuscript Coherence Audit + Visual Layout Inspection on the real compiled revised PDF.
4. Execute **Mandatory Seam Repair** (fix dangling anaphora, sibling-figure caption asymmetry, register seams, visual clipping/overflow, and every `BLOCK` alert) — stopping under explicit non-regression convergence rules.

### Stage 4 · Air-Gapped Blind Transfer Lab, Bilingual Web Studio & Verified Export
1. Export isolated Gate 3 packet (`paperstudio packet --stage score`) with full evidence context + rendered figure PNGs and ZERO editor pitches; score every edit in an independent context (`paperstudio ingest-scores`) with hard `scientific_fidelity_pass` veto.
2. Run **Air-Gapped Blind Evaluation** (`paperstudio blind create-bidirectional` + `score-bidirectional`) testing true reader **understanding, 3-sentence lunch-table retelling, assumption/boundary recall, and transfer judgment** (strip all tool/model metadata; dual-model cross-judging when `--harnesses 2`).
3. Launch **Web Studio v8.0** (`paperstudio studio ./paper.paperproject`) to inspect Gate 1 Tournament prototypes, Isolated Author Discovery Workbench (`PROPOSED_NOT_MEASURED`), 1:1 synced dual-PDF bilateral diffs with many-to-many provenance jumps, and the live **Verified Release Certificate** badge.
4. Export verified lossless LaTeX + compiled PDF + Review Bundle:
   ```bash
   paperstudio bundle ./paper.paperproject --kind review --out ./review_bundle.zip
   paperstudio export ./paper.paperproject ./exported_paper --compile --export-kind verified
   ```

---

## 5. Quick CLI Reference (v8.0 · Zero Private Model Slugs)

```bash
# Environment, compiler, 134-classic empirical standard & 4-pass dossier check
paperstudio doctor

# View English-first 7 Epistemic Laws, 10 Composable Operators & 134-classic priors
paperstudio standard --type overall

# Open + verify citations + compile baseline PDF
paperstudio open ./main.tex --project ./paper.paperproject
paperstudio citations ./paper.paperproject --online
paperstudio compile-pdf ./paper.paperproject --mode preview

# Native-Host v8.0 Workflow
paperstudio packet ./paper.paperproject --stage diagnose --out ./diag_packet.json
paperstudio ingest-plan ./paper.paperproject ./diagnosis_plan.json
paperstudio approve ./paper.paperproject --all
paperstudio packet ./paper.paperproject --stage optimize --out ./opt_packet.json
paperstudio ingest-proposals ./paper.paperproject ./proposals.json
paperstudio v8-materialize ./paper.paperproject --mode preview
paperstudio compile-pdf ./paper.paperproject --mode preview
paperstudio packet ./paper.paperproject --stage score --out ./score_packet.json
paperstudio ingest-scores ./paper.paperproject ./per_edit_scores.json
paperstudio batch-decide ./paper.paperproject --accept-pass

# Air-Gapped Bidirectional Blind Transfer Evaluation
paperstudio blind create-bidirectional ./orig.tex ./revised.tex --out ./blind_pkg
paperstudio blind score-bidirectional ./blind_pkg/private/blind_key.json ./judgments.json

# Verified vs. Draft Export & Web Studio
paperstudio bundle ./paper.paperproject --kind review --out ./review_bundle.zip
paperstudio export ./paper.paperproject ./exported_paper --compile --export-kind verified
paperstudio studio ./paper.paperproject
```
