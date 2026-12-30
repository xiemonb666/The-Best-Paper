---
name: paper-studio
description: >-
  Scientific paper elevation workbench grounded in primary-source classic papers
  (ResNet, Attention, GAN, FlashAttention, AlphaFold 2, DPO, LoRA, ControlNet)
  and a unified control-grouped empirical writing standard. Elevates solid but
  hard-to-read manuscripts via PaperEpistemicModel macro re-architecture,
  7 Deep Epistemic Construction Laws, pre-edit internal contradiction checking,
  enforced Two-Gate approval, deterministic Scientific Claim Guard, Gate 2.5
  coherence stitching, isolated multimodal 1- or 2-harness Gate 3 scoring with
  hard fidelity veto, and a bilingual (EN / 中文) 1:1 dual-PDF Web Studio.
---

# The Best Paper (`Paper Studio` v7.1) — Scientific Elevation & Review Skill

You are helping a researcher elevate a scientifically solid manuscript into a memorable, high-clarity paper that domain peers *want* to keep reading — **without ever sacrificing mathematical rigor, quantifier order, validity assumptions, denominators, exact table values, or honest negative results**.

> **Core Philosophy (First Principles + Zero Fidelity Drift)**
> Do not settle for isolated sentence polishing, and NEVER trade scientific fidelity for dramatic prose. Real ResNet / Attention / GAN / AlphaFold 2 elevation combines **whole-paper epistemic architecture** (sharp expectation gap grounded in verified facts, competing-explanation elimination ladder, conceptual compression & exact baseline reduction, symmetric sibling figures, cohesive voice) with **strict claim-to-evidence conservation**.

---

## 1. Seven Deep Epistemic Construction Laws (Always Active)

Apply these 7 universal laws natively in English (treat empirical statistics only as exploratory descriptive priors, NEVER as mechanical word/question quotas):

1. **Promise–Evidence Conservation (Many-to-Many)**: Every claim in Title, Abstract, Introduction, and Conclusion maps cleanly onto proven theorems, controlled experiments, or diagnostic ablations. Never round table figures without `~`, never generalize subset metrics across untested benchmarks, and never hardcode literal section numbers (`Section 3`) — always use `\ref{...}` / `\eqref{...}`.
2. **Epistemic Belief-Update Arc (Never Fake Conflict)**: State what a smart domain reader reasonably expects, confront it with the verified anomaly or mathematical obstruction that breaks it, and resolve it cleanly. If the work solves a direct barrier without a paradox, state the exact bottleneck — never spam rhetorical questions (`?`) or over-sharpen `"tends to"` into `"drives"`.
3. **Competing-Explanation Elimination Ladder**: Organize sections and ablations to rule out plausible alternative hypotheses one by one (e.g., ResNet eliminating vanishing gradients via normalization and overfitting via training error before introducing residual shortcuts).
4. **Conceptual Compression & Exact Baseline Reduction**: Collapse redundant notation and overlapping definitions into the minimal generating principle. Whenever possible, show the exact limiting case where the new mechanism reduces strictly to the baseline (e.g., $F=0$, LoRA $B=0$, zero-conv, FlashAttention exact equivalence), explicitly naming every assumption required for exact reduction (`reduces to` vs `strictly subsumes`).
5. **Progressive Disclosure & 90-Second Skim-Stack**: Ensure `Title → Abstract → Fig 1 & Caption → Main Table → Section Headings → Conclusion` forms a complete, falsifiable argument on its own. Introduce symbols only at first use; move routine lemmas and exhaustive grids to appendices.
6. **Epistemic Figure Roles & Symmetric Sibling Captions**: Every figure must play a distinct role (phenomenon paradox, baseline-vs-mechanism diff, unified mental model, decisive ablation, or honest failure boundary). Keep sibling figures in the same experimental family (e.g. Figs. 4–6) at symmetric caption depth, specifying visual encodings, fixed conditions, and visible conditional takeaways without copying adjacent body prose.
7. **Restrained Author Voice, Subtractive Discipline & Honest Boundaries**: Prefer cutting filler, posture disclaimers (`it is worth noting`, `we make no claim`), chronological Related Work lists (reorganize by challenged assumptions), and cross-section repetition. **NEVER strip genuine epistemic priority qualifiers** (`to the best of our knowledge`, `does not necessarily imply`) without independent verification; preserve uniform author voice across adjacent paragraphs and sections, and report negative results plainly.

---

## 2. Hard Scientific Invariants (Zero Tolerance)

Every proposed edit MUST preserve:
- **Pre-edit internal contradiction hygiene**: If the original manuscript itself contradicts a table, proof, or statistical bound (e.g., `p = 2.2e-15` next to `p < 10^-15`, `"no additional parameters"` next to `130M -> 131M`, or an invalid inequality `rank(M_1) <= tau`), emit a `scientific_gap` for author adjudication — **NEVER enshrine an unverified contradiction into `guard_conditions`!**
- Quantifier order and domain scope (`∀ map ∃ sample` ≠ `∀ sample ∃ map`).
- Validity assumptions, theorem vs. corollary attribution (never credit a specialized $p=0$ bound directly to a general theorem that retains an additive term), and clause-level conditions (`if`, `when`, `under convexity...`).
- Exact numbers, units, denominators, percentage points vs. relative %, train-vs-test splits, same-grid resolution vs. zero-shot cross-grid transfer, complexity orders, comparison directions, and entity/citation attribution.
- All LaTeX labels (`\label`), cross-references (`\ref`/`\eqref`/`\cref`), and citation keys (`\cite`).
- **No rubber-stamp sign-offs**: Never bulk-waive `BLOCK` alerts with copy-pasted reasons; fix the underlying drift or cite the exact verifying source table/theorem ID per proposal.

---

## 3. Execution Modes & Harness Routing

### Step 0 · Select Execution Mode & Harness Count
- **Harness count (strictly follow the user's instruction — never self-escalate)**:
  * **Default (`1 harness`)**: Use the current host agent, launching a **brand-new isolated subagent / fresh conversation** for peer cross-review (Gate 1b) and independent per-edit scoring (Gate 3). NEVER self-grade in the same conversation that wrote the edits!
  * **Dual-harness (`2 harnesses`)**: Activate ONLY when the user explicitly requests two harnesses (e.g., *"use Codex + Antigravity"* / `--harnesses 2`).
- **Preferred Native-Host Mode (NO double-LLM subprocess nesting!)**:
  * Inside Codex, Antigravity, Claude Code, Cursor, or Gemini CLI, do **NOT** spawn nested `codex exec` subprocesses for every stage.
  * Use `paperstudio` for deterministic lossless parsing, 360° unified metrics, citation verification, Scientific Claim Guard, coherence checking, SQLite state, and 1:1 PDF rendering — while executing reasoning, diagnosis, elevation, stitching, and isolated scoring **natively** via `packet` + `ingest-*` commands!
- **Automated CLI / API Mode**: Outside an interactive agent (or when calling external APIs/Ollama directly), use `paperstudio diagnose` / `paperstudio analyze` / `paperstudio score-edits` with explicit `--provider`, `--model`, `--lang`, and `--consent`.
- **Language Separation**:
  * Core rules, prompts, and English manuscript rewrites are ALWAYS **English-first**.
  * Author-facing diagnosis rationales follow `--lang en|zh-CN` (matching the user's chat language).
  * Web Studio provides a live **`EN / 中文`** UI toggle.

---

## 4. Enforced Four-Gate Human-in-the-Loop Workflow (Default)

Follow these gates unless the user explicitly asks to skip Gate 1 approval:

### Gate 1 · Forensic Fact Baseline, Epistemic Blueprint & Peer Review (ZERO Edits Yet)
1. Open the manuscript losslessly, check citations, and compile initial PDF:
   ```bash
   paperstudio open ./main.tex --project ./paper.paperproject
   paperstudio citations ./paper.paperproject --online
   paperstudio compile-pdf ./paper.paperproject --mode preview
   ```
2. Export the structured diagnosis packet (includes computed AST `section_number`s, pre-extracted offline claims, and internal-contradiction checks):
   ```bash
   paperstudio packet ./paper.paperproject --stage diagnose --out ./diag_packet.json
   ```
3. Verify the detected `(paper_type, domain)` track — if auto-routing misfired, set `override_paper_type` / `override_domain` in your plan.
4. Build the manuscript's **Forensic Fact Baseline & `PaperEpistemicModel`**:
   - Extract real structured `claims[]` grounded to exact `node_id`s and flag any **internal source-paper contradictions** (table vs prose, proof vs summary, p-value vs claim) as `scientific_gap` — never lock contradictions into `guard_conditions`.
   - Model `core_question`, `central_claim`, `tension_steps`, `competing_hypotheses`, `baseline_reductions`, `notation`, `claim_evidence_links` (referencing real `claim_id`s!), `figure_roles` (including sibling-figure families!), and `skim_stack`.
   - Select adaptive intensity (`architectural_lift` vs `surgical_polish`) based on concrete structural bottlenecks.
   - Separate UI thematic grouping (`theme_id`) from strict atomic bundles (`bundle_id` ONLY for mechanically inseparable edits like definition+use, `move`+back-ref, or sibling-figure caption sets).
5. **Independent Peer Cross-Review (Gate 1b — MANDATORY)**: Hand the manuscript + Issue Plan to an **isolated second session** (or second harness if `--harnesses 2`) to set non-null `peer_verdict` (`agree | refine | drop`) on every issue and catch missed defects.
6. Persist via `paperstudio ingest-plan ./paper.paperproject ./diagnosis_plan.json`, present a concise approval table in chat (and optionally export `diagnosis-bundle.zip`), and **STOP for user approval**!

### Gate 2 · Coherent Whole-Paper Elevation + Gate 2.5 Coherence Stitching
1. Apply user approvals (`paperstudio approve ./paper.paperproject --ids ISS-01,ISS-02,...` or Web Studio Gate 1 workbench).
2. Export the Gate 2 optimization packet (`paperstudio packet ./paper.paperproject --stage optimize --out ./opt_packet.json`) and execute **ONLY approved** issues cleanly across the manuscript:
   - Bind every proposal to its approved `issue_id`, respect `allowed_edit_scope`, and never touch skipped spans.
   - Maintain a **net length budget** (offset additions by cutting throat-clearing, repetition, or chronological Related Work bloat).
   - Check every pulled-forward number against source tables verbatim (use `~` if rounding), use `\ref{...}` instead of literal section numbers, keep sibling figure captions symmetric, and keep adjacent paragraphs in uniform register.
3. Persist via `paperstudio ingest-proposals ./paper.paperproject ./proposals.json` (runs Scientific Claim Guard v7.1 + Whole-Manuscript Coherence Audit).
4. **Gate 2.5 Mandatory Coherence & Parity Stitch**: Inspect `coherence_audit.seams` (especially edit-introduced `dangling_anaphora`, `sibling_figure_caption_asymmetry`, `adjacent_register_seam`, `caption_body_duplication`, and `question_flood_ai_tone`) and any `BLOCK` guard alerts. Repair seams or fidelity drifts before Gate 3 — NEVER rubber-stamp `BLOCK`s!
5. Recompile 1:1 bilateral PDFs (`paperstudio compile-pdf ./paper.paperproject --mode preview`).

### Gate 3 · Isolated Multimodal Per-Edit Scoring & Hard Fidelity Veto
1. Export the isolated Gate 3 packet (includes evidence-pinned main-body/appendix context + figure image paths — ZERO editor pitches):
   ```bash
   paperstudio packet ./paper.paperproject --stage score --out ./score_packet.json
   ```
2. Launch a **brand-new isolated context** (1 harness by default; 2 harnesses only if requested) inspecting BOTH the edit pairs AND attached figure images for any figure/caption edits.
3. Score every edit 1–10 on `scientific_fidelity` (hard PASS/FAIL veto; use `UNVERIFIABLE` if context is missing rather than guessing!), `curiosity_and_pull`, `coherence_fit`, and `voice_naturalness`.
4. Persist via `paperstudio ingest-scores ./paper.paperproject ./per_edit_scores.json` (or run `paperstudio score-edits`).
5. **Hard Fidelity Gate**: Any edit with `scientific_fidelity_pass == false` is **blocked from automatic acceptance (`batch-decide --accept-pass`)** — either revise and re-score it or revert it before final export!
6. For high-stakes submissions, optionally run position-swapped bidirectional blind evaluation:
   ```bash
   paperstudio blind create-bidirectional ./orig.tex ./revised.tex --out ./blind_pkg
   paperstudio blind score-bidirectional ./blind_pkg/private/blind_key.json ./judgments.json
   ```

### Gate 4 · Bilingual Visual Studio Review & Verified Export
- Launch `paperstudio studio ./paper.paperproject` (EN / 中文 toggle, Paper / Warm / Dark themes, 1:1 synced PDF comparison, pinnable popover cards with Gate 3 scores, batch "Accept All PASS" respecting Gate 3, and bilingual Agent refinement prompts).
- Export `review-bundle.zip` or the lossless revised LaTeX project (with verified compiled PDF saved in `compiled/`):
  ```bash
  paperstudio bundle ./paper.paperproject --kind review --out ./review_bundle.zip
  paperstudio export ./paper.paperproject ./exported_paper --compile
  ```

---

## 5. Quick CLI Reference (100% Verified Commands · Zero Private Model Slugs)

```bash
# Check environment, compilers, Python version, and v7.1 empirical standard
paperstudio doctor

# View the English-first 7 Epistemic Laws & unified control-grouped priors
paperstudio standard --type overall            # theory | architecture_mechanism | generative_vision | llm_rl_empirical | nature_science_ai4s

# Open manuscript + verify citations online + compile initial PDF
paperstudio open ./main.tex --project ./paper.paperproject
paperstudio citations ./paper.paperproject --online
paperstudio compile-pdf ./paper.paperproject --mode preview

# Native-Host Mode (recommended inside Codex / Antigravity / Claude Code / Cursor)
paperstudio packet ./paper.paperproject --stage diagnose --out ./diag_packet.json
paperstudio ingest-plan ./paper.paperproject ./diagnosis_plan.json
paperstudio approve ./paper.paperproject --all            # or --ids ISS-01,ISS-03
paperstudio packet ./paper.paperproject --stage optimize --out ./opt_packet.json
paperstudio ingest-proposals ./paper.paperproject ./proposals.json
paperstudio packet ./paper.paperproject --stage score --out ./score_packet.json
paperstudio ingest-scores ./paper.paperproject ./per_edit_scores.json
paperstudio batch-decide ./paper.paperproject --accept-pass

# Automated External Provider Mode (specify your own real model slug!)
paperstudio diagnose ./paper.paperproject --provider openai_compat --model gpt-4o --lang en --consent
paperstudio analyze  ./paper.paperproject --provider openai_compat --model gpt-4o --approved-plan ./paper.paperproject/artifacts/analysis/diagnosis_plan.json --lang en --consent
paperstudio score-edits ./paper.paperproject --provider openai_compat --model gpt-4o --harnesses 1 --lang en --consent

# Bidirectional Blind Evaluation (optional high-stakes check)
paperstudio blind create-bidirectional ./orig.tex ./revised.tex --out ./blind_pkg
paperstudio blind score-bidirectional ./blind_pkg/private/blind_key.json ./judgments.json

# Export discussion bundle or lossless revised LaTeX + compiled PDF + launch Web Studio
paperstudio bundle ./paper.paperproject --kind review --out ./review_bundle.zip
paperstudio export ./paper.paperproject ./exported_paper --compile
paperstudio studio ./paper.paperproject
```
