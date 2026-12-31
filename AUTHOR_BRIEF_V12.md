# Paper Studio v12.0 — One-Page Author Brief

> **Evidence Boundary (Strict Anti-Goodhart Governance):**
> - **Engineering & Mechanical Forensics:** `PASS` (verified across `1,493` Python tests, `26` Vitest UI tests, `ruff 0`, and independent Codex red-team re-verification).
> - **Held-Out & Blind Model Simulation:** `INTERNAL_SIMULATION_ONLY` (shared-environment logical separation; composite total-score auto-pass and *"reads more like classic -> accept"* are **permanently banned**).
> - **Real Human Reading Effect:** **`HUMAN_UNVERIFIED`（真人效果待验证）** — Paper Studio NEVER fabricates human reader feedback. Use the offline author-hosted blind-reading kit to collect reader judgments. Model simulations cannot establish human performance.

---

## 1. What Genuinely Improved
- **Heterogeneous PDF Forensics (`paperstudio/forensics/`):** Reproduced and closed the dual-extractor Type-1 `/ToUnicode null` & indented-`dup` silent math erasure (`CMEX10` `∫ -> R/Z`, `∑ -> P/X` under pixel-identical renders), M1 full-page ghost Form XObjects, E07 invisible mode-3 (`3 Tr`) text, garbage non-CMap `/ToUnicode` streams, and References-swallowing-Appendix errors (14 swallowed appendices recovered across the 179-paper corpus, including AlphaEdit `A02`).
- **True Embedded Geometry & Full-Document Continuity (`paperstudio/layout/`):** Audits final embedded PDF sizes (clip-aware legend overflow, table median **and** severe min-font drops, cross-figure color-polarity conflicts, strict `+1` full-document line numbers `000–2529`, and column-aware reading breaks).
- **Synthetic example for checking an edit**. Represent unit jobs as vertices of a finite simple graph. A conflict edge forbids its endpoints from sharing a time slot. If the maximum degree is *d*, greedy assignment uses at most *d + 1* slots. Each earlier neighbor forbids at most one slot, so at least one of the first *d + 1* slots remains available. Replacing "at most" with "exactly" fails on a star with five leaves, which needs just two slots.
- **Adversarial Red-Team Hardening:** Independent fresh-session Codex audit uncovered **17 concrete bypasses/weaknesses (`E01–E17`)** across channels, isolation, blind-kit HTML, CMap validation, inequality reversal, A/A invariance, and layout checks; **all 17 are fixed and locked by regression tests** in `tests/test_v12_redteam_hardening.py`.

## 2. Where a rewrite can fail

A four-job path A-B-C-D provides a synthetic counterexample to an optimality claim. Processing A, D, B, C uses three slots. Processing A, B, C, D uses two. The example tests whether a revision distinguishes a guaranteed upper bound from the smallest feasible schedule. It supplies no evidence about human reading outcomes.

## 3. What authors should preserve

Keep the conflict definition, the unit-duration assumption, the quantifier over processing orders and the proof that counts forbidden slots. A chart comparing orders should label both vertex sequences. If the original explains the distinction more clearly, keep it.

Authors retain control of all disclosures. The marker `[AI-DISCLOSURE-PENDING]` remains locked until the author provides the disclosure.

## 4. Suspended Legacy Corpus Laws & Statistical Caveats
- **Suspended from `semantic_symbol_laws_v9.json`:** `math_symbols_1k` (track IQRs, classical vs. control medians `19.11 vs 16.83`, theory `44.15`) and affected punctuation densities per 1k words. Audit of all **179 unique works (180 PDFs, 4,602 main pages)** proved **97** lack Type-1 math `/ToUnicode` and **53** have font-encoding-verified operator misreads injecting **490+ fake words**.
- **Decontaminated Replacement & Selection-Bias Transparency (`corpus_v12_deconfounded_stats.json`):** Re-measured with 2,000-draw percentile bootstrap CIs stratified by `venue × track × year_bucket` (`n=179` full; `n=69` strictly trusted math-CMap subset). **Caveat:** `27/51` strata lack trusted samples and `11/18` highest-math-font works are excluded, so literature medians are **Layer 2 descriptive observations only**, never rigid writing rules (and project page envelopes like 50p remain strictly **Layer 3 Author Choices**).

## 5. A transfer check for a new reader

Give readers a clique and a star of the same maximum degree. Ask which graph forces every job into its own slot and why. Then ask whether the schedule with fewer slots uses less energy. A defensible answer requires an energy model, which the slot bound does not provide.

## 6. Suggested review procedure

1. Inspect the original and each revision in clean reading mode. Check that equations, figure labels and links agree with the source.
2. Assign versions under neutral labels and vary the presentation order. Record the reader's choice and reasoning before revealing the answer.
3. Keep measured results separate from unanswered questions. Treat an unchanged original as an eligible outcome. Only the authors can complete `[AI-DISCLOSURE-PENDING]` before submission.
