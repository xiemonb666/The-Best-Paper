# Paper Studio v12.0 — One-Page Author Brief

> **Evidence Boundary (Strict Anti-Goodhart Governance):**
> - **Engineering & Mechanical Forensics:** `PASS` (verified across `1,493` Python tests, `26` Vitest UI tests, `ruff 0`, and independent Codex red-team re-verification).
> - **Held-Out & Blind Model Simulation:** `INTERNAL_SIMULATION_ONLY` (shared-environment logical separation; composite total-score auto-pass and *"reads more like classic -> accept"* are **permanently banned**).
> - **Real Human Reading Effect:** **`HUMAN_UNVERIFIED`（真人效果待验证）** — Paper Studio NEVER fabricates human reader feedback. Use the bundled 100%-offline, zero-filename-leakage **Author-Hostable Blind-Read Kit** (`r3_human_blind_read_kit_v12_1/`) to test with real peers.

---

## 1. What Genuinely Improved
- **Heterogeneous PDF Forensics (`paperstudio/forensics/`):** Reproduced and closed the dual-extractor Type-1 `/ToUnicode null` & indented-`dup` silent math erasure (`CMEX10` `∫ -> R/Z`, `∑ -> P/X` under pixel-identical renders), M1 full-page ghost Form XObjects, E07 invisible mode-3 (`3 Tr`) text, garbage non-CMap `/ToUnicode` streams, and References-swallowing-Appendix errors (14 swallowed appendices recovered across the 179-paper corpus, including AlphaEdit `A02`).
- **True Embedded Geometry & Full-Document Continuity (`paperstudio/layout/`):** Audits final embedded PDF sizes (clip-aware legend overflow, table median **and** severe min-font drops, cross-figure color-polarity conflicts, strict `+1` full-document line numbers `000–2529`, and column-aware reading breaks).
- **R3 Mathematical & Visual Repairs (`Plan A v12.1` vs `Full_V4.pdf`):**
  - Corrected **Cor. J.3 / Eq. (J.4)** on p. 8: uniform time averaging cancels the gradient gap, **not** $R > 0$; fixed-time gap vanishes only at $t = \tfrac{1}{2}$ and $\tfrac{1 \pm \sqrt{3/5}}{2}$.
  - Tightened **Prop. J.1** (two i.i.d. copies, oriented crossings $U_1 < U_2, Y_1 > Y_2$ with expected weight $R_p/2$, divided by a **sum** of at most $m$ conditional probabilities), **Abstract** (`best measurable function`), **Table 2** (removed unused `W` alias), **Prop. G.6** (`>873.96` lower bound distinguished in information set & output constraint), and **§I.1** (without-replacement ID assignment, peak `2050` vs `734`, 95% CI `[-6.74, 5.83]×10⁻⁵` spanning zero).
  - Surgically unified **Figure 6** label colors (`0 = teal #006A79`, `1 = rust #A63D12`) to match **Figure 1**; restored visible 4-sided frames around Eqs. `(3.2)` and `(5.4)`, full `10pt` tables/bibliography, `58` deduplicated bookmarks, `388` preserved four-direction links, and `0` ghost/invisible XObject text.
- **Adversarial Red-Team Hardening:** Independent fresh-session Codex audit uncovered **17 concrete bypasses/weaknesses (`E01–E17`)** across channels, isolation, blind-kit HTML, CMap validation, inequality reversal, A/A invariance, and layout checks; **all 17 are fixed and locked by regression tests** in `tests/test_v12_redteam_hardening.py`.

## 2. What Regressed, Failed, or Remains Open
- **Explicit Failure Case (`Plan B` Exploratory Rewrite):** In both order-balanced blind cold-read simulations (`Alpha→Beta→Gamma` and `Gamma→Beta→Alpha`), **Plan B ranked `#3 / #3`** behind both **Original** and **Plan A**. Leading with undefined `(U_i, L_i)`, placing Table 3 before defining $\mathcal{W}_r/\Psi_r$, adding a defensive Page-1 caveat, and using performative headings (`"Honest negative check:"`) hurt clarity and naturalness. Plan B is retained transparently as a real negative result proving our pipeline rejects over-staged rewrites.
- **Plan A v12.0 Regressions Caught & Fixed in v12.1:** Frozen v12.0 blind simulation split **1–1** between Original (`Order 2: Original > Plan A > Plan B`) and Plan A (`Order 1: Plan A > Original > Plan B`). Both blind reviewers + Codex caught genuine regressions in v12.0 (`fig3.pdf` mode-3 invisible text, duplicate `References` heading, dropped oriented crossing & `"sum of"` in J.1, dropped `"for linear fields"` & Fig. 6 `"Independent"`). All are fixed in **`Plan A v12.1`**, which is honestly versioned as a **new revision** and does **not** retroactively claim the frozen v12.0 blind verdict.
- **Residual Layout Caution:** Official 2-column ICML floats still induce minor column-wrap breaks (e.g., p. 1 around Fig. 1); authors should inspect final camera-ready float anchors after completing `[AI-DISCLOSURE-PENDING]`.

## 3. What Should Stay Original
- **`Full_V4.pdf` Core Voice & Appendices:** Original §§2–5 prose already has disciplined, unforced mathematical rhythm (`6–8` semicolons, `~19` words/sentence), and Appendices A–J (36p) are preserved byte-for-byte losslessly.
- **Already-Well-Written Controls:** On `Soudry et al. (JMLR 2018)` (57p) and `ResNet (CVPR 2016)` (12p), Paper Studio v12 detected genuine Type-1 math CMap extraction hazards while issuing **`PRESERVE_ORIGINAL_NO_GRATUITOUS_EDITS`** (`0.0` pure hedges per 100 sentences).
- **Author Disclosures:** `[AI-DISCLOSURE-PENDING]` remains strictly locked for real human authors (`G8` fails closed by design until completed).

## 4. Suspended Legacy Corpus Laws & Statistical Caveats
- **Suspended from `semantic_symbol_laws_v9.json`:** `math_symbols_1k` (track IQRs, classical vs. control medians `19.11 vs 16.83`, theory `44.15`) and affected punctuation densities per 1k words. Audit of all **179 unique works (180 PDFs, 4,602 main pages)** proved **97** lack Type-1 math `/ToUnicode` and **53** have font-encoding-verified operator misreads injecting **490+ fake words**.
- **Decontaminated Replacement & Selection-Bias Transparency (`corpus_v12_deconfounded_stats.json`):** Re-measured with 2,000-draw percentile bootstrap CIs stratified by `venue × track × year_bucket` (`n=179` full; `n=69` strictly trusted math-CMap subset). **Caveat:** `27/51` strata lack trusted samples and `11/18` highest-math-font works are excluded, so literature medians are **Layer 2 descriptive observations only**, never rigid writing rules (and project page envelopes like 50p remain strictly **Layer 3 Author Choices**).

## 5. Strongest Decision-Transfer & Belief-Revision Check
- **Opposing Replay Pair (`S1` vs `S2`) + Gradient-Gap Trap (`S3`) + Null Slope (`S4`) + Out-of-Scope Abstain (`S5`):** Both independent blind cold readers achieved **5/5** accurate action/abstain judgments across all three arms—correctly distinguishing full replay at `5134/7` when ranks are discarded (`YES`) vs. `5902/7` when the first-rank half-bit is retained (`NO`), resisting the Eq. (J.4) cancellation trap (`NO`), rejecting statistically unsupported OLS slope-MSE claims (`NO`), and abstaining on ImageNet FID extrapolation (`NO/ABSTAIN`).

## 6. Recommended Author Next Steps
1. Open the live **Paper Studio v12.0 Web Studio** (with distraction-free **Clean Read / 无干扰通读** mode and the **v12 Forensics & 4-Channel** tab) to inspect `Original Full_V4.pdf` vs. `Plan A v12.1`.
2. Run the bundled offline **`r3_human_blind_read_kit_v12_1/`** (`HOST_PROTOCOL.md` + zero-network `blind_read_form.html`, private key in `HOST_ONLY_PRIVATE/`) with 3–5 real colleagues across roles before deciding between keeping Original or adopting `Plan A v12.1`.
3. Replace `[AI-DISCLOSURE-PENDING]` on p. 9 with your genuine author-verified disclosure prior to any conference submission.
