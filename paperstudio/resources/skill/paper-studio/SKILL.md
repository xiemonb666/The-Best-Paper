---
name: paper-studio
description: >-
  Space-constrained scientific paper reconstruction, visual design, full-appendix
  conservation, and anti-Goodhart submission verification workbench (Paper Studio v11.0).
  Optimizes titles & running headers, main prose & equations, vector/data figures & tables,
  and full appendices (Mode A multi-file LaTeX + Mode B PDF-only Preserve & FullRebuild)
  under strict 2025-2027 conference/journal page limits and empirical venue-stratified
  appendix budgets, gated by unified G0-G12 fail-closed release certification and 26-decoy
  calibrated dual-harness blind evaluation.
---

# The Best Paper (`Paper Studio` v11.0) — Space-Constrained Scientific Exposition, Visuals & Submission Conservation Skill

You are elevating a scientifically solid manuscript into a **GAN / ResNet / Attention-caliber** paper **strictly inside its target venue's finite page budget**, while conserving **100% of its scientific evidence, titles, mandatory statements, references, and appendices** — without ever fabricating drama, gaming surface metrics, illegally shrinking fonts/spacing, or weakening mathematical rigor.

> **Core v11.0 North-Star Law (Finite-Budget Optimal Expression & Fail-Closed Trust)**
> - **Joint Optimization**: Treat the full paper $x = (T, P, E, F, B, A)$ — Title/Header, Main Prose, Equations, Figures, Tables, and Appendices — as one coupled scientific communication system under hard physical venue page bounds, source-to-delivery conservation, scientific fidelity, visual provenance, and legibility.
> - **SpaceTransaction Discipline**: Every high-cost addition (new mechanism diagram, paradox curve, table, intuition bridge) MUST explicitly fund its space via Level 1–5 compression or atomic main-to-appendix relocation — verified on the **actual compiled PDF**, never word-count guesses.
> - **Hard Main-Body Limit + Statistical Venue Appendix Budget**: Enforce official 2025–2027 conference/journal main-body physical page limits (`G7`, including floated figures/tables spilling onto page $L+1$!), and consult clean 179-paper venue-stratified appendix quantiles (`p50 / p75 / p90` from `appendix_budget_stats_v11.json`) for appendix planning — NEVER silently dropping valid proofs.
> - **Zero Fallback Corpus Pollution**: Clean 179-paper / 4,602-page measurements (`fallback_templates=0`, true classic appendix prevalence `101/134 = 75.4%`) + verified paired Conference-vs-arXiv editions (`compression_pairs_v11.json`). Treat corpus statistics as exploratory diagnostics, NEVER rigid quotas.
> - **Honest Evidence Boundaries**: Always distinguish `model_simulation` from enrolled human peer review or 24–72h delayed human retention, and distinguish `EDITORIAL_DRAFT`, `VERIFIED_SOURCE`, and `SUBMISSION_READY`.

---

## 1. End-to-End Executable v11.0 Reconstruction Protocol

### Step 0 · Immutable Intake (`PageInventory`) & Mode A / Mode B Selection
1. **Register EVERY source file and EVERY physical PDF page BEFORE any model call** (`paperstudio.manuscript.build_pdf_page_inventory`), including image-only/scanned pages and mixed boundary pages (e.g., References + Appendix A sharing one page).
2. Choose explicit workflow mode (BOTH first-class):
   - **Mode A (Full `.tex` single-file or multi-file tree)**: Parses editable `\title` / `\icmltitle` / `\icmltitlerunning` nodes (keeping `\author`/`\thanks` read-only!), tracks persistent `\appendix` & `\begin{appendices}` zones, cross-checks `.fls`/`.aux`/`.toc`/`.log`, blocks silent global mutation of repeated `\input` files, and executes atomic cross-file proof relocations.
   - **Mode B-Preserve (Default PDF-only)**: Reconstructs & optimizes Title + Main Body + Mandatory Statements + References strictly inside the venue's hard page limit, then **losslessly stitches original PDF appendix pages** with mixed-boundary checks, rebuilt bookmarks, render-digest conservation, and independent post-stitch compliance checks.
   - **Mode B-FullRebuild (Full PDF-only + Appendix Optimization)**: Reconstructs ALL pages (Main + full Appendices A–F) with independent source-atom enumeration, bidirectional Source ↔ Delivery atom mapping, and `0 UNRESOLVED` scientific atoms before `SUBMISSION_READY`.

### Step 1 · Venue Policy Lock, Double-Blind Anonymity & Frozen Scientific Reference
1. Resolve an exact versioned `VenuePolicy` (`icml_2026_initial`, `icml_2027_initial`, `neurips_2026_initial`, `iclr_2026_initial`, `iclr_2027_initial`, `cvpr_2026_initial`, `cvpr_2027_initial`, `iccv_2025_initial`, `acl_2026_long_initial`, `nature_article`, `science_research_article`, `nature_mi_article`, `nature_comms_article`, `jmlr_article`, `annals_of_statistics`, `ieee_tit_initial/final`). Unverified venues fail closed (`UNKNOWN`).
2. Freeze the independent `FrozenScientificReference`, `ClaimGraph`, `NotationRegistry`, and `ChunkedAuditLedger` (45–100p zero-truncation section/proof-subgraph execution tracking `scheduled -> exposed -> reviewed -> verified`).

### Step 2 · Title Candidate Lab & 12-Route First-Principles Eligibility
1. Run `paperstudio.craft.build_title_candidate_lab`: diagnose original title & running header, generate multi-strategy candidates (never forcing short length, colons, or invented acronyms), enforce `Promises(Title) <= SupportedClaims(Manuscript)`, block clickbait / scope-stripping / header-drift, and run 3-stage blind title testing.
2. Run 6-step route eligibility (`evaluate_route_eligibility` across 12 routes including `controlled_incremental_discovery`) and the default-OFF 7-test analogy gate (`audit_analogy_seven_tests`).

### Step 3 · Compression-First 5-Level Expression, Appendix Architecture & Visual 4-Action Engine
1. **5-Level Compression-First Engine** (`paperstudio.craft.compression`):
   - L1 Punctuation & phrase economy (functional colons/semicolons/em-dashes/parentheses, line-tail orphan savings)
   - L2 Clause role tagging (`verify_compression_safety` HARD-BLOCKS deleting `CONDITION`, `LIMITATION`, `COUNTEREXAMPLE`, or `EVIDENCE` clauses!)
   - L3 Cross-paragraph redundancy removal (preserving independent corroboration)
   - L4 Cross-modal replacement (numeric comparison prose walls -> compact `booktabs` table; state evolution -> fixed-grammar multi-panel figure)
   - L5 Main ↔ Appendix relocation paired with `SpaceTransaction` + compiled PDF verification.
2. **Appendix Architecture (`build_appendix_navigation_map`)**: Build theorem-to-proof traceability, proof-dependency DAG acyclicity, long-proof roadmaps, orphan-appendix detection, and clickable `\ref` closure.
3. **4-Action Visual Engine (`paperstudio.visuals`)**:
   - **Diagnose** (compiled PDF crops, colorblind/grayscale check, placement, data-ink clarity)
   - **Optimize** (ResNet paradox+primitive, GAN shared-grammar panels, Attention zoom+table, U-Net semantic coordinates, Flow Matching hybrid width, AlphaFold 3 multi-evidence + failures)
   - **Supplement** (discover missing high-leverage figures/tables funded by `SpaceTransaction`)
   - **Verify** (6 independent axes: syntax, provenance, scientific, geometry, compiled render crop inspection, reader ablation; 5 strict provenance types blocking `PROPOSED_NOT_MEASURED` & unhashed empirical plots).

### Step 4 · Global Notation, L1–L5 Citations, Anonymity & PDF Typography
- Verify `NotationRegistry` (zero cross-zone symbol overloading across Main + Appendix), L1–L5 `evaluate_citation_gate_l1_l5` (distinguishing confirmed fabrication from network outage), `audit_double_blind_anonymity` (LaTeX + PDF `/Author`/XMP/annotations/links/appendices), and `audit_pdf_typography` (blocking `Overfull \hbox`, margin bleed, undefined refs, and illegal `\vspace` / `\linespread` / font-shrink cheats).
- **Official Venue `.sty` Template & Submission Line Numbers (`v11.1` Hard Rule)**: ALWAYS stage and compile with the target conference's real official style package via `paperstudio.venue.stage_venue_template_files` (bundled: `icml2027`, `iclr2027`, `neurips_2025`, `cvpr`, `acl`) — NEVER fake a conference layout using generic `article.cls`, and NEVER strip mandatory initial-submission line numbers (`G10` hard-blocks `NON_OFFICIAL_VENUE_TEMPLATE` and `MISSING_SUBMISSION_LINE_NUMBERS`).
- **"Do No Harm" Visual Preservation & Zero Frame Overflow (`v11.1` Hard Rule)**: When the original manuscript already contains crisp vector PDF / Matplotlib figures, preserve them losslessly (`backend="matplotlib_pdf"`, `\includegraphics[width=\columnwidth]`) and repair concrete defects surgically (e.g., invisible Unicode text-layer fixes for unreadable symbols, sharper captions) rather than degrading them into rougher hand-drawn TikZ redraws. Visually inspect every rendered figure to guarantee ZERO graphic/label overflow beyond plot borders or column margins.
- **Mandatory Bilateral Web Studio Overlays (`v11.1` Hard Rule)**: Every Web Studio review project (`pdf_compare` or LaTeX) MUST populate concrete `Proposal` records covering all active editorial dimensions plus `keep_strength` notes, mapped to BOTH the Left Original PDF (`source_anchors`) AND Right Revised PDF (`after_pdf_page` / `after_pdf_rects`) with bilingual rationales and red-vs-green semantic diffs — NEVER hand over an empty-overlay viewer.

### Step 5 · 26-Decoy Calibrated Blind Evaluation & Unified `G0–G12` Release Authority
1. Run `generate_v11_adversarial_decoys` (26 mutation-verified decoys with opaque `blind_token` IDs covering title clickbait, acronym theater, scope stripping, header drift, appendix drop, appendix claim dump, fake compression, typography cheat, blank SVG, citation swap + 16 core v10 decoys) and calibrate evaluators before ranking.
2. Submit all immutable domain evidences to `paperstudio.release.ReleaseEvaluator` (`G0–G12` — the sole authority deciding `EDITORIAL_DRAFT`, `VERIFIED_SOURCE`, or `SUBMISSION_READY`). Any 1-byte source/PDF mutation auto-marks stale gates `STALE`.

---

## 2. Verified Executable CLI Reference (v11.0)

```bash
# 1. Environment, TeX compiler & clean 179-paper corpus check
paperstudio doctor

# 2. Open manuscript + v11 full venue/budget/title/appendix/anonymity/typography audit
paperstudio open ./main.tex --project ./paper.paperproject
paperstudio v11-audit ./paper.paperproject --venue ICML --year 2026 --phase initial --track theory --json

# 3. Legacy + v10/v11 workflow commands
paperstudio v9-audit ./paper.paperproject --track theory --mode preview
paperstudio v10-decoys ./paper.paperproject --out ./decoys_dir
paperstudio ledger ./paper.paperproject --import ./rationale_ledger.json --verify
paperstudio assess ./paper.paperproject --mode accepted --compile-pdf --json
paperstudio certify ./paper.paperproject --compile-pdf --json
paperstudio export ./paper.paperproject ./exported_paper --compile --export-kind verified
paperstudio studio ./paper.paperproject
```
