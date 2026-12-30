"""Regression controls for scientific extraction, release evidence and submission audits."""

from hashlib import sha256
from io import BytesIO
from string import ascii_uppercase

import pytest
from pypdf import PdfReader

try:
    import pymupdf as pdf
except ImportError:
    pdf = pytest.importorskip("fitz")

from paperstudio.craft.appendix_arch import build_appendix_navigation_map
from paperstudio.craft.citation_gate import evaluate_citation_gate_l1_l5
from paperstudio.craft.compression import analyze_compression_opportunities
from paperstudio.craft.notation import build_notation_registry
from paperstudio.editorial.best_paper_audit import build_sentence_pull_xray
from paperstudio.editorial.pdf_metrics import extract_abstract_from_pages, measure_pdf_visuals
from paperstudio.ingest.latex import ingest_latex
from paperstudio.ingest.pdf import ingest_pdf
from paperstudio.manuscript import RegionKind, build_pdf_page_inventory
from paperstudio.release import (
    EvidenceManifest,
    GateEvidence,
    ReleaseEvaluator,
    required_sections_evidence,
)
from paperstudio.v9.baseline_audit import audit_manuscript_baseline
from paperstudio.v9.semantic_flow import audit_subtraction_and_voice
from paperstudio.venue.anonymity import audit_double_blind_anonymity
from paperstudio.venue.page_budget import measure_compiled_page_budget
from paperstudio.venue.registry import resolve_venue_policy
from paperstudio.venue.typography import audit_pdf_typography
from paperstudio.visuals.engine import (
    VisualDataLineage,
    VisualSpecV11,
    discover_visual_opportunities,
    verify_visual_v11,
)


def _pdf(path, pages, *, toc=None, bold_pages=()):
    """Write one text block per line, optionally styling the first line as a heading."""
    with pdf.open() as doc:
        for number, lines in enumerate(pages, 1):
            page = doc.new_page(width=600, height=760)
            for i, line in enumerate(lines):
                bold = not i and number in bold_pages
                page.insert_text(
                    (64, 96 + i * 25), line, fontsize=13 if bold else 10,
                    fontname="hebo" if bold else "helv",
                )
        if toc:
            doc.set_toc(toc)
        doc.save(path)
    return path


def test_ingest_drops_running_matter_but_keeps_numbers_and_appendix_prose(tmp_path):
    path = tmp_path / "review.pdf"
    with pdf.open() as doc:
        for lines in [
            ("1. Sampling costs", "The trial uses 2529 samples.", "2025"),
            ("References", "A. Smith, B. Jones. Sampling theory, 2025."),
            ("A. Scalar sampling and its cost", "A single draw suffices."),
        ]:
            page = doc.new_page(width=600, height=760)
            page.insert_text((64, 25), "Optimal sampling with feedback", fontsize=9)
            for x, y, number in [(18, 100, "000"), (291, 130, "054"), (553, 160, "2529")]:
                page.insert_text((x, y), number, fontsize=8)
            for j, line in enumerate(lines):
                page.insert_text((72, 100 + j * 30), line, fontsize=10)
        doc.save(path)
    nodes = ingest_pdf(path).nodes
    lines = [line.strip() for n in nodes for line in n.text.splitlines()]
    assert not {"Optimal sampling with feedback", "000", "054", "2529"}.intersection(lines)
    assert {"The trial uses 2529 samples.", "2025"} <= set(lines)
    citation = next(n for n in nodes if "Jones" in n.text)
    assert citation.metadata.get("in_references") and not citation.metadata.get("in_appendix")
    heading, prose = [n for n in nodes if n.anchor.pdf_page == 3]
    assert heading.type == "section" and heading.section_number == "A"
    assert prose.text == "A single draw suffices."
    for node in (heading, prose):
        assert node.metadata.get("in_appendix") and not node.metadata.get("in_references")


def test_inventory_reads_down_columns_before_leaving_the_abstract():
    # Insert in row order. The right column starts higher than the first section.
    with pdf.open() as doc:
        page = doc.new_page(width=600, height=760)
        for x, y, text in [
            (60, 85, "Abstract"),
            (332, 85, "Theorem 1. Risk vanishes."),
            (60, 115, "We study sampling costs."),
            (332, 115, "Proof. Take the limit."),
            (60, 145, "1. Why should sampling help?"),
            (60, 175, "The estimator is unbiased."),
        ]:
            page.insert_text((x, y), text, fontsize=10)
        for i in range(2, 9):
            page = doc.new_page()
            page.insert_text((60, 140), f"Theorem {i}. Bounds persist.")
        inventory = build_pdf_page_inventory(doc.tobytes())
    hints = inventory.pages[0].region_hints
    assert [h.text.split()[0] for h in hints] == [
        "Abstract", "We", "1.", "The", "Theorem", "Proof.",
    ]
    assert [h.kind for h in hints] == [RegionKind.ABSTRACT] * 2 + [RegionKind.MAIN_PROSE] * 4
    theorems = [a for a in inventory.source_atoms if a.kind == "theorem"]
    assert [a.source_page for a in theorems] == list(range(1, 9))
    assert all(a.zone == RegionKind.MAIN_PROSE and a.required_in_main for a in theorems)


def test_inventory_counts_real_equations_and_all_lettered_appendices():
    with pdf.open() as doc:
        page = doc.new_page()
        # The built-in CJK font preserves the Unicode summation sign on extraction.
        page.insert_text((95, 95), "∑", fontname="china-s")
        for i, text in enumerate(("=", "j=0", "x = 1", "References", "Z. Smith, 2024.")):
            page.insert_text((95, 120 + i * 25), text)
        headings = [f"{letter}. Supplementary results" for letter in ascii_uppercase]
        page = doc.new_page()
        for i, text in enumerate(headings):
            page.insert_text((95, 90 + i * 25), text)
        inventory = build_pdf_page_inventory(doc.tobytes())
    assert "∑" in inventory.pages[0].text
    assert inventory.pages[0].math_block_count == 1
    assert [a.text for a in inventory.source_atoms if a.kind == "equation"] == ["x = 1"]
    assert inventory.appendix_start_page == 2
    assert [a.text for a in inventory.source_atoms if a.kind == "appendix_section"] == headings


@pytest.mark.parametrize("heading", ["1. Sampling costs", "1 Why should waiting help?"])
def test_abstract_stops_at_the_first_numbered_section(heading):
    abstract = (
        "We study how a second batch changes the cost of estimation when observations "
        "are expensive and the target distribution is unknown."
    )
    pages = [f"Title\nAbstract\n{abstract}\n{heading}\nOnly the main text mentions variance."]
    assert extract_abstract_from_pages(pages) == (abstract, "exact")


def test_pdf_metrics_skip_statement_pages_and_margin_numbers(tmp_path):
    path = _pdf(tmp_path / "budget.pdf", [
        ("1. Sampling", "We study repeated draws."),
        ("2. Estimation", "We use a sample mean."),
        ("3. Conclusion", "The risk vanishes."),
        ("Impact Statement", "Deployment carries privacy risks."),
        ("AI Disclosure", "The authors used an editing tool."),
        ("References", "[1] Smith. Sampling, 2025."),
        (*(f"{i:03d}" for i in range(15)), "A. Scalar sampling", "Proof. By induction."),
    ])
    metrics = measure_pdf_visuals(path, return_cropped_text=True)
    assert metrics["main_body_pages"] == 3
    assert metrics["appendix_page_numbers"] == [7]
    cropped = "\n".join(metrics["cropped_pages_text"])
    assert "risk vanishes" in cropped and "privacy" not in cropped and "editing" not in cropped


def test_caption_reassembles_adjacent_math_fragments_without_absorbing_prose(tmp_path):
    path = tmp_path / "caption.pdf"
    with pdf.open() as doc:
        page = doc.new_page(width=600, height=720)
        lead = "Figure 1. Risk for B"
        x = 60 + pdf.get_text_length(lead, fontsize=10)
        page.insert_text((60, 200), lead, fontsize=10)
        # A different drawing order keeps adjacent fragments in separate PDF text blocks.
        page.insert_text((360, 400), "Figure 2. A separate plot.", fontsize=10)
        page.insert_text((x + 1, 195), "2", fontsize=7)
        page.insert_text((x + 7, 200), "decreases after allocation", fontsize=10)
        page.insert_text((60, 216), "when the optimal policy shifts resources.", fontsize=10)
        page.insert_text((60, 252), "Unrelated prose starts here.", fontsize=10)
        assert not any(lead in b[4] and "decreases" in b[4] for b in page.get_text("blocks"))
        doc.save(path)
    first, second = measure_pdf_visuals(path)["per_figure_details"]
    assert first["caption_words"] == 13
    assert "decreases after allocation" in first["caption_preview"]
    assert first["caption_preview"].endswith("shifts resources.")
    assert second["caption_preview"] == "Figure 2. A separate plot."


@pytest.mark.parametrize("bookmark", [False, True])
def test_page_budget_exits_limitations_and_recovers_post_reference_appendix(tmp_path, bookmark):
    heading = "Experimental Setup" if bookmark else 'A. "Costs & benefits?"'
    path = _pdf(
        tmp_path / "zones.pdf",
        [
            ("1. Motivation",),
            ("6. Limitations", "We only consider finite sets."),
            ("7. Conclusion", "The estimator is unbiased."),
            ("References", "[1] Smith. Sampling, 2025."),
            ("[2] Jones. More results, 2026.",),
            (heading, "Proof. Apply Jensen's inequality."),
            ("Additional proof details follow.",),
        ],
        toc=[[1, "Motivation", 1], [1, "Experimental Setup", 6]] if bookmark else None,
        bold_pages=() if bookmark else (6,),
    )
    report = measure_compiled_page_budget(path, resolve_venue_policy("icml_2026_initial"))
    assert report.mandatory_statement_pages == [2]
    assert report.counted_pages == [1, 3] and report.last_counted_physical_page == 3
    assert report.reference_pages == [4, 5]
    assert report.appendix_pages == [6, 7]


@pytest.mark.parametrize(
    "measurements, provenance",
    [
        ({}, "validation suite"),
        ({"checked": 1}, ""),
        ({"checked": 1}, {}),
        ({"checked": 1}, "TBD"),
        ({"checked": 1}, "self-certified"),
        ({"ok": True}, "validation suite"),
        ({"checked": True}, "validation suite"),
        ({"checked": 0}, "validation suite"),
    ],
)
def test_release_rejects_self_certified_gates(measurements, provenance):
    digest = sha256(b"source").hexdigest()
    gates = {
        key: GateEvidence(
            gate_id=key, status="PASS", artifact_sha256=digest,
            measurements={"checked": 1}, provenance="regression fixture",
        )
        for key in ("G0", "G1", "G2", "G3", "G4", "G11")
    }
    manifest = EvidenceManifest(
        target_artifact_sha256=digest, source_snapshot_sha256=digest, gates=gates,
    )
    evaluator = ReleaseEvaluator()
    assert evaluator.evaluate(manifest).delivery_identity == "VERIFIED_SOURCE"
    for key in gates:
        manifest.gates[key] = GateEvidence(
            gate_id=key, status="PASS", artifact_sha256=digest,
            measurements=measurements, provenance=provenance,
        )
        result = evaluator.evaluate(manifest)
        assert key in result.blocking_gates and result.delivery_identity == "EDITORIAL_DRAFT"
        manifest.gates[key] = gates[key]


@pytest.mark.parametrize("leak", [
    "[AI-DISCLOSURE-PENDING]",
    "[AUTHOR-RESEARCH-DISCLOSURE-REQUIRED]",
    "[TODO]",
    "Paper Studio v11",
    "benchmark test revision",
    "Antigravity and Codex agents",
])
def test_g8_checks_optional_disclosures_and_replays_against_actual_bytes(tmp_path, leak):
    policy = resolve_venue_policy("icml_2026_initial")
    lines = (
        "Impact Statement",
        "This study uses public data and discusses possible deployment risks to users.",
        "Release requires review for bias and privacy.",
        "AI Disclosure Statement",
        "The authors reviewed all edits and checked each reported measurement.",
    )
    good = _pdf(tmp_path / "clean.pdf", [lines]).read_bytes()
    bad = _pdf(tmp_path / "leak.pdf", [(*lines, leak)]).read_bytes()
    evidence = required_sections_evidence(good, policy)
    assert evidence.status == "PASS"
    assert required_sections_evidence(bad, policy).status == "FAIL"
    # An attacker can bind old, clean counts to the new digest and recompute the
    # envelope hash. The evaluator must independently read the actual submission.
    digest = sha256(bad).hexdigest()
    forged = GateEvidence(**{
        **evidence.model_dump(exclude={"evidence_digest"}), "artifact_sha256": digest,
    })
    manifest = EvidenceManifest(
        source_snapshot_sha256=sha256(b"source").hexdigest(),
        target_artifact_sha256=digest, venue_policy=policy, gates={"G8": forged},
    )
    decision = ReleaseEvaluator().evaluate(manifest, final_pdf_bytes=bad)
    assert decision.gate_statuses["G8"] == "FAIL" and "G8" in decision.blocking_gates


def _visual(path, *, inspect=True):
    with pdf.open(path) as doc:
        crop = path.with_suffix(".png")
        crop.write_bytes(doc[0].get_pixmap().tobytes("png"))
    digest = sha256(path.read_bytes()).hexdigest()
    spec = VisualSpecV11(
        figure_id="fig:design", claim_ids=["C1"], question_answered="Which label is active?",
        grammar_archetype="regime_map", backend="matplotlib_pdf", caption="Class assignments.",
        lineage=VisualDataLineage(
            evidence_type="CONCEPTUAL", source_description="Conceptual class assignments.",
            explicitly_marked_conceptual=True, source_file_sha256=digest, asset_sha256=digest,
            rendered_crop_sha256=sha256(crop.read_bytes()).hexdigest(),
        ),
    )
    return verify_visual_v11(
        spec, out_pdf_path=path, rendered_crop_path=crop,
        vision_render_inspected=inspect, require_compiled_render=inspect,
    )


@pytest.mark.parametrize("defect", ["none", "overflow", "font", "color"])
def test_visual_geometry_checks_actual_pdf_despite_matching_crop(tmp_path, defect):
    path = tmp_path / "plot.pdf"
    with pdf.open() as doc:
        for i in (1, 2):
            page = doc.new_page(width=600, height=760)
            page.draw_rect((55, 120, 93 if defect == "overflow" else 210, 170))
            size = 5 if defect == "font" else 10
            color = (1, 0, 0) if defect == "color" and i == 2 else (0, 0, 1)
            page.insert_text((60, 140), "Class 0 signal", fontsize=size, color=color)
            page.insert_text((60, 160), "Class 1 signal", fontsize=size)
            page.insert_text((60, 210), f"Figure {i}. Class assignments.")
        doc.save(path)
    result = _visual(path)
    assert result.axes.compiled_render_verified and result.axes.provenance_verified
    assert result.axes.geometry_verified == (defect == "none")
    if defect == "none":
        assert result.status == "PASS", result.blocking_reasons
        partial = _visual(path, inspect=False)
        assert not partial.axes.compiled_render_verified
        assert any("compiled_render_verified" in w for w in partial.warnings)
    else:
        assert result.status == "FAIL"
        assert any(defect in reason.lower() for reason in result.blocking_reasons)


@pytest.mark.parametrize(
    "visible_rows, hidden_rows", [(1, 4), (24, 24), (24, 0)],
    ids=["ratio-only", "absolute-only", "clean-crop"],
)
def test_clipped_form_xobject_is_checked_by_visual_and_anonymity_gates(
    tmp_path, visible_rows, hidden_rows,
):
    path = tmp_path / "asset.pdf"
    with pdf.open() as source, pdf.open() as target:
        original = source.new_page(width=600, height=950)
        for i in range(visible_rows):
            original.insert_text((40, 30 + i * 15), "Observed label " + "v" * 68, fontsize=9)
        for i in range(hidden_rows):
            original.insert_text((40, 500 + i * 15), "Other material " + "x" * 68, fontsize=9)
        crop = target.new_page(width=600, height=425)
        crop.show_pdf_page(crop.rect, source, 0, clip=crop.rect)
        assert crop.get_xobjects() and "Other material" not in crop.get_text()
        visible = len("".join(crop.get_text().split()))
        target.save(path)
    extracted = PdfReader(BytesIO(path.read_bytes())).pages[0].extract_text()
    length = len("".join(extracted.split()))
    assert (length > 2.5 * visible) == (hidden_rows == 4)
    assert (length - visible > 1500) == (hidden_rows == 24)
    visual = _visual(path)
    anonymity = audit_double_blind_anonymity(pdf_path=path)
    if hidden_rows:
        assert visual.status == anonymity.status == "FAIL"
        assert any("ghost" in reason.lower() for reason in visual.blocking_reasons)
        assert any(leak.code == "PDF_GHOST_XOBJECT_LEAK" for leak in anonymity.leaks)
    else:
        assert visual.status == anonymity.status == "PASS"


def test_figure_recommendations_respect_existing_captions_and_float_count():
    prose = "A paradox appears at the threshold between regimes.\n"
    blank = r"\begin{figure}\caption{Sample trajectories}\end{figure}"
    matched = r"\begin{figure*}\caption{Regime map and the \emph{paradox}}\end{figure*}"
    assert {o.recommended_archetype for o in discover_visual_opportunities(prose)} == {
        "regime_map", "paradox_dual_curve_resnet",
    }
    assert not discover_visual_opportunities(prose + matched)
    assert not discover_visual_opportunities(prose + blank * 6)


def test_run_in_headings_do_not_create_section_openers_or_end_the_intro(tmp_path):
    path = tmp_path / "paper.tex"
    path.write_text(
        r"""
\documentclass{article}
\begin{document}
\section{Sampling costs}
The sample size is fixed.

\paragraph{Setup.} Each arm receives ten samples.

\section{The policy}
Why should a second batch help?

\paragraph{Protocol.} Each sample arrives independently.

\section{The objective}
We minimize the expected loss.
\begin{equation}x = 1\end{equation}

\section{Evaluation}
Could a smaller batch suffice?

\section{Discussion}
The sample size is fixed.
\end{document}
""",
        encoding="utf-8",
    )
    nodes = ingest_latex(path).nodes
    assert len([n for n in nodes if n.type == "section" and r"\paragraph" in n.text]) == 2
    entries = build_sentence_pull_xray(nodes)["sentences"]
    intro = [e["text"] for e in entries if e["section_bucket"] == "introduction"]
    assert intro == ["The sample size is fixed.", "Each arm receives ten samples."]
    bridges = {e["text"]: e["pull_score"] for e in entries if e["section_bucket"] == "body_bridge"}
    assert bridges == {
        "Why should a second batch help?": 1,
        "We minimize the expected loss.": 1,
        "Could a smaller batch suffice?": 1,
        "The sample size is fixed.": -1,
    }


def test_numbered_pdf_section_one_is_the_introduction(tmp_path):
    path = _pdf(tmp_path / "intro.pdf", [
        ("1. Sampling costs", "We study the price of feedback.", "2. The model", "Data arrive."),
    ])
    entries = build_sentence_pull_xray(ingest_pdf(path).nodes)["sentences"]
    assert [e["text"] for e in entries if e["section_bucket"] == "introduction"] == [
        "We study the price of feedback."
    ]


@pytest.mark.parametrize("question, duplicate", [
    ("Which prior is useful?", False),
    ("Why is adaptive sampling expensive?", True),
])
def test_labels_do_not_supply_or_hide_title_overlap(question, duplicate):
    source = r"\section{Adaptive Sampling}\label{sec:adaptive-sampling}" + question
    findings = audit_subtraction_and_voice(source).subtraction_findings
    assert any(f.code == "title_duplicate_question" for f in findings) == duplicate


def test_notation_compares_inline_definitions_to_spliced_appendix_text():
    main = r"Let $N = \text{sample count}$ and let $B$ = total budget."
    clean = build_notation_registry(main, appendix_text="Let N be the sample count.")
    assert clean.unique_symbols == ["B", "N"] and not clean.conflicts
    changed = build_notation_registry(main, appendix_text="Let N be the privacy parameter.")
    assert changed.status == "FAIL"
    conflict, = changed.conflicts
    assert conflict.symbol == "N" and conflict.code == "CROSS_ZONE_SYMBOL_OVERLOADING"
    assert conflict.first_definition.zone == "main"
    assert conflict.conflicting_definition.zone == "appendix"


def test_cross_zone_notation_change_requires_a_specific_shared_meaning():
    report = build_notation_registry(
        r"Let $\mathcal{I}_{w}$ denote the active sampling interval. Let $s$ denote sample size.",
        appendix_text="Let I_w denote the active sampling interval. Let k denote sample size.",
    )
    assert report.status == "WARN"
    assert {(c.symbol, c.conflicting_definition.symbol) for c in report.conflicts} == {
        (r"\mathcal{I}_w", "I_w"), ("s", "k"),
    }
    assert all(c.code == "CROSS_ZONE_SYMBOL_CHANGE" for c in report.conflicts)


def test_g5_rejects_explicitly_unverified_native_axes():
    digest = sha256(b"artifact").hexdigest()
    gate = GateEvidence(
        gate_id="G5", artifact_sha256=digest, status="PASS", provenance="visual inspection",
        measurements={"figure_count": 1, "visual_reports": [{"status": "PASS", "axes": {
            "syntax_verified": True, "provenance_verified": True, "scientific_verified": True,
            "geometry_verified": True, "compiled_render_verified": False,
        }}]},
    )
    manifest = EvidenceManifest(
        target_artifact_sha256=digest, source_snapshot_sha256=digest, gates={"G5": gate},
    )
    assert "G5" in ReleaseEvaluator().evaluate_digest(manifest, digest).blocking_gates


def test_applinks_trace_external_proofs_and_protect_equation_numbers():
    theorem = r"\begin{theorem}\label{thm:a}A bound holds.\end{theorem}"
    nav = build_appendix_navigation_map(theorem + r"See \applink{proof:a}{Appendix A}.")
    assert nav.has_appendix and nav.applink_targets == ["proof:a"]
    assert nav.theorem_links[0].traceable
    assert nav.theorem_links[0].referenced_proof_targets == ["proof:a"]
    assert not nav.unlinked_plain_text_appendix_refs
    assert build_appendix_navigation_map(theorem).untraced_main_theorems == ["thm:a"]

    displays = "".join(
        rf"\begin{{equation}}\label{{eq:{key}}}x={i}\end{{equation}}"
        for i, key in enumerate(("linked", "used", "unused"))
    )
    registry = build_notation_registry(
        displays + r"See \applink{eq:linked}.", appendix_text=r"Apply \eqref{eq:used}.",
    )
    assert registry.numbered_equations_total == 3
    assert registry.unreferenced_numbered_equations == 1
    assert [f.label for f in registry.equation_findings] == ["eq:unused"]


@pytest.mark.parametrize("filename, entry", [
    ("references.bbl", r"\begin{thebibliography}{1}\bibitem{key}A citation.\end{thebibliography}"),
    ("references.bib", "@article{key, title={A citation}}"),
])
def test_input_bibliography_closes_l1_but_does_not_certify_l2(tmp_path, filename, entry):
    (tmp_path / filename).write_text(entry, encoding="utf-8")
    source = r"See \cite{key}.\input{" + filename + "}"
    options = {"project_root": tmp_path}
    report = evaluate_citation_gate_l1_l5(source, **options)
    assert report.total_cited_keys == 1 and not report.undefined_cite_keys
    assert report.records[0].l2_metadata_status == "NOT_CHECKED" and report.status == "UNKNOWN"
    assert evaluate_citation_gate_l1_l5(source, offline_local_only=True, **options).status == "PASS"
    checked = evaluate_citation_gate_l1_l5(source, metadata_results={"key": "VERIFIED_REAL"}, **options)
    assert checked.status == "PASS"
    failed = evaluate_citation_gate_l1_l5(
        source, metadata_results={"key": "CONFIRMED_FABRICATED"}, offline_local_only=True, **options,
    )
    assert failed.status == "FAIL"


def test_bibliography_input_cannot_escape_project_root(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (tmp_path / "private.bbl").write_text(r"\bibitem{secret}Hidden.", encoding="utf-8")
    report = evaluate_citation_gate_l1_l5(
        r"\cite{secret}\input{../private.bbl}", project_root=root, offline_local_only=True,
    )
    assert report.status == "FAIL" and report.undefined_cite_keys == ["secret"]


@pytest.mark.parametrize("marker", ["[AI-DISCLOSURE-PENDING]", "[AUTHOR-RESEARCH-DISCLOSURE-REQUIRED]"])
def test_baseline_detects_disclosure_markers_and_excludes_local_contracts(marker):
    report = audit_manuscript_baseline(
        f"Contracts C1, C2, C3 and C4 hold. See Appendix A and Lemma C2. {marker}"
    )
    assert any(d.code == "unresolved_placeholder_marker" for d in report.defects)
    assert report.appendix_tag_occurrences_main == report.appendix_tag_unique_main == 2


def test_compression_counts_visible_prose_without_latex_setup_or_commands():
    source = (
        r"\documentclass{article}\usepackage{cleveref}\newcommand{\highlight}[1]{\emph{#1}}"
        r"\begin{document}We \highlight{keep} the \textbf{visible words}.\label{sec:hidden}"
        r"\end{document}Excluded words."
    )
    assert analyze_compression_opportunities(source).word_count == 5


@pytest.mark.parametrize("source", [
    r"\icmlaffiliation{lab}{Applied Science Institute}",
    r"\icmlcorrespondingauthor{Taylor Doe}{anon@example.org}",
    r"\author{\textbf{Taylor Doe}}",
])
def test_author_commands_scan_nested_and_secondary_arguments(source):
    result = audit_double_blind_anonymity(source_texts={"main.tex": source})
    assert result.status == "FAIL"
    assert any(leak.code == "NON_ANONYMOUS_AUTHOR_COMMAND" for leak in result.leaks)
    control = audit_double_blind_anonymity(source_texts={
        "main.tex": r"\icmlaffiliation{lab}{Anonymous}\author{\textbf{Anonymous}}",
    })
    assert control.status == "PASS"


@pytest.mark.parametrize("identifier", ["Paper Studio", "Antigravity", "Codex"])
def test_internal_tooling_is_reported_in_both_source_and_pdf(tmp_path, identifier):
    pdf_path = _pdf(tmp_path / "paper.pdf", [(f"Revised by {identifier}.",)])
    report = audit_double_blind_anonymity(source_texts={"intro.tex": identifier}, pdf_path=pdf_path)
    leaks = [leak for leak in report.leaks if leak.code == "INTERNAL_TOOLING_LEAK"]
    assert report.status == "FAIL"
    assert {leak.location for leak in leaks} == {"intro.tex", "paper.pdf:p.1"}


@pytest.mark.parametrize("heading", ["References", "Bibliography"])
def test_repository_link_exemption_is_limited_to_reference_regions(tmp_path, heading):
    path = tmp_path / "links.pdf"
    with pdf.open() as doc:
        for lines in [
            [(90, "Our code", "github.com/team/main"), (140, heading, ""),
             (175, "[1] A baseline.", "github.com/others/baseline"),
             (190, "N. C.,", ""), (205, "G. O.", "")],
            [(90, "[2] A model.", "huggingface.co/others/model")],
            [(90, "Appendix A", ""), (140, "Our model", "huggingface.co/team/model")],
        ]:
            page = doc.new_page()
            for y, label, url in lines:
                page.insert_text((60, y), label)
                if url:
                    page.insert_link({
                        "kind": pdf.LINK_URI, "from": pdf.Rect(60, y - 11, 125, y + 2),
                        "uri": "https://" + url,
                    })
        doc.save(path)
    report = audit_double_blind_anonymity(pdf_path=path)
    assert {leak.snippet for leak in report.leaks if leak.code == "PDF_HYPERLINK_LEAK"} == {
        "https://github.com/team/main", "https://huggingface.co/team/model",
    }


@pytest.mark.parametrize("change, code", [
    ("none", None),
    ("omit", "MISSING_SUBMISSION_LINE_NUMBERS"),
    ("reset", "SUBMISSION_LINE_NUMBER_DISCONTINUITY"),
    ("swap", "SUBMISSION_LINE_NUMBER_DISCONTINUITY"),
    ("duplicate", "SUBMISSION_LINE_NUMBER_DISCONTINUITY"),
])
def test_submission_line_numbers_must_continue_beyond_page_two(tmp_path, change, code):
    path = tmp_path / "lines.pdf"
    with pdf.open() as doc:
        for p in range(4):
            page = doc.new_page()
            # Page numbers and isolated math labels can be consecutive, even
            # when neither belongs to the submission ruler.
            page.insert_text((301, 142), "1", fontsize=7)
            page.insert_text((301, 184), "2", fontsize=7)
            page.insert_text((294, 762), str(p + 1))
            for row in range(20):
                y = 85 + row * 30
                page.insert_text((72, y), "We evaluate the same model on held out observations.")
                if p == 2 and change == "omit":
                    continue
                number = row if p == 2 and change == "reset" else p * 20 + row
                if p == 2 and change == "swap" and row in (4, 5):
                    number = 40 + 9 - row
                if p == 2 and change == "duplicate" and row == 5:
                    number -= 1
                page.insert_text((32, y), f"{number:03d}", fontsize=8)
        doc.save(path)
    report = audit_pdf_typography(pdf_path=path, policy=resolve_venue_policy("icml_2026_initial"))
    assert report.submission_line_numbers_detected == (change == "none")
    if code:
        assert report.status == "FAIL"
        assert any(i.code == code and "3" in i.location for i in report.issues)
    else:
        assert report.status == "PASS", report.issues


def test_typography_reports_severe_underfull_boxes_and_bibliography_shrink():
    report = audit_pdf_typography(
        compile_log=r"Underfull \vbox (badness 10000) has occurred while \output is active",
        source_texts={"paper.tex": r"{\small\bibliography{references}}"},
    )
    assert {"UNDERFULL_VBOX", "BIBLIOGRAPHY_FONT_SHRINK"} <= {i.code for i in report.issues}
    clean = audit_pdf_typography(
        compile_log=r"Underfull \vbox (badness 1000)",
        source_texts={"paper.tex": r"\bibliography{references}"},
    )
    assert not clean.issues


@pytest.mark.parametrize("size, separator", [(9.2, ""), (9.3, " ")])
def test_typography_measures_compiled_reference_font_and_url_spacing(tmp_path, size, separator):
    path = tmp_path / "typeset.pdf"
    with pdf.open() as doc:
        page = doc.new_page()
        page.insert_text((60, 90), "References", fontsize=12)
        page.insert_text((60, 130), f"[1] A study. URL{separator}https://example.org", fontsize=size)
        doc.save(path)
    codes = {issue.code for issue in audit_pdf_typography(pdf_path=path).issues}
    assert ("COMPILED_BIBLIOGRAPHY_FONT_TOO_SMALL" in codes) == (size < 9.3)
    assert ("URL_SPACING_COLLISION" in codes) == (not separator)


def _type1_fixture(mode):
    """Two integral glyphs and 25 ordinary R's, independent of the external corpus."""
    from base64 import b64decode

    from pypdf import PdfWriter
    from pypdf.generic import NameObject, NullObject

    # Synthetic Type 1 font generated with fontTools.t1Lib. Its private segment
    # contains only .notdef and a hand-drawn 550-unit integraltext outline.
    private = b64decode(
        b"urQx6ga7ChAx4aoRkZ5xSsabmIJvtMdAP41lrgOgA9MnKNac7vSIxgthKwmJyEPBTC+TPlXFS8p0foGkhU3Cn1Hk"
        b"Nd2yOYJmS5GPQ+EMLb+nmCVmJNPf3B6JPAtvVPUk4PUFBZ+25lBMwiEVq4kMnwh9WEJQJaI5VheHS1zrs0IkESci"
        b"MKrQTfG1atWzi4U6sD5muqI+BcUBgcTHXWbDmd+JYhYyU2uvTT0mwvaLcAi4hZlhVSQDHFgXiiP3PnTyhBMsezvC"
        b"asCNpZ3kxToFDBC6xgjYev54l9NZ8/enZYzl7D61S2syCx3X3j3PakNmHQGiV1/+N8rJq+DhlR/7olfcoqRYKYmf"
        b"2dosOnKzJYL6PYFc/s+mowdJRjYd97+QoCRlgqf1GS9Hxf7x0vkRcWCcXi9iMCVWbiGkMjnIULzl3g3VkYN4k5Ql"
        b"euR78j2EkS6U1Ie9uq3robrYsLv4cbh+r+W6Qh9Nu9jG6OxUwxMwUQ4="
    )
    header = (
        b"%!FontType1-1.1: CMEX10\n11 dict dup begin\n/FontName /CMEX10 def\n"
        b"/FontType 1 def\n/PaintType 0 def\n/FontMatrix [0.001 0 0 0.001 0 0] def\n"
        b"/FontBBox [0 -100 540 800] def\n/Encoding 256 array\n"
        b"0 1 255 {1 index exch /.notdef put} for\ndup 82 /integraltext put\ndef\nend\ncurrentfile eexec\n"
    )
    if mode.endswith("indent"):
        header = header.replace(b"dup 82", b" dup 82")
    with pdf.open() as doc:
        def obj(body, stream=None):
            n = doc.get_new_xref()
            doc.update_object(n, f"<<{body}>>")
            if stream is not None:
                doc.update_stream(n, stream)
            return n

        page = doc.new_page()
        page.insert_text((72, 90), "R" * 25)
        page.insert_text((72, 130), "RR", fontname="cour", fontsize=28)
        xref = next(f[0] for f in page.get_fonts() if f[4] == "cour")
        font = obj(f"/Length1 {len(header)} /Length2 {len(private)} /Length3 0", header + private)
        desc = obj(
            "/Type /FontDescriptor /FontName /CMEX10 /Flags 4 /FontBBox [0 -100 540 800] "
            f"/Ascent 800 /Descent -100 /StemV 80 /CapHeight 700 /ItalicAngle 0 /FontFile {font} 0 R"
        )
        cmap = obj("", b"begincmap\n1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
                       b"1 beginbfchar\n<52> <222B>\nendbfchar\nendcmap\n")
        doc.update_object(xref, "<< /Type /Font /Subtype /Type1 /BaseFont /CMEX10 "
                          "/FirstChar 82 /LastChar 82 /Widths [550] "
                          f"/FontDescriptor {desc} 0 R /ToUnicode {cmap} 0 R >>")
        reader = PdfReader(BytesIO(doc.tobytes()))
    writer = PdfWriter()
    resource = writer.add_page(reader.pages[0])["/Resources"]["/Font"]["/cour"]
    if mode.startswith("absent"):
        del resource["/ToUnicode"]
    elif mode == "null":
        resource[NameObject("/ToUnicode")] = NullObject()
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.mark.parametrize("mode, mu_count, py_count", [
    ("original", 2, 2), ("absent", 0, 2), ("null", 0, 0),
    ("absent_indent", 0, 0), ("mapped_indent", 2, 2),
])
def test_dual_extractor_type1_mapping_controls(tmp_path, mode, mu_count, py_count):
    from paperstudio.forensics import audit_pdf_forensics

    path = tmp_path / f"{mode}.pdf"
    path.write_bytes(_type1_fixture(mode))
    with pdf.open(path) as doc, pdf.open(stream=_type1_fixture("original"), filetype="pdf") as control:
        assert doc[0].get_pixmap().samples == control[0].get_pixmap().samples
        assert min(doc[0].get_pixmap(clip=pdf.Rect(60, 98, 124, 152)).samples) < 100
        mu = doc[0].get_text()
    py = PdfReader(str(path)).pages[0].extract_text()
    assert (mu.count("∫"), mu.count("R")) == (mu_count, 27 - mu_count)
    assert (py.count("∫"), py.count("R")) == (py_count, 27 - py_count)
    report = audit_pdf_forensics(path)
    assert report.silent_math_erasure_suspected is (mu_count == 0)
    assert report.eligible_for_exact_math_symbol_stats is (mu_count == 2)
    assert bool(report.operator_fonts_without_tounicode) is (mu_count == 0)
    assert [e.operator_counts["∫"] for e in report.engines[:2]] == [mu_count, py_count]


def test_contents_roman_numerals_and_numbered_appendix(tmp_path):
    path = _pdf(tmp_path / "roman.pdf", [
        ("I. Introduction", "An introductory paragraph."),
        ("Contents", "I ...........", "1", "II ...........", "3", "References ...........", "5",
         "References", "Appendices"),
        ("II. Experiments", "Appendix A.2.6). This link indicates that the claim holds."),
        ("A. More observations", "A subsection of the main paper."),
        ("7. Bibliographical References", "[1] A. Author, 2025."),
        ("10 Appendix", "Proof of the main result."),
    ], toc=[[1, "I Introduction", 1], [1, "II Experiments", 3], [2, "A More observations", 4]],
       bold_pages=(1, 3, 4, 6))
    budget = measure_compiled_page_budget(path)
    assert budget.counted_pages == [1, 2, 3, 4]
    assert budget.reference_pages == [5]
    assert budget.appendix_pages == [6]


def test_v12_corpus_is_hash_bound_and_uses_papers_as_units():
    import json
    from pathlib import Path

    data = Path(__file__).parents[1] / "paperstudio" / "corpus" / "data"
    audit_bytes = (data / "corpus_v12_forensic_audit.json").read_bytes().replace(b"\r\n", b"\n")
    audit = json.loads(audit_bytes)
    stats = json.loads((data / "corpus_v12_deconfounded_stats.json").read_bytes())
    assert sha256(audit_bytes).hexdigest() == stats["audit_sha256"]
    rows = audit["records"]
    baseline_bytes = (data / "corpus_v11_clean_metrics.json").read_bytes().replace(b"\r\n", b"\n")
    assert sha256(baseline_bytes).hexdigest() == audit["inputs_sha256"]["corpus_v11_clean_metrics.json"]
    v11 = {r["work_id"]: r for r in json.loads(baseline_bytes)["records"]}
    assert len(rows) == len(audit["pedigrees"]) == stats["full"]["n"] == 179
    assert len({r["manifest"]["work_family_id"] for r in rows}) == 179
    assert {r["pdf_sha256"] for r in rows} == {r["pdf_sha256"] for r in v11.values()}
    by_id = {r["work_id"]: r for r in rows}
    assert by_id["A02"]["page_ranges"] == {
        "main": [1, 10], "references": [11, 14], "appendix": [15, 31], "mandatory": [11, 11],
    }
    assert by_id["A01"]["pages"]["appendix"] == list(range(15, 42))
    assert by_id["M08"]["page_ranges"]["references"] == [10, 11]
    journal = audit["parallel_edition"]
    assert journal["manifest"]["work_family_id"] == by_id["E13"]["manifest"]["work_family_id"]
    assert journal["pdf_sha256"] != by_id["E13"]["pdf_sha256"]
    assert journal["words_before"] is None and journal["word_delta"] is None
    assert {m["ascii"] for m in journal["proven_operator_misreads"]} == set("RZPX")
    for r in rows + [journal]:
        assert r["pdf_sha256"] == r["manifest"]["sha256"]
        assert r["type1_math_missing_tounicode"] == any(
            f["is_math_font"] and f["font_type"] == "Type1" for f in r["missing_tounicode"]
        )
        if r["math_fonts_without_tounicode"] or r["proven_operator_misreads"]:
            assert not r["math_cmap_trusted"]
        for proof in r["proven_operator_misreads"]:
            assert proof["count"] == sum(proof["page_counts"].values()) > 0
        if r["panel_edition"]:
            assert r["words_before"] == v11[r["work_id"]]["visuals"]["main_words_measured"]
            assert r["word_delta"] == r["words_after"] - r["words_before"]
    suspended = audit["field_policy"]["suspended_fields"]
    assert "v9.math_symbols_1k" in suspended
    assert any("punctuation_functions_per_1k" in name for name in suspended)
    assert sum(s["full"]["n"] for s in stats["strata"]) == len(rows)
    assert sum(s["trusted"]["n"] for s in stats["strata"]) == sum(r["math_cmap_trusted"] for r in rows)
    assert stats["trusted"]["n"] + stats["sensitivity"]["excluded"]["n"] == len(rows)
    for s in stats["strata"]:
        group = [r for r in rows if all(r[k] == s[k] for k in stats["stratification"])]
        assert s["full"]["n"] == len(group)
        assert s["trusted"]["n"] == sum(r["math_cmap_trusted"] for r in group)
        for sub in (s["full"], s["trusted"]):
            for m in sub["metrics"].values():
                assert m["n"] + m["missing_n"] == sub["n"]
                assert (m["median_bootstrap_ci95"] is None) == (m["n"] < 2)
                if m["n"]:
                    assert m["p25"] <= m["median"] <= m["p75"] <= m["p90"]
