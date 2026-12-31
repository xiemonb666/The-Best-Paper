"""Static alignment must distinguish typesetting differences from version drift."""

from hashlib import sha256

import pytest

from paperstudio.docgraph import DocumentGraph, DocumentObject, WorkVersionIdentity
from paperstudio.docgraph.source import attach_source


def _read(tmp_path, tex, *blocks, role="body", spans=None):
    entry = tmp_path / "main.tex"
    entry.write_bytes(tex.encode("utf-8"))
    graph = DocumentGraph(
        identity=WorkVersionIdentity(work_id="example", version_id="submitted", artifact_sha256="a" * 64,
                                     source_role="pdf"),
        route="native_pdf", pages=[dict(height=800) for _ in blocks],
        objects=[DocumentObject(object_id=f"p{i}", role=role, raw_text=raw, page=i,
                                bbox=(10, 20, 400, 80), metadata={"spans": spans or []})
                 for i, raw in enumerate(blocks, 1)],
    )
    attach_source(graph, entry)
    assert [o.raw_text for o in graph.objects] == list(blocks)
    receipts = graph.source_evidence["matches"]
    assert len({m["object_id"] for m in receipts}) == len(receipts)
    return graph


def test_active_macros_track_definition_and_callsite_separately(tmp_path):
    defs = r"""\newcommand{\dose}[2][kg]{#2~\textbf{#1}}
\def\mass#1{\dose[g]{#1}}
\newcommand{\valueA}{18}
\newif\ifrelease
\releasetrue"""
    (tmp_path / "notation.tex").write_bytes(defs.encode())
    source = "\ufeff" + r"""\input{notation}
\begin{document}
\ifrelease\ifdefined\mass
Final \mass{\valueA}, initial \dose{3}.
\else\cite{wrong}\fi\else\input{never}\fi
\renewcommand{\valueA}{23}
\ifnum 7>4 Later \mass{\valueA}.\else Removed.\fi
\end{document}"""
    graph = _read(tmp_path, source, "Final 18 g, initial 3 kg.", "Later 23 g.")
    e = graph.source_evidence
    assert e["status"] == "MEASURED"
    assert e["citations"] == []
    assert [b["active"] for b in e["conditional_checks"]] == [True, True, True]
    assert e["file_hashes"]["notation.tex"] == sha256(defs.encode()).hexdigest()
    records = e["macro_definitions"]
    first, second = [r["source_spans"][0] for r in e["matches"]]
    assert source[slice(*first["source_char_span"])] == r"Final \mass{\valueA}, initial \dose{3}."
    assert [records[i]["name"] for i in first["macro_definitions"]] == ["dose", "mass", "valueA"]
    assert records[second["macro_definitions"][-1]]["file"] == "main.tex"
    assert defs[slice(*records[1]["span"])] == r"\def\mass#1{\dose[g]{#1}}"


def test_missing_primitive_and_recursive_expansion_do_not_certify(tmp_path):
    graph = _read(tmp_path, r"""\newcommand{\spin}{\spin}
\newcommand{\omitarg}[1]{}
\ifdefined\engineflag\input{maybe}\else\input{other}\fi
Effective \spin text.\omitarg{\input{unreachable}}""", "Effective text.")
    e = graph.source_evidence
    assert e["status"] == "EXTRACTION_FAILED"
    assert e["conditional_checks"][0]["active"] is None
    assert e["reachable_files"] == ["main.tex"]
    assert any("recursive" in s for s in e["diagnostics"])
    assert graph.objects[0].source_char_span is None


def test_split_and_merge_keep_all_provenance_across_files(tmp_path):
    left = "The efficient display continues across the page."
    right = "A separate paragraph begins here."
    (tmp_path / "detail.tex").write_text(right, encoding="utf-8")
    graph = _read(tmp_path, left + r"\input{detail}",
                  "The eﬃcient dis-\nplay continues", "across the page. A separate paragraph", "begins here.")
    e = graph.source_evidence
    assert e["status"] == "MEASURED"
    assert len(e["matches"]) == 3
    for receipt in e["matches"]:
        assert receipt["object_ids"] == ["p1", "p2", "p3"]
        assert [s["file"] for s in receipt["source_spans"]] == ["main.tex", "detail.tex"]
        assert {"line_hyphen", "ligatures"} <= set(receipt["operations"])
    assert all(o.source_char_span is None for o in graph.objects)
    assert all(len(o.metadata["tex_source"]["source_spans"]) == 2 for o in graph.objects)
    assert graph.model_dump_json()


@pytest.mark.parametrize(("tex", "observed"), [
    ("The efficiency of re-entry.", "The eﬃ-\nciency of re-\nentry."),
    ("The initial test was successful.", "The initial test was suc\u00ad\ncessful."),
    (r"The pressure is $p_i^2$.", "The pressure is pᵢ²."),
    (r"The pressure is $p_i^2$.", "The pressure is p²ᵢ."),
    (r"The count is $\alpha_{12}$.", "The count is α₁₂."),
    (r"\newcommand{\power}[1]{#1^{3}}The volume is $\power{x}$.", "The volume is x³."),
])
def test_typesetting_equivalence(tmp_path, tex, observed):
    assert _read(tmp_path, tex, observed).source_evidence["status"] == "MEASURED"


@pytest.mark.parametrize(("tex", "observed"), [
    (r"\newcommand{\budget}{12.6}The cost was \budget\%.", "The cost was 12.8%."),
    (r"The pressure is $p_i^2$.", "The pressure is pᵢ³."),
    (r"The pressure is $p^2$.", "The pressure is p₂."),
    (r"The cost is $-9$.", "The cost is 9."),
    (r"The estimate $x\le 2$ holds.", "The estimate x ≥ 2 holds."),
    (r"The estimate is not exact.", "The estimate is exact."),
    (r"See Sec.~\ref{sec:x}. Cost was 2.", "See Sec. 5. Cost was 3."),
])
def test_material_change_is_a_conflict(tmp_path, tex, observed):
    graph = _read(tmp_path, tex, observed)
    assert graph.source_evidence["status"] == "EVIDENCE_CONFLICT"
    assert "source_text_mismatch" in graph.objects[0].conflict_evidence
    assert graph.objects[0].source_char_span is None


def test_recovery_requires_a_current_matching_span_stream(tmp_path):
    spans = [
        dict(text="x", size=10, origin=(10, 30), bbox=(10, 20, 16, 31)),
        dict(text="2", size=7, origin=(16, 26), bbox=(16, 20, 20, 27)),
        dict(text="=9", size=10, origin=(21, 30), bbox=(21, 20, 33, 31)),
    ]
    graph = _read(tmp_path, r"\[x^2=9\]", "x2=9", role="equation", spans=spans)
    assert graph.source_evidence["status"] == "MEASURED"
    assert "span_baselines" in graph.source_evidence["matches"][0]["operations"]
    spans[1]["text"] = "7"
    graph = _read(tmp_path, r"\[x^2=9\]", "x2=9", role="equation", spans=spans)
    assert graph.source_evidence["status"] == "EXTRACTION_FAILED"
    assert graph.source_evidence["unverified_math"] == ["p1"]


def test_compaction_alone_cannot_verify_word_boundaries(tmp_path):
    graph = _read(tmp_path, "We were not able.", "We were notable.")
    assert graph.source_evidence["status"] != "MEASURED"


def test_duplicate_fragments_are_not_unique_locations(tmp_path):
    graph = _read(tmp_path, "The same diagnostic.", "The same diagnostic.", "The same diagnostic.")
    assert graph.source_evidence["status"] == "EXTRACTION_FAILED"
    assert not graph.source_evidence["matches"]
    assert graph.source_evidence["unmatched_pdf"] == ["p1", "p2"]


@pytest.mark.parametrize("paint_bar", [True, False])
@pytest.mark.parametrize("source_bar", [True, False])
def test_vector_overline_changes_agreement_without_changing_extracted_text(tmp_path, paint_bar, source_bar):
    fitz = pytest.importorskip("pymupdf")
    from paperstudio.docgraph import extract_document

    entry = tmp_path / "main.tex"
    entry.write_text(r"\[v=" + (r"\overline{x}" if source_bar else "x") + r"+y\]", encoding="utf-8")
    with fitz.open() as doc:
        page = doc.new_page()
        page.insert_text((100, 120), "v = ", fontsize=12)
        page.insert_text((124, 120), "x", fontsize=12)
        page.insert_text((132, 120), "+ y", fontsize=12)
        if paint_bar:
            page.draw_line((123, 110), (131, 110), width=.4)
        page.insert_text((336, 120), "(1)", fontsize=12)
        graph = extract_document(doc.tobytes(), tex_path=entry, ocr=False, cross_check=False)
    receipt, = graph.source_evidence["matches"]
    assert "v=x+y" in "".join(graph.objects[0].raw_text.split())
    assert receipt["status"] == ("MEASURED" if paint_bar == source_bar else "EVIDENCE_CONFLICT")
    if paint_bar != source_bar:
        assert receipt["conflicts"] == ["spatial_accent_mismatch"]
        assert graph.objects[0].source_char_span is None


def test_cross_page_hyphen_and_body_order(tmp_path):
    graph = _read(tmp_path, "The calibration persists.", "The cali-", "bration persists.")
    assert graph.source_evidence["status"] == "MEASURED"
    graph = _read(tmp_path, "One conclusion.\n\nAnother conclusion.", "Another conclusion.", "One conclusion.")
    assert graph.source_evidence["status"] == "EXTRACTION_FAILED"
    assert any("body_order_unverified" in m["unverified"] for m in graph.source_evidence["matches"])


@pytest.mark.parametrize("review", [False, True])
def test_detached_operator_requires_full_spatial_evidence(tmp_path, review):
    entry = tmp_path / "main.tex"
    expression = r"P_{1}=20+30+40+50,\quad Q_{2}=10+20+\sqrt{y}."
    entry.write_text(r"\[" + expression + r"\]", encoding="utf-8")
    parts = [("equation", "P₁=20+30+40+50,"), ("body", "√"), ("equation", "Q₂=10+20+y.")]
    objects = [DocumentObject(object_id=str(i), role=role, raw_text=raw, page=1,
                              bbox=(10, 20, 400, 80), metadata={"math_region_indices": [0]})
               for i, (role, raw) in enumerate(parts)]
    region = dict(object_ids=["0", "1", "2"], latex=expression, evidence={"glyph_indices": [1, 2, 3]},
                  tree={"kind": "sequence"}, review_reasons=["ambiguous_baseline"] if review else [])
    graph = DocumentGraph(
        identity=WorkVersionIdentity(work_id="sample", version_id="printed", artifact_sha256="1" * 64,
                                     source_role="pdf"),
        route="native_pdf", pages=[dict(height=800, math_regions=[region])], objects=objects,
    )
    attach_source(graph, entry)
    e = graph.source_evidence
    if review:
        assert e["status"] != "MEASURED"
        assert "1" in e["unmatched_pdf"]
    else:
        assert e["status"] == "MEASURED"
        assert len(e["matches"]) == 3
        assert all(m["object_ids"] == ["0", "1", "2"] for m in e["matches"])
        assert all(m["method"] == "spatial_display" for m in e["matches"])
