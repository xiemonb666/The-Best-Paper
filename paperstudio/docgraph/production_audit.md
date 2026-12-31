# Production audit

## Guard and PDF ingestion

The starting commit was `2beeddebb480df0bc73fa34b0a7e5d376329c061`. Before editing, I compared the Git object ID of each working file with the corresponding tree entry. All six matched.

| Source | Original Git blob |
| --- | --- |
| `paperstudio/guard/__init__.py` | `1100b9f5a95109ea842fbc9d8ce1ce563758f81a` |
| `paperstudio/guard/_checks.py` | `ad7fa53de534fd01b6fb5c1adf27468bc777e9e9` |
| `paperstudio/guard/_merged.py` | `9d4c86616dba1dc27e036bb91d1d305696647a9f` |
| `paperstudio/guard/_science.py` | `beb1c2834da3390815ed6845dd4ec57b578b3f68` |
| `paperstudio/guard/_syntax.py` | `534fffb3f1b51fd7c6c7a9b3d9be136af9f9e990` |
| `paperstudio/ingest/pdf.py` | `223ca89bd48a9284093297cef3f8c92859c5621c` |

The probes use authored text and generated PDF streams. They call the production entry points `guard_change`, `validate_merged` and `ingest_pdf`. No external manuscripts or prediction files are needed.

### Findings and controls

| Checked path | Failure or risk examined | Result and regression coverage |
| --- | --- | --- |
| Guard exports and syntax masking | Opaque Markdown or TeX might count as prose, or a new comment might hide an assertion. | The public exports use the inspected code. Existing comment, fence, link, grouping and include tests passed. The new inline-code control also passes. No syntax change. |
| Predicate and negation binding | Changing the second predicate of a disjunction or conditional could pass because the first match was unchanged. A newly added scope disclaimer could remove a whole sentence from comparison. | Compare every predicate slot in the original visible contexts, including nested assertions. Both local and merged checks block the tested reversals. Explicit predicates are included in the finding evidence. |
| Uncertainty and interacting edits | Dropping one of two hedges passed while the other remained. | A retained clause losing one hedge now warns. A hedge transfer or removal of all hedges still blocks. Service tests verify that a signed numerical edit cannot cover a new combined violation. Single and joint findings now both identify their contributing proposals. |
| Association and causation | A pre-existing causal statement hid a second association changed to causation. | Compare lost association pairs to newly causal pairs. The tested conversion blocks. Preserving or reordering the relationships passes. |
| Conditional direction and scope | The guard missed `iff`, treated an added alternative as narrowing, and could waive an edit that moved a conjunct outside the premise. | Normalize the long and short biconditional forms, track direction and alternatives, and restrict the whole-clause reorder shortcut. Decimal points and soft line wraps keep the remainder of a premise visible. A new paragraph ends it. |
| Premise binding and Boolean structure | Swapping two premises preserved their counts. Exchanging `and` and `or`, or changing parentheses in a mixed expression, could also preserve counts. | Check retained assertion–premise pairs and compare operator positions and grouping for the same operands. Swaps block. Moving whole statements, reordering an unchanged conjunction and adding redundant parentheses to a single conjunction pass. |
| Numerical and mathematical checks | A changed written count bound bypassed the digit tokenizer. Removing one measurement could also conceal changed units, endpoints, comparators or subject bindings. | Compare written count bounds with multiplicity, including hyphenated tens. The existing measurement, formula, conversion, citation, quantifier and relocation tests passed. No changes to numerical conversion or formula parsing. |
| Native PDF projection and comparison | A graph-to-node projection or comparison could replace raw text, change source bytes or lose anchors. | Inspected graph block projection, page grouping, caption diagnostics, Markdown offsets and comparison statuses. Existing rotation, rendering failure, caption, comparison, source hash and anchor tests passed. No projection change. |
| Text-only line-number filtering | A lone three-digit threshold wrapped onto the left margin disappeared. A zero-padded gutter value could also disappear in isolation. | Require consecutive values with aligned origins, increasing vertical position and bounded spacing. A synthetic PDF retains the threshold and widely separated gutter values while removing an aligned sequence. |
| Text-only duplicate occurrences | Removing the first equal string could erase a body measurement or a condition preceding a same-text margin label or repeating header in stream order. | Track the visitor occurrence for each candidate. Keep ambiguous matches when fragment and reconstructed-line counts differ. Synthetic streams check retained body order, original bytes and Markdown byte anchors. |
| Text-only block reconstruction | Paragraph joining, detached tags or captions could swallow the next statement. | Existing fallback tests cover caption boundaries, paragraph gaps, headings and wrapped continuations. Both new PDF tests force the real pypdf backend. No block-joining change. |

### Verification and limits

The following targeted run passed 580 tests, including 41 new regressions. Two Typer deprecation warnings were unrelated to these changes. Ruff passed on the four changed Python files. The service interaction tests caught an initial over-block of individual hedge deletions and missing proposal attribution. Both issues were corrected before this run.

```sh
python -m pytest -q tests/test_core_guard.py tests/test_guard_integrated_v71.py tests/test_guard_merged_v7.py tests/test_guard_science_v7.py tests/test_guard_science_v71.py tests/test_v10_p0_trust_and_transactions.py tests/test_core_pdf.py tests/test_core_pdf_v71.py tests/test_v14_production_guard.py tests/test_core_service.py tests/test_core_service_v71.py --basetemp=.pytest_cache/guard-audit-final
```

The guard detects selected changes lexically. It cannot certify equivalence. Premise swapping requires recognizable retained text, and the association check uses simple operand pairs. Written bounds cover English cardinals through ninety-nine. More elaborate paraphrases and nested logic can evade alignment or merit manual review. Text-only PDF extraction remains lossy. An aligned column of consecutive table values can resemble submission labels, and unaligned genuine labels may remain in the text. Check ambiguous cases against the immutable PDF.

## DocGraph and executable semantics

The assignment adapter, general ingestion, and change guard have different consumers. The adapter answers controlled questions. The ingestion path preserves the original bytes and exposes alternative readings. The guard checks edits. A successful answer from the adapter cannot establish that the guard understands arbitrary prose.

| Checked path | Probe | Required behavior |
| --- | --- | --- |
| `blind_adapter.predict_pdf` | A qualifying instruction appears in a caption or an excluded block. | Withhold the affected field and record the separate object ID, page and character range. Preserve independent fields. |
| `semantics.read_rule` and `boolean.parse_event` | Replace a connective, add a position or exception, negate a trial, add a second decision, or leave the final operator incomplete. | Bind a single trial to a fully consumed event. Reject conflicting declarations, unscoped nested implications, ambiguous exceptions and contradictory events. Check each trace class against exhaustive assignments. |
| `semantics.read_objective` and `objectives` | Reverse subtraction or a ratio, change a bound or row count, insert a nonlinear operation, or change the aggregation order. | Preserve the whole definition and exact rational intermediates. A failed token has a precise diagnostic span. The unconsumed suffix remains visible. No scalar is reported for an unsupported calculation. |
| `numeric_labels.read_endpoint` | Clip through the first digit or a minus sign. Add a unit or a second number. | Tokenize native labels before selecting the lane. The old crop turned a negative value positive and truncated long integers. Withhold ambiguous native or edge-clipped raster labels. |
| `layout`, `extractor` and PDF node projection | Put an isolated numerical observation at the margin, repeat a running label across pages, split a word or tag, and reverse stream order. | Require evidence for marginal labels. Retain cross-page anchors and original text. Attach numbered spatial candidates and review reasons to ingestion metadata without changing byte offsets. |
| `math_ink` and `spatial_math` | Remove a vector accent, exchange a numerator and denominator, change the width of a bar, move a limit, or paint two columns in reverse order. | Keep glyph and stroke identities. Attach limits, indices and accents geometrically. Index explicit definitions by root-child intervals and keep uncertainty flags. |
| `math_check` | Move a script, change a relation, interval endpoint or radical scope, or supply plain flattened text. | Compare structure in both directions. Report original spellings and spans for corresponding changed relations. A lost baseline remains unverified. |
| `source` and `tex_projection` | Rebind a macro, enter an unknown branch, wrap a word, split a source paragraph between objects or swap captions. | Track definition and use sites, all contributors and raw hashes. Separate candidate localization from confirmation. Unknown control flow or ambiguous geometry prevents version confirmation. |
| `audit` and `evidence_graph` | Rotate a page, overlap boxes, omit a region, fail rendering, invalidate evidence or change one input to a shared dependency. | Count each dark pixel once in coverage. Leave unknown coverage unset. Recompute affected executable operations, freeze stale recorded results, and preserve superseded receipts by digest. |

### Interpretation and limits

The English grammar treats an imperative “accept when A unless B” as an exclusion. In “accept iff A unless B” the exception could suspend the equivalence itself. Use parentheses around the entire event to make that reading executable. Top-level “only if” states a necessary condition. A grouped implication inside an event is evaluated by its truth table. The evaluator groups unmentioned positions by head count, weighting every class by its binomial multiplicity. The experiment limit is 1,024 coins and the execution budget is 65,536 classes.

Offsets refer to the supplied body, or to the specified object when a clause was detached. AST offsets and trace spans are relative to the recorded expression. Named column pairs bind in declaration order. The panels report a tie explicitly. The grammar covers a finite language, and document-level instruction discovery is heuristic. Unrecognized layout roles, unmarked conditions outside a selected statement, missing OCR glyphs and complex multiline derivations can still require source review.

Page coverage counts visible pixels below gray level 220 within retained word and recovered rule masks. Reviewed ink is separately reported. Unexplained ink includes discarded-only ink. Coverage measures localization. It cannot certify the correctness of a symbol, proof or claim.

The public tests use generated inputs. `test_v14_docgraph_semantics_and_audit.py` retains the original mathematical scoring and the contradiction-abstention scoring. `test_v14_fresh_holdout.py` preserves the second oracle digest and the first-run misses in its documentation. Once inspected, these suites are regression evidence. The follow-up runs use declared column names and keep the original arithmetic targets.

```sh
python -m pytest -q -s -p no:cacheprovider tests/test_v14_docgraph_semantics_and_audit.py
python -m pytest -q -p no:cacheprovider tests/test_v14_fresh_holdout.py tests/test_v14_receipts.py
```
