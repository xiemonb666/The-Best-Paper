---
name: paper-studio
description: >-
  Evidence-preserving scientific paper analysis, DocGraph PDF/TeX forensics,
  two-track Science + Expression reconstruction, and anti-Goodhart submission
  verification workbench (Paper Studio v14.0). Combines executable compositional
  semantics, spatial math/ink audits, geometry+TOC corpus standards, whole-paper
  coherence with evidence propagation, and strict venue compliance (ICML/COLT/NeurIPS/JMLR).
---

# The Best Paper (`Paper Studio` v14.0) — Evidence-Preserving Scientific Research, DocGraph Forensics & Exposition Workbench

> **Core v14.0 Architecture Laws (Single Source of Truth · Zero Hardcoding · Honest Boundaries)**
> - **Executable Compositional DocGraph (`paperstudio.docgraph`)**: Compositional boolean & objective AST execution with exact rational evaluation, residual-token tracking, and strict unsupported-scope abstention; spatial 2D math tree & overline/CMSY/CMEX ink recovery; stratified TeX↔PDF alignment with explicit `EVIDENCE_CONFLICT` vs `UNCONFIRMED` vs `CONFIRMED` discipline; object-level ink coverage audit and immutable evidence dependency receipts.
> - **Two-Track Scientific & Expression Research (`paperstudio.research`)**: Always run **Science Track** (true decision reconstruction, strongest baseline, grounded assumptions, symbol/advice checks, scientific sufficiency stop-gate `STOP_EVIDENCE_GAP`, and quarantine of `unverified_conjecture`) **before** **Expression Track** (Pass-1 forward reader-order lock, Pass-2 backward payoff trace, adaptive narrative mode selection permitting `keep_original` / `direct_clear_exposition` / `no_story_needed`, and whole-paper coherence with deterministic upstream-to-downstream `propagate_evidence_change`).
> - **Single-Source-of-Truth Empirical Knowledge Tables (`paperstudio.corpus`)**: Live geometry+TOC 227-PDF corpus re-audit (`descriptive_style_stats.json`), complete 4-cell 2×2 extractor×classifier sensitivity matrix, exact rational quantile drilldowns (0 zero-weight extra sources), worst-case missing-case sensitivity bounds (explicitly NOT CIs), primary-source mechanism seed bank (`mechanism_hypotheses.json`, all deletion tests marked `[HYPOTHESIS_AWAITING_READER_TEST]`), official venue rules (ICML 2027, COLT 2027, NeurIPS 2026, JMLR), and empty `HUMAN_UNVERIFIED` human-trial table — streamed live into CLI (`paperstudio research`, `paperstudio corpus stats`), Web API (`/api/v14/knowledge-tables`, `/api/projects/{id}/research-analysis`), Web Studio UI, and prompt generators.
> - **Strict Evaluation Honesty**: NEVER optimize prose for internal scores; NEVER treat `INTERNAL_SIMULATION_ONLY` blind reads as human evidence; NEVER transfer simulation results across post-hoc re-edits without freezing the exact final delivered PDF first.

You are elevating a scientifically solid manuscript into a **GAN / ResNet / Attention-caliber** paper **strictly inside its target venue's finite page budget**, while conserving **100% of its scientific evidence, titles, mandatory statements, references, and appendices** — without ever fabricating drama, chasing internal scores, illegally shrinking fonts/spacing, or weakening mathematical rigor.

> **Core v12.0 Anti-Goodhart & Data-Integrity Laws (Superseding Any Score-Chasing Heuristic)**
> - **Anti-Goodhart Four-Channel Separation (`paperstudio.evaluation`)**: NEVER optimize prose to raise an internal score or mimic corpus averages. Composite total-score auto-pass and `"reads more like classic -> accept"` are strictly banned. Separate (1) **Mechanical Gates** (non-compensable blockers: math errors, ghost XObjects, legend overflows, line-number breaks, internal leaks), (2) **Dev Diagnostics** (never pass/fail proof), (3) **Isolated Held-Out Eval** (frozen hashes before questions, honestly labeled `INTERNAL_SIMULATION_ONLY`, permitting `ORIGINAL_WINS`), and (4) **Real Human Reader** (`HUMAN_UNVERIFIED` until real author-hosted blind-read records arrive via `build_human_blind_read_kit`).
> - **Heterogeneous PDF Forensics First (`paperstudio.forensics`)**: Never trust raw PDF text counts blindly! Type-1 math fonts (`CMEX`/`CMSY`/`CMMI`) missing `/ToUnicode` or carrying `/ToUnicode null` silently erase `∫ -> R/Z` and `∑ -> P/X` across both PyMuPDF and pypdf while keeping rendered pixels identical. Always check `audit_pdf_forensics` (unknown ≠ zero; never run global regex `R -> ∫`), strip ghost full-page Form XObject leaks before embedding vector figures, and respect decontaminated corpus stats (`corpus_v12_forensic_audit.json`, `corpus_v12_deconfounded_stats.json`, with legacy `math_symbols_1k` suspended).
> - **True Embedded Geometry & Full-Document Reading Order (`paperstudio.layout`)**: Verify final embedded figure sizes (clip-aware legend overflow, table/caption font drops, cross-figure label color polarity consistency, visible formula boxes), continuous full-document submission line numbers (`000..end`), and column-aware float-split / cross-page theorem breaks.
> - **Three-Layer Venue Adapters (`paperstudio.venue.adapters_v12`)**: Strictly separate Layer 1 **Official Rules** (verified URLs & bundled `.sty` templates, `RULES_VERIFIED_TEMPLATE_PENDING` when template unavailable), Layer 2 **Literature Observations** (descriptive quantiles with counterexamples, never rigid rules), and Layer 3 **Author Choices** (e.g. project page envelopes, never mislabeled as conference rules).
> - **Whole-Paper Continuity, Deletion Test & Multi-Plan Reconstruction (`paperstudio.narrative`)**: Build a typed continuity graph checking cross-zone symbol consistency across Main + Appendix; test defensive wording via the **Deletion Test** (not banned-word lists); generate **>=2 structurally distinct full-paper plans plus an Original Control** (`ORIGINAL_WINS` permitted, and decline gratuitous edits on already-well-written papers).
> - **v11.0 Foundation Retained**: Joint optimization $x = (T, P, E, F, B, A)$, `SpaceTransaction` conservation, Mode A (`.tex`) + Mode B (`Preserve`/`FullRebuild`), official `.sty` templates, lossless vector figure preservation, bilateral Web Studio overlays + distraction-free **Clean Read** continuous reading mode, and fail-closed `G0–G12` release gating.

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

## 2. Verified Executable CLI Reference (v12.0 · v11.0 Compatible)

```bash
# 1. Environment, TeX compiler, v12 decontaminated corpus & degraded-tool check
paperstudio doctor --json

# 2. v12 Heterogeneous PDF Forensics, /ToUnicode CMap, Embedded Layout & Reading-Order Audit
paperstudio v12-forensics ./paper.pdf --json

# 3. Open manuscript + v11/v12 full venue/budget/title/appendix/anonymity/typography audit
paperstudio open ./main.tex --project ./paper.paperproject
paperstudio v11-audit ./paper.paperproject --venue ICML --year 2027 --phase initial --track theory --json

# 4. Legacy + v10/v11 workflow commands
paperstudio v9-audit ./paper.paperproject --track theory --mode preview
paperstudio v10-decoys ./paper.paperproject --out ./decoys_dir
paperstudio ledger ./paper.paperproject --import ./rationale_ledger.json --verify
paperstudio assess ./paper.paperproject --mode accepted --compile-pdf --json
paperstudio certify ./paper.paperproject --compile-pdf --json
paperstudio export ./paper.paperproject ./exported_paper --compile --export-kind verified
paperstudio studio ./paper.paperproject
```
