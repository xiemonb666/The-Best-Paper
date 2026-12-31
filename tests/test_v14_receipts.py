"""Source ranges, visible numerals and detached clauses in complete receipts."""

from fractions import Fraction

import pytest

from paperstudio.docgraph import build_evidence_graph, extract_document, recompute_evidence
from paperstudio.docgraph.blind_adapter import predict_pdf
from paperstudio.docgraph.math_check import check_math_integrity
from paperstudio.docgraph.numeric_labels import read_endpoint
from paperstudio.docgraph.semantics import read_objective, read_rule


@pytest.mark.parametrize("suffix", [
    " conditional on a weighted draw", " under a nonlinear constraint",
    ". Reject the result when a redraw is needed", " and the fourth coin is tails",
    ". Ignore the outcome on Tuesdays", " plus 17%",
])
def test_unconsumed_rule_never_emits_probability(suffix):
    body = "Toss two independent fair coins.\nAccept iff at most one head" + suffix + "."
    result = read_rule(body)
    assert result["status"] == "EXTRACTION_FAILED" and result["abstention_reason"]
    assert result["unparsed_residual"] == body[slice(*result["unparsed_span"])]
    assert "probability" not in result and result["unparsed_residual"]


def test_compression_keeps_exact_multiplicities():
    text = ("Flip twenty-one independent fair coins. Accept when the last coin is heads "
            "and at most one head unless the third coin is heads.")
    r = read_rule(text)
    assert r["fixed_positions"] == [2, 20]
    assert len(r["execution_trace"]) == 4 * 20
    assert sum(row["multiplicity"] for row in r["execution_trace"]) == 2**21
    assert Fraction(r["probability"]) == Fraction(1, 2**21)
    assert text[slice(*r["expression_span"])] == r["expression"]


def test_document_coverage_includes_the_whole_unexecuted_instruction():
    text = ("Each observation is paired. Take the absolute difference. Sum over all pairs, "
            "then cube the result and round it. Flip two independent fair coins. Accept iff all tails.")
    objective, receipt = read_objective(text, document=True)
    assert objective is None
    assert text[slice(*receipt["error_span"])] == "cube"
    assert receipt["unparsed_residual"] == "cube the result and round it."
    assert text[slice(*receipt["unparsed_span"])] == receipt["unparsed_residual"]
    assert receipt["execution_trace"] == [] and receipt["status"] == "EXTRACTION_FAILED"


def test_caption_qualifier_freezes_decision_with_an_object_anchor():
    pdf = pytest.importorskip("pymupdf")
    pytest.importorskip("cv2")
    with pdf.open() as doc:
        page = doc.new_page()
        page.insert_text((64, 135), "Toss six independent fair coins. Accept iff all heads.")
        page.insert_text((64, 320), "Figure 9. Reject when the last coin is heads.", fontsize=9)
        values, result = predict_pdf(doc.tobytes())
    assert values["accept_probability"] is None
    receipt = result["rule_evidence"]
    assert receipt["source"] == "object.raw_text" and "Reject" in receipt["unparsed_residual"]
    assert any(line["object_id"] == receipt["object_id"] for line in result["pages"][0]["lines"])


@pytest.mark.parametrize("label,expected", [
    ("-123", "-123"), ("12345", "12345"), ("-0.5", "-0.5"), ("7 units", None), ("11 13", None),
])
def test_native_endpoint_tokenization_precedes_clipping(label, expected):
    pdf = pytest.importorskip("pymupdf")
    with pdf.open() as doc:
        page = doc.new_page()
        # The endpoint lane starts at 45pt, partway through the first glyph.
        page.insert_text((39, 106), label, fontsize=12)
        result = read_endpoint(page, (100, 102), -1, 100, 40)
    assert result["value"] == expected and result["backend"] == "native"


def test_margin_value_and_tagged_formula_survive_projection():
    pdf = pytest.importorskip("pymupdf")
    with pdf.open() as doc:
        page = doc.new_page(width=600, height=800)
        for y, line in enumerate(("The bound requires", "347", "independent trials.")):
            page.insert_text((36, 125 + y * 18), line)
        page.insert_text((45, 225), "See Eq. (K.8) for the result.")
        page.insert_text((185, 305), "D=4/t,  4/0:=9.")
        page.insert_text((385, 305), "(K.8)")
        graph = extract_document(doc.tobytes(), ocr=False)
    assert "347" in graph.metadata["body_text"]
    region, = [x for x in graph.pages[0]["math_regions"] if x["number"] == "K.8"]
    assert not region["review_reasons"] and region["object_ids"]
    tree = region["tree"]
    clause, = tree["definitions"]
    assert clause["kind"] == "quotient_convention"
    assert ["".join(t["value"] for t in tree["children"][slice(*clause[part])])
            for part in ("lhs", "operator", "rhs")] == ["4/0", ":=", "9"]
    assert check_math_integrity(region["latex"], region["latex"].replace("9", "0"))["conflicts"]
    source = region["object_ids"][0]
    before = build_evidence_graph(graph)
    after = recompute_evidence(before, {source: None})["graph"]
    key = "page:1:math:" + str(graph.pages[0]["math_regions"].index(region))
    assert before["nodes"][key]["value"] == region
    assert after["nodes"][key]["status"] == "FROZEN"
    assert after["nodes"]["document:audit"]["status"] == "FROZEN"


@pytest.mark.parametrize("clause,probability", [
    ("when first heads unless second tails", "1/4"),
    ("if first heads except when second tails", "1/4"),
    ("iff (first heads except when second tails)", "1/4"),
    ("iff (first heads only if second tails)", "3/4"),
    ("iff first heads except when second tails", None),
    ("iff first heads only if second tails", None),
])
def test_decision_scope_and_grouped_implication(clause, probability):
    prompt = f"Flip two independent fair coins. Accept {clause}."
    reading = read_rule(prompt)
    assert reading.get("probability") == probability
    assert (reading["status"] == "MEASURED") == (probability is not None)
    if probability is None:
        assert prompt[slice(*reading["unparsed_span"])] == reading["unparsed_residual"]


def test_ingest_carries_alternatives_without_replacing_the_original(tmp_path):
    pdf = pytest.importorskip("pymupdf")
    from paperstudio.ingest.pdf import ingest_pdf

    path = tmp_path / "closure.pdf"
    with pdf.open() as doc:
        page = doc.new_page()
        page.insert_text((120, 140), "T=g", fontsize=14)
        x = 120 + pdf.get_text_length("T=", fontsize=14)
        page.draw_line((x, 129), (x + pdf.get_text_length("g", fontsize=14), 129), width=.4)
        doc.save(path)
    result = ingest_pdf(path)
    node, = [n for n in result.nodes if n.metadata.get("math_candidates")]
    assert node.text == "T=g"
    candidate, = node.metadata["math_candidates"]
    assert candidate["latex"] == r"T=\overline{g}"
    assert node.metadata["docgraph_object_id"] in candidate["object_ids"]
    assert result.objects[result.files[0].id] == path.read_bytes()


def test_unsupported_transform_and_relation_change_name_the_offending_tokens():
    expression = "The loss is the median of absolute errors."
    obj, receipt = read_objective(expression)
    assert obj is None and "median" in receipt["reason"]
    assert expression[slice(*receipt["error_span"])] == "median"
    before, after = r"\alpha \geq 0", r"\alpha > 0"
    change, = check_math_integrity(before, after)["relation_changes"]
    assert before[slice(*change["reference"]["span"])] == r"\geq"
    assert after[slice(*change["observed"]["span"])] == ">"
    assert "relation_changes" not in check_math_integrity(before, r"\alpha ≥ 0")
