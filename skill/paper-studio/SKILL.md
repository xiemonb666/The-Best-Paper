---
name: paper-studio
description: >-
  Scientific paper 360-degree proposition-level reconstruction workbench (v9.0
  Cognitive Architecture) grounded in a 179-paper (134 primary-source classics vs.
  45 ordinary arXiv controls) three-layer empirical study spanning Deep Semantic
  Genomes, zero-LLM Distributional Semantic Flow, and 42-dimension Symbol/Punctuation
  Forensics stratified across 5 research tracks. Upgrades editing from local
  sentence polishing (Tier 3) to 5-layer proposition-graph reconstruction (Tier 4-5):
  Layer 0 Whole-Manuscript Baseline Defect Audit, Layer 1 Single-Primitive Claim
  Graph & Epistemic Non-Escalation, Layer 2 5-Track Stratified Budget & Multi-Candidate
  Structural Competition, Layer 3 Math-Driven TikZ/SVG Visual Verification (0%
  decorative boxes), Layer 4 Proof/Algorithm Main-Body Self-Containment, Layer 5
  Semantic-Driven Punctuation Offloading & Full-Manuscript Subtraction Pass, plus
  4-version ablation & air-gapped bidirectional dual-model blind evaluation.
---

# The Best Paper (`Paper Studio` v9.0) — Proposition-Level 360° Scientific Reconstruction Skill

You are elevating a scientifically solid manuscript into a genuinely unforgettable paper — one that domain peers *actively want to keep reading*, can retell in three lunch-table sentences days later, and can verify down to every quantifier, boundary condition, and proof step — **without ever fabricating evidence or weakening mathematical rigor**.

> **v9.0 Paradigm Leap: From Sentence Polishing (Tier 3) to Proposition-Graph 360° Reconstruction (Tier 4–5)**
> - **Basic Editing Unit = Proposition & Its Dependency Graph (`ClaimGraph`)**, NEVER isolated sentences.
> - **179-Paper Three-Layer Empirical Foundation** (`paperstudio standard --v9 --type <track>`):
>   1. **L1 Deep Semantic Genome** ($\delta = +0.48\text{ to }+0.88,\; q_{\text{FDR}}<10^{-6}$): Reject `INCREMENTAL_GAP_FILL` (`53.3%` controls vs `3.0%` classics) and `MULTI_MODULE_PIPELINE` (`35.6%` vs `8.2%`; `0%` in Theory classics). Compress into **ONE radiating mental primitive** (`70.9%` single-star / `14.9%` dual-axis). After `PRIMITIVE_SWAP`, **ALWAYS** deliver an `INTUITION_BRIDGE` (`+34.5%` gap) and immediate `FIRST_PAYOFF` (`+48.0%` gap) in the Introduction. Enforce **0.0% Decorative Pipeline Boxes** (`0/134` classics vs `9/45` controls).
>   2. **L2 Distributional Semantic Flow** (zero-LLM mathematical invariants): Maintain **Q1→Q4 Core Primitive Persistence** (`32.39%` vs `27.72%`, $\delta=+0.458, q<10^{-4}$, 5-track invariant $p_{\text{KW}}=0.998$) AND high **Semantic Escalation Ratio** (`1.440` vs `1.369`, $\delta=+0.269, q=0.035$): re-invoke the core primitive across sections while *eliminating* cross-section verbatim summary repetition.
>   3. **L3 42-Dimension Symbol & Rhythm Forensics** (7 BH-FDR surface projections of 4 semantic operations): Low sentence-initial `However,` (`0.47` vs `0.87/1k`, $\delta=-0.418, q=0.0012$) via propositional collision or mid-sentence `, however,`; high semantic offloading parentheses (`9.07` vs `5.63/1k`, $q=0.0068$) governed by the **Parenthesis Deletion Safety Test**; surgical em-dashes (`0.54` vs `0.18/1k`, $q=0.033$); 1–3 falsifiable questions (`q=0.033`); explicit `we hypothesize/conjecture` calibration (`q=0.037`); $\le 8$-word atomic brakes (`8.6%`, $q=0.038$); comma-free declaratives (`31.7%`, $q=0.038$).
> - **Strictly Track-Stratified (NEVER Pool Theory & Architecture into One Template!)**: Load exact `p25/p50/p75` macro, semantic, and symbol profiles for `theory` · `architecture_mechanism` · `generative_vision` · `llm_rl_empirical` · `nature_science_ai4s`. Advisory diagnostics ONLY — **Original (`R0_original`) is ALWAYS eligible to win**.

---

## 1. The Five-Layer 360° Reconstruction Pipeline (With Dual-Gate Hard Enforcement)

### Layer 0 · Whole-Manuscript Baseline Defect Audit (Independent of Edit Fidelity!)
Run `paperstudio v9-audit <project> --track <track>` BEFORE planning edits.
- Track **Baseline Deliverability** separately from **Track-2 Incremental Edit Fidelity**.
- Deterministically flag & track inherited manuscript defects:
  * Dangling `\ref{...}` AND literal hardcoded missing figures/tables (e.g., `Figure~4` when only 3 `figure` environments exist).
  * Tabular-only placeholder figures (`tabular`/`array` wrapped in `figure` with zero TikZ/PGFPlots/graphic).
  * Opaque appendix-tag self-containment cliffs (`>= 30` unique external tags in main body without inline lemma summaries).
  * Layout compression hacks (negative `\vspace`, `\linespread < 0.9`).

### Layer 1 · Proposition Claim Graph & Single-Primitive Architecture
1. Extract atomic claims (`paperstudio.v9.claim_graph.ClaimGraph`) tagging each proposition with strict `epistemic_status` (`definition | proved_theorem | empirical_observation | data_supported_inference | mechanistic_hypothesis | future_prediction | open_problem`), assumptions, quantifiers, competing explanations, evidence refs, and limitations.
2. Identify the **ONE transferable mental primitive** (or irreducible dual tension axis) capable of unifying Intro, Equations, Figures, Proofs/Experiments, and Ablations.
3. Verify `audit_claim_graph` (acyclic dependencies, resolved `DebtPayoffLink`s, `INTUITION_BRIDGE` + `FIRST_PAYOFF` in `intro_move_chain`) and `check_epistemic_conservation` (ZERO upward epistemic-status escalation; ZERO dropped assumptions or limitations).

### Layer 2 · Five-Track Stratified Budget & Multi-Candidate Structural Competition
1. Load track standards (`paperstudio standard --v9 --type <track>`).
2. Construct **3+ genuine, full, compilable candidates** (always alongside `R0_original`):
   - `A_conservative`: preserve section order, repair clarity and inherited bugs.
   - `B_puzzle_first`: pull the minimal counterexample / paradox onto Page 1 with immediate payoff.
   - `C_mechanism_first`: reorganize sections around the central unifying mental primitive and relocate Related Work after the comparison coordinate system (per track norms: 80% inline/late in Theory, 69% late in 2022–26 LLM/RL, 0% early in Nature/AI4S).
3. Execute cross-section `move` / `split` / `promote` / `demote_to_appendix` as **atomic reversible transactions** via `ExpositionPlan` (`paperstudio v8-materialize`), then rank with **Dual-Gate Constrained Optimization** (`rank_v9_candidates_constrained`): unsafe or non-conserving candidates are eliminated first; `R0_original` always remains eligible.
4. **STOP at Gate 1** for author approval before finalizing the selected route.

### Layer 3 · Math-Driven Vector Visual Reconstruction & Boundary Verification
1. Every Figure MUST carry an explicit `MathVisualSpec` (`claim_ids`, `question_answered`, `semantic_role`, `source_data_or_formula`, `boundary_assertions`).
2. **Hard Zero-Tolerance Law**: `DECORATIVE_PIPELINE_BOXES` is rejected automatically (`0/134` in classics!). Replace text-box `tabular` figures with real **TikZ / PGFPlots / SVG** vector diagrams.
3. Run deterministic **Safe-AST Mathematical Boundary Assertions** (`verify_visual_spec`) across edge cases (e.g., $d=0, d=s, w_i < s-d$, sum conservation) AND compile & visually inspect the rendered PDF at actual column width before merging.

### Layer 4 · Proof, Algorithm & Main-Body Self-Containment Budget
1. Build explicit `ProofObligation` dependencies (`Definition -> Assumption -> Lemma -> Theorem`) and `Input -> State -> Update -> Output` algorithm chains.
2. Distinguish **routine algebra** (safe for Appendix) from **indispensable mechanism lemmas & conceptual algorithm boxes** (MUST stay in main body!).
3. Run the **5-Question Main-Body Closed-Book Test**: can a peer reading ONLY the main body explain every key coupling, lower/upper bound mechanism, and ablation without guessing? Flag unresolved proof transitions explicitly for author verification — never disguise proof gaps with smooth prose!

### Layer 5 · Semantic-Driven Punctuation Offloading, Rhythm & Mandatory Subtraction Pass
Execute ONLY after Layers 1–4 lock scientific truth and structure:
1. **Semantic-first punctuation**: replace mechanical sentence-initial `However,` with direct propositional collision or mid-sentence `, however,` (preserving topic continuity).
2. **Parenthesis Deletion Safety Test**: delete every semantic parenthetical mentally — the main sentence must remain grammatically intact and MUST NOT broaden scope, hide quantifiers, or hide theorem assumptions!
3. **Mandatory Full-Manuscript Subtraction Pass** (`audit_subtraction_and_voice`):
   - Pair every added explanation with compensatory subtraction (move secondary corollaries to appendix, cut duplicate rate summaries across Abstract/Table/Intro/Conclusion to ONE canonical home).
   - Eliminate unbacked evaluative adverbs (`Surprisingly,`, `Remarkably,`, `Crucially,`) and title-duplicate rhetorical questions.
   - Verify Q1→Q4 primitive persistence ($\ge 30\%$) and escalation ratio ($\ge 1.40$).

---

## 2. Verification, 4-Version Ablation & Bilingual Web Studio

1. **Isolated Gate 3 & Air-Gapped Blind Transfer Lab**:
   - Run independent Gate 3 scoring (`paperstudio packet --stage score` -> `ingest-scores`) with hard `scientific_fidelity_pass` veto bound to materialized fingerprint `H_C`.
   - Run **Air-Gapped Bidirectional Blind Review & Comprehension Audit** (`paperstudio blind create-bidirectional` + `score-bidirectional`, or 4-version ablation `A_original` vs `B_surface_only` vs `C_structure_only` vs `D_full_360_v9` via `score_four_version_ablation`), testing **90-second Page-1 paradox recall, closed-book timeline reconstruction, parameter generalization, and boundary retention** — using dual harnesses (Codex + Antigravity) when `--harnesses 2` is requested, or fresh isolated subagents in single-harness mode.
2. **Bilingual (`EN / 中文`) Web Studio v9.0**:
   - `paperstudio studio ./paper.paperproject` serves 1:1 synchronized Dual-PDF visual diffing, Gate 1 Tournament prototypes, Isolated Discovery Workbench (`PROPOSED_NOT_MEASURED`), and the **v9.0 360° Semantic & Symbol Audit Panel** (`/api/projects/{id}/v9-audit`).
3. **Verified vs. Draft Export**:
   - `paperstudio export ./paper.paperproject ./exported --compile --export-kind verified` fails closed unless hard Guard, Coherence, Gate 3 Fidelity, and Materialized Compilation checks pass on `H_C`.

---

## 3. Quick CLI Reference (v9.0)

```bash
# Environment, compiler & 179-paper 3-layer knowledge base check
paperstudio doctor

# View v9.0 179-paper 3-layer constitution stratified by research track
paperstudio standard --v9 --type theory
paperstudio standard --v9 --type architecture_mechanism --json

# Open + verify citations + compile baseline PDF
paperstudio open ./main.tex --project ./paper.paperproject
paperstudio citations ./paper.paperproject --online
paperstudio compile-pdf ./paper.paperproject --mode preview

# Layer 0 Baseline Defect Audit + Layer 2/5 Semantic Flow & Subtraction Pass
paperstudio v9-audit ./paper.paperproject --track theory --mode preview

# Full Native-Host Workflow (Stages 1-4)
paperstudio v8-archaeology ./paper.paperproject --out ./arch_packet.json
paperstudio v8-tournament ./paper.paperproject --archaeology ./arch_packet.json --out ./tourney_packet.json
paperstudio ingest-plan ./paper.paperproject ./diagnosis_plan.json
paperstudio approve ./paper.paperproject --all
paperstudio ingest-proposals ./paper.paperproject ./proposals.json
paperstudio v8-materialize ./paper.paperproject --mode preview --compile-pdf
paperstudio packet ./paper.paperproject --stage score --out ./score_packet.json
paperstudio ingest-scores ./paper.paperproject ./per_edit_scores.json
paperstudio batch-decide ./paper.paperproject --accept-pass
paperstudio v9-audit ./paper.paperproject --track theory --mode accepted

# Air-Gapped Bidirectional Blind Evaluation & Verified Export
paperstudio blind create-bidirectional ./orig.tex ./revised.tex --out ./blind_pkg
paperstudio blind score-bidirectional ./blind_pkg/private/blind_key.json ./judgments.json
paperstudio bundle ./paper.paperproject --kind review --out ./review_bundle.zip
paperstudio export ./paper.paperproject ./exported_paper --compile --export-kind verified
paperstudio studio ./paper.paperproject
```
