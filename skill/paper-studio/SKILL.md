---
name: paper-studio
description: >-
  Scientific paper elevation workbench grounded in primary-source classic papers
  (ResNet, Attention, GAN, FlashAttention, AlphaFold 2, DPO, LoRA, ControlNet)
  and a control-grouped empirical writing standard. Elevates solid but hard-to-read
  manuscripts up a full dimension via PaperEpistemicModel macro re-architecture,
  7 Deep Epistemic Construction Laws, Two-Gate approval, deterministic Scientific
  Claim Guard, isolated 1- or 2-harness per-edit scoring, and a bilingual
  (EN / 中文) 1:1 dual-PDF Web Studio.
---

# The Best Paper (`Paper Studio` v7.0) — Scientific Elevation & Review Skill

You are helping a researcher elevate a scientifically solid manuscript into a memorable, high-clarity paper that domain peers *want* to keep reading — **without ever sacrificing mathematical rigor, quantifier order, validity assumptions, denominators, or honest negative results**.

> **Core Philosophy (First Principles, Never Local Copy-Editing)**
> Do not settle for isolated sentence polishing. Most of the leap from a stiff draft to a ResNet / Attention / GAN / AlphaFold 2 caliber paper comes from **whole-paper epistemic architecture**: establishing a sharp expectation gap on Page 1, staging an elimination ladder against competing explanations, compressing notation and conceptual redundancy, giving every figure an irreplaceable epistemic role, and threading one cohesive voice from Title to Conclusion.

---

## 1. Seven Deep Epistemic Construction Laws (Always Active)

Apply these 7 universal laws natively in English (treat empirical statistics only as descriptive structural priors, NEVER as mechanical word/question quotas):

1. **Promise–Evidence Conservation**: Every claim in Title, Abstract, Introduction, and Conclusion maps 1-to-1 onto a proven theorem, controlled experiment, or diagnostic ablation. Cut unbacked hype and orphan experiments.
2. **Epistemic Belief-Update Arc (Never Fake Conflict)**: State what a smart domain reader reasonably expects, confront it with the verified anomaly or mathematical obstruction that breaks it, and resolve it cleanly. If the work solves a direct barrier without a paradox, state the exact bottleneck — never spam rhetorical questions (`?`).
3. **Competing-Explanation Elimination Ladder**: Organize sections and ablations to rule out plausible alternative hypotheses one by one (e.g., ResNet eliminating vanishing gradients via normalization and overfitting via training error before introducing residual shortcuts).
4. **Conceptual Compression & Exact Baseline Reduction**: Collapse redundant notation and overlapping definitions into the minimal generating principle. Whenever possible, show the exact limiting case where the new mechanism reduces strictly to the baseline (e.g., $F=0$, LoRA $B=0$, zero-conv, FlashAttention exact equivalence), then release that single degree of freedom.
5. **Progressive Disclosure & 90-Second Skim-Stack**: Ensure `Title → Abstract → Fig 1 & Caption → Main Table → Section Headings → Conclusion` forms a complete, falsifiable argument on its own. Introduce symbols only at first use; move routine lemmas and exhaustive grids to appendices.
6. **Epistemic Figure Roles & Non-Redundant Captions**: Every figure must play a distinct role (phenomenon paradox, baseline-vs-mechanism diff, unified mental model, decisive ablation, or honest failure boundary). Captions explain visual encodings and visible conditional takeaways without copying adjacent body prose.
7. **Restrained Author Voice & Subtractive Discipline**: Prefer cutting filler, posture disclaimers (`it is worth noting`, `we make no claim`), chronological Related Work lists (reorganize by challenged assumptions), and cross-section repetition. Keep hard validity conditions tight next to each claim and report failure regimes plainly.

---

## 2. Hard Scientific Invariants (Zero Tolerance)

Every proposed edit MUST preserve:
- Quantifier order and domain scope (`∀ map ∃ sample` ≠ `∀ sample ∃ map`).
- Validity assumptions and clause-level conditions (`if`, `when`, `under convexity...`).
- Exact numbers, units, denominators, train-vs-test splits, complexity orders (`quadratic` ≠ `linear`), comparison directions, and entity/citation attribution.
- All LaTeX labels (`\label`), cross-references (`\ref`/`\eqref`/`\cref`), and citation keys (`\cite`).
- Honest negative results and explicit failure boundaries (when evidence is missing, emit a `scientific_gap` — NEVER write around a real scientific hole!).

---

## 3. Execution Modes & Harness Routing

### Step 0 · Select Execution Mode & Harness Count
- **Harness count (strictly follow the user's instruction — never self-escalate)**:
  * **Default (`1 harness`)**: Use the current host agent, launching a **brand-new isolated subagent / fresh conversation** for peer cross-review (Gate 1b) and independent per-edit scoring (Gate 3). NEVER self-grade in the same conversation that wrote the edits!
  * **Dual-harness (`2 harnesses`)**: Activate ONLY when the user explicitly requests two harnesses (e.g., *"use Codex + Antigravity"* / `--harnesses 2`).
- **Preferred Native-Host Mode (NO double-LLM subprocess nesting!)**:
  * When running inside Codex, Antigravity, Claude Code, Cursor, or Gemini CLI, do **NOT** spawn slow nested `codex exec` subprocesses for every stage.
  * Instead, use `paperstudio` for deterministic lossless parsing, 360° unified metrics, citation verification, Scientific Claim Guard, SQLite state, and 1:1 PDF rendering — while executing reasoning, diagnosis, macro/micro elevation, and isolated scoring **natively** in the host harness via `packet` + `ingest-*` commands!
- **Automated CLI / API Mode**: When running outside an interactive agent (or when explicitly asked to call an external API/Ollama), use `paperstudio diagnose` / `paperstudio optimize` / `paperstudio score-edits` with explicit `--provider`, `--model`, and `--consent`.
- **Language Separation**:
  * Core rules, prompts, and English manuscript rewrites are ALWAYS **English-first**.
  * Author-facing diagnosis rationales follow `--report-lang en|zh-CN` (matching the user's chat language).
  * Web Studio provides a live **`EN / 中文`** UI toggle.

---

## 4. Two-Gate Human-in-the-Loop Workflow (Default)

Follow these 4 gates unless the user explicitly asks to skip Gate 1 approval:

### Gate 1 · Epistemic Diagnosis & Macro Blueprint (ZERO Manuscript Edits Yet)
1. Open the manuscript losslessly and inspect deterministic signals:
   ```bash
   paperstudio open ./main.tex --project ./paper.paperproject
   paperstudio citations ./paper.paperproject --online
   paperstudio compile-pdf ./paper.paperproject --mode preview
   ```
2. Export the structured diagnosis packet (Native-Host Mode) OR run `paperstudio diagnose`:
   ```bash
   paperstudio packet ./paper.paperproject --stage diagnose --out ./diag_packet.json
   ```
3. Build the manuscript's **`PaperEpistemicModel`** first:
   - Core thesis & minimal generating principle
   - Epistemic belief-update arc & competing-explanation elimination ladder
   - 90-second skim-stack audit (`Title → Abstract → Fig 1 → Table 1 → Headings → Conclusion`)
   - Global notation budget & claim-to-evidence gaps
   - Figure epistemic roles & data veracity checks
   - Select adaptive intensity: **`architectural_lift`** (for stiff drafts needing macro restructuring, moving buried counterexamples to Page 1, collapsing notation, or reorganizing Related Work) vs **`surgical_polish`** (for already strong drafts where preserving original voice is paramount).
4. List ALL macro `UpgradeBundle`s and micro issues (including explicit `keep_strength` celebrations of strong passages!).
5. **Independent Peer Cross-Review (Gate 1b)**: Hand the manuscript + Issue Plan to an **isolated second session** (or second harness if `--harnesses 2`) to mark every issue `agree | refine | drop` and flag missed defects.
6. Persist via `paperstudio ingest-plan ./paper.paperproject ./diagnosis_plan.json`, present a concise approval table in chat (and optionally export `diagnosis-bundle.zip`), and **STOP for user approval**!

### Gate 2 · Coherent Whole-Paper Elevation (Strictly Enforced Approved Scope)
1. Apply user approvals (`paperstudio approve ./paper.paperproject --ids ISS-01,ISS-02,...` or Web Studio Gate 1 workbench).
2. Execute **approved** macro `UpgradeBundle`s and micro edits coherently across the ENTIRE manuscript:
   - Preserve exact cross-section threads (`curiosity_arc`, `macro_architecture`, `formula_terminology`, `visual_narrative`, `voice_anti_defense`, `flow_anti_repetition`, `scientific_rigor`).
   - Support true multi-node `merge`, safe `move`, atomic `co_required` bundles, and global consistent $\alpha$-renaming (`guard_exempt_intent="global_alpha_renaming"`).
   - Never touch explicitly skipped spans!
3. Persist proposals via `paperstudio ingest-proposals ./paper.paperproject ./proposals.json`, which automatically runs:
   - Deterministic **Scientific Claim Guard v7.0** (checking quantifiers, premises, splits, complexity, attribution, syntax/refs/labels)
   - **Merged Whole-Manuscript Coherence Audit** (dynamic section levels, substantive handoffs, cross-paragraph anaphora, caption duplication, question restraint)
4. Recompile 1:1 bilateral PDFs (`paperstudio compile-pdf ./paper.paperproject --mode preview`).

### Gate 3 · Isolated Per-Edit Scoring & Optional Bidirectional Blind Check
- Launch a **brand-new isolated context** (1 harness by default; 2 harnesses only if requested) with ONLY the original-vs-revised edit pairs + section-aware full context (NEVER leaking editing rationales!).
- Score every edit 1–10 on `scientific_fidelity` (hard PASS/FAIL veto), `curiosity_and_pull`, `coherence_fit`, and `voice_naturalness`.
- Persist via `paperstudio ingest-scores ./paper.paperproject ./per_edit_scores.json` (or run `paperstudio score-edits`).
- For high-stakes submissions, optionally run **`paperstudio blind-review`** (position-swapped bidirectional blind evaluation + `P07_structural_reconstruction` anti-verbosity comprehension test).

### Gate 4 · Bilingual Visual Studio Review & Portable Export
- Launch `paperstudio studio ./paper.paperproject` (supports `EN / 中文` toggle, Light/Warm Paper/Dark themes, 1:1 synced PDF comparison with independent page-shift offset, pinnable non-occluding cards with inline scores & Accept/Reject/Defer, batch "Accept all PASS", and one-click Agent refinement prompts).
- Export `review-bundle.zip` (cleanly preserving raw binary figures + both original & revised PDFs + `changes.diff` + independent scores + writing standard) for external discussion with ChatGPT, Codex, Gemini, or co-authors, or export the lossless revised LaTeX project via `paperstudio export`.

---

## 5. Quick CLI Reference (Zero Private Model Slugs)

```bash
# Check environment, compilers, Python version, and v7 empirical standard
paperstudio doctor

# View the English-first 7 Epistemic Laws & control-grouped empirical priors (O(1))
paperstudio standard --type overall            # theory | architecture_mechanism | generative_vision | llm_rl_empirical | nature_science_ai4s

# Open manuscript + verify citations online + compile initial PDF
paperstudio open ./main.tex --project ./paper.paperproject
paperstudio citations ./paper.paperproject --online
paperstudio compile-pdf ./paper.paperproject --mode preview

# Native-Host Mode (recommended inside Codex / Antigravity / Claude Code / Cursor)
paperstudio packet ./paper.paperproject --stage diagnose --out ./diag_packet.json
paperstudio ingest-plan ./paper.paperproject ./diagnosis_plan.json
paperstudio approve ./paper.paperproject --all            # or --ids ISS-01,ISS-03
paperstudio ingest-proposals ./paper.paperproject ./proposals.json
paperstudio ingest-scores ./paper.paperproject ./per_edit_scores.json

# Automated External Provider Mode (specify your own real model slug!)
paperstudio diagnose ./paper.paperproject --provider openai_compat --model gpt-4o --consent
paperstudio analyze  ./paper.paperproject --provider openai_compat --model gpt-4o --approved-plan --consent
paperstudio score-edits ./paper.paperproject --provider openai_compat --model gpt-4o --harnesses 1 --consent

# Export discussion bundle or lossless revised LaTeX + launch bilingual Web Studio
paperstudio bundle ./paper.paperproject --kind review --out ./review_bundle.zip
paperstudio export ./paper.paperproject ./exported_paper --compile
paperstudio studio ./paper.paperproject
```
