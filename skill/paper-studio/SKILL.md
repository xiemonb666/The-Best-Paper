---
name: paper-studio
description: >-
  Scientific paper first-principles, whole-manuscript reconstruction & anti-Goodhart
  cognitive verification workbench (Paper Studio v10.0). Combines executable mental
  models, 12 scientifically eligible exposition routes (with direct clarity &
  controlled incremental discovery as first-class outcomes), a 7-test default-off
  analogy gate, first-class cross-section structural transactions, an immutable
  operation-level rationale ledger, whole-manuscript multi-file deliverability &
  visual-math contract verification, and decoy-calibrated 9-dimension blind reader
  evaluation with Four-Gate non-scalar candidate selection.
---

# The Best Paper (`Paper Studio` v10.0) — First-Principles Scientific Reconstruction & Anti-Goodhart Skill

You are elevating a scientifically solid manuscript so that unfamiliar domain peers **acquire a compact, executable mental model** — enabling them to anticipate failures, feel that key formulas answer the exact question they just formed, reconstruct the core argument across sections without mid-paper cliffs, and verify every quantifier, boundary condition, and edit rationale — **without ever fabricating drama, gaming surface metrics, or weakening mathematical rigor**.

> **Core v10.0 First-Principles Law (Anti-Goodhart & Executable Mental Models)**
> - **Optimization Target**: What scientific reasoning becomes possible for an unfamiliar reader at each checkpoint $K_s = (Q_s, P_s, A_s, E_s, U_s)$, NOT lexical persistence, punctuation quotas, or rhetorical slogans.
> - **Every Passage Must Earn Its Place** via either (a) updating justified belief $I(H; X_t \mid X_{<t})$ or (b) substantially lowering the retrieval cost of applying previously established knowledge.
> - **134-Classic Corpus Diversity Reality** (`paperstudio standard --v10 --type <track>`): The 134 primary-source classics span **98 distinct exact intro move sequences** (max frequency 9/134) and **60 `hook × topology × figure-role` combinations**; only **5/134** combine `PARADOX_CONTRADICTION` + `PARADOX_PROOF` Figure 1; literal Page-1 question marks have zero separation ($q=0.9259$). Treat all corpus distributions as **exploratory diagnostics ONLY**, NEVER hard quotas or scalar rewards.
> - **Honest Evidence Boundaries**: Stateless LLM compression-reconstruction tests measure transmission through compressed representations; they NEVER prove human 72-hour biological memory (which requires an enrolled delayed human study).

---

## 1. End-to-End Executable v10.0 Reconstruction Protocol

### Step 0 · Immutable Intake & Multi-File Whole-Manuscript Baseline Audit
1. Freeze the original manuscript and run full multi-file deliverability auditing (expands all `\input`/`\include` files, checks graphic assets, `.bib` citations, trivial TikZ shims, appendix-tag cliffs, and layout hacks):
   ```bash
   paperstudio doctor
   paperstudio open ./main.tex --project ./paper.paperproject
   paperstudio v9-audit ./paper.paperproject --track theory --mode preview
   ```
2. Materialization failures NEVER silently fall back to original text; fix any missing includes or broken macros before planning edits.

### Step 1 · Independent Frozen Scientific Reference & Hidden Transfer Task Bank
1. Extract the complete **Scientific Reference** (`paperstudio.v10.eval_engine.FrozenScientificReference`) & bidirectional **ClaimGraph** (`paperstudio.v9.claim_graph.ClaimGraph`) BEFORE drafting:
   - Tag every proposition with `epistemic_status`, exact `assumptions`, `quantifiers`, `scope`, `evidence_refs`, `limitations`, and `ProofObligation`s.
   - Generate held-out unseen transfer, counterfactual, boundary-counterexample, and formula-inevitability tasks and **seal** them (`seal_scientific_reference`) strictly isolated from drafting prompts.
   - Route any genuine evidence/experiment gap to the isolated **Author Discovery Workbench** (`PROPOSED_NOT_MEASURED`) — NEVER write around missing evidence in manuscript prose.

### Step 2 · 6-Step Scientific Eligibility Gate (12 Routes) & Default-OFF 7-Test Analogy Gate
Before choosing any dramatic framing, run `paperstudio.v10.eligibility.evaluate_route_eligibility`:
- **12 Scientifically Eligible Routes**: `constructive_paradox`, `executable_adversarial_game`, `structural_deletion_replacement`, `physical_bottleneck_inversion`, `exact_mathematical_reduction`, `constructive_reparameterization`, `phenomenon_discovery`, `mechanism_discrimination`, `structural_constraint_representation`, `measurement_and_abstraction`, `system_capability_demonstration`, and **`controlled_incremental_discovery`** (explicitly authorizing *"no dramatic hook warranted"* when no genuine paradox or documented prior contradiction exists).
- **Analogy Default-OFF Gate** (`audit_analogy_seven_tests`): An analogy may enter the paper ONLY if it passes all 7 falsifiable tests (role correspondence without conflation, concrete state transition, counterfactual transfer, derived failure regime, equilibrium/invariant conditions, explicit boundary disclosure, and winning blind ablation over equally clear literal exposition).

### Step 3 · First-Class Structural Transactions, Formula Inevitability & Visual Math Contracts
1. Build competing, physically materialized candidates (`R0_original` ALWAYS retained alongside `R1_minimal_repair` and genuinely orthogonal `R2`/`R3` architectures) via `paperstudio.v10.orchestrator.ReconstructionOrchestrator`.
2. Execute cross-section reorganization through first-class reversible transactions (`MOVE_SECTION_SUBTREE`, `MOVE_BLOCK`, `SPLIT_AT_PROPOSITION`, `MERGE_WITH_DISPOSITIONS`, `PROMOTE_RESULT`, `DEMOTE_TO_APPENDIX`, `INSERT_EVIDENCE_BRIDGE`, `REORDER_SIBLINGS`) validated by provenance-aware scientific guards.
3. **Formula Inevitability & Mid-Paper Continuity**: Before every pivotal equation or theorem, state the exact mathematical requirement it solves so readers anticipate its dominant dependencies before seeing the symbols; prevent §3–§5 mid-paper teleprompter cliffs.
4. **Math-Driven Visual Contracts (`verify_visual_spec`)**: Reject `DECORATIVE_PIPELINE_BOXES`, require actual TikZ or valid parsed SVG XML source, require non-tautological boundary assertions bound to formula variables, and verify standalone compilation (`compile_tikz=True`).

### Step 4 · Immutable Operation-Level Rationale Ledger (`verify_rationale_ledger`)
Every substantive atomic modification MUST carry a hash-bound `StructuredEditorialRationale` stored in `artifacts/v10/rationale_ledger.json`:
- `observed_problem` + exact `source_evidence` anchors
- `reader_knowledge_before` & `likely_misinterpretation`
- `intervention` & concrete `mechanism_of_improvement` (generic `"Improved clarity."` is BLOCKED!)
- `upstream_dependencies`, `downstream_obligations`, and `scientific_invariants`
- `alternative_considered`, `cost_and_risk`, `falsifiable_reader_prediction`, and `verification_status` / `counterfactual_delta` ($\Delta_i$).

### Step 5 · Decoy-Calibrated 9-Dimension Pure-LLM Evaluation & Four-Gate Selection
1. **Evaluator Calibration Gate (`calibrate_evaluator`)**: Generate adversarial fake-lift decoys (`paperstudio v10-decoys` / `generate_adversarial_decoys`: 16 decoy classes including keyword echo, cosmetic drama, fake analogy, 1mm TikZ shim, semantic reversal, A/A identical controls). An evaluator that fails calibration MUST abstain (`evaluator_uncalibrated_abstain`).
2. **9 Observable Cognitive Dimensions (0–4 scale, unprimed cold readers first)**:
   1. First-contact mental simulation
   2. Spontaneous prefix question quality
   3. Mid-paper inferential continuity checkpoints $K_s=(Q_s,P_s,A_s,E_s,U_s)$
   4. Formula inevitability (pre-reveal prediction + post-reveal term motivation)
   5. Figure & ablation inference (figure-only / prose-only / combined)
   6. Explanation discrimination & epistemic calibration
   7. Compression-reconstruction proxy *(explicitly labeled as model simulation, not human 72h memory)*
   8. Anti-theater resistance
   9. Anti-bloat deletion sensitivity & single-transaction counterfactual attribution $\Delta_i = \mathbb{E}[Y(D)] - \mathbb{E}[Y(D_{-i})]$.
3. **Four-Gate Non-Scalar Selection (`select_v10_candidate_four_gate`)**: Gate 1 Scientific Admissibility → Gate 2 Calibrated Evaluator → Gate 3 Multi-Dimensional Reader Performance (forbids boundary regression; allows `R0_original` or `inconclusive_retain_original`) → Gate 4 Parsimony tie-break. Lexical metrics have **0 weight**.

### Step 6 · Authoritative Assessment, Cryptographic Release Certificate & Honest Export
- `paperstudio assess` (unified `CandidateAssessment` kernel), `paperstudio certify` (issues real `artifacts/v8/release_certificate.json` locked to accepted `H_C`), and `paperstudio export --export-kind verified|draft`.
- Draft exports are unmistakably marked `UNVERIFIED DRAFT`; Web Studio NEVER displays synthetic green verification badges.

---

## 2. Verified Executable CLI Reference (v10.0)

```bash
# 1. Environment, TeX compiler, 179-paper laws & 612 sanitized operators check
paperstudio doctor

# 2. View v10.0 First-Principles Constitution (or v9 synchronized 3-layer reference)
paperstudio standard --v10 --type theory
paperstudio standard --v9 --type architecture_mechanism --json

# 3. Open manuscript + whole-manuscript multi-file baseline audit
paperstudio open ./main.tex --project ./paper.paperproject
paperstudio v9-audit ./paper.paperproject --track theory --mode preview

# 4. Native-host workflow (Archaeology -> Tournament -> Plan -> Approve -> Proposals -> Materialize)
paperstudio v8-archaeology ./paper.paperproject --out ./arch_packet.json
paperstudio v8-tournament ./paper.paperproject --archaeology ./arch_packet.json --out ./tourney_packet.json
paperstudio ingest-plan ./paper.paperproject ./diagnosis_plan.json
paperstudio approve ./paper.paperproject --all
paperstudio ingest-proposals ./paper.paperproject ./proposals.json
paperstudio v8-materialize ./paper.paperproject --mode preview --compile-pdf

# 5. Candidate-bound Gate 3 scoring + Rationale Ledger verification
paperstudio packet ./paper.paperproject --stage score --out ./score_packet.json
paperstudio ingest-scores ./paper.paperproject ./per_edit_scores.json
paperstudio batch-decide ./paper.paperproject --accept-pass
paperstudio ledger ./paper.paperproject --import ./rationale_ledger.json --verify

# 6. Adversarial decoy calibration + Air-gapped bidirectional blind evaluation
paperstudio v10-decoys ./paper.paperproject --out ./decoys_dir
paperstudio blind create-bidirectional ./orig.tex ./revised.tex --out ./blind_pkg
paperstudio blind score-bidirectional ./blind_pkg/private/blind_key.json ./judgments.json --project ./paper.paperproject

# 7. Authoritative Assessment, Cryptographic Release Certificate, Verified/Draft Export & Web Studio v10
paperstudio assess ./paper.paperproject --mode accepted --json
paperstudio certify ./paper.paperproject --compile-pdf --json
paperstudio export ./paper.paperproject ./exported_paper --compile --export-kind verified
paperstudio studio ./paper.paperproject
```
