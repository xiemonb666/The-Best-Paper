"""End-to-end metamorphic tests. No expected labels come from external fixtures."""

from fractions import Fraction
import json
import os
from pathlib import Path

import pytest

from paperstudio.docgraph.blind_adapter import predict_pdf, read_rule, run

pdf = pytest.importorskip("pymupdf")
pytest.importorskip("cv2")


def _trial(*, reverse=False, swap=False, predicate="exactly", duplicate=False):
    with pdf.open() as doc:
        page = doc.new_page(width=595, height=790)
        rows = [
            (45, 62, "Testing measurement invariance in an assignment", 16),
            (45, 106, "1 Protocol", 14),
            (45, 132, "For a trial, square the distance between values. Average over all trials.", 11),
            (45, 156, f"Toss four independent fair coins. Accept iff {predicate} three heads.", 11),
            (45, 412, "Figure 7. Each segment joins two values.", 10),
            (45, 432, "All endpoints carry the observed measurement.", 10),
            (45, 478, "2 Results", 14),
            (45, 513, "The assignment changes with the interven-", 11),
            (45, 752, "Footnote code 637 is reserved for this page.", 8),
        ]
        for index, x in enumerate((133, 390)):
            name = "a" if not index or duplicate else "b"
            rows.append((x - 55, 237, f"({name})", 12))
            for i, y in enumerate((270, 354)):
                rows += [(x - 36, y + 4, ["2.5", "6.5"][i], 11),
                         (x + 124, y + 4, ["2", "7"][i], 11)]
                end = (x + 110, 624 - y if bool(index) != swap else y)
                page.draw_line((x, y), end, width=1.6)
                page.draw_circle(end, 3, fill=(0, 0, 0))
        for x, y, word, size in (reversed(rows) if reverse else rows):
            page.insert_text((x, y), word, fontsize=size)
        page = doc.new_page(width=595, height=790)
        page.insert_text((45, 75), "tion used in this study.", fontsize=11)
        page.insert_text((45, 752), "Footnote code 637 is reserved for this page.", fontsize=8)
        return doc.tobytes()


@pytest.mark.parametrize("reverse", [False, True])
def test_adapter_uses_real_labels_and_strokes_in_both_stream_orders(reverse):
    data, evidence = predict_pdf(_trial(reverse=reverse))
    assert data["sections"] == ["Protocol", "Results"]
    assert data["joined_word"] == "intervention"
    assert data["footer_code_in_body"] is False
    assert data["caption"].endswith("observed measurement.")
    assert data["targets_a"] == [2, 7]
    assert data["targets_b"] == [7, 2]
    assert data["lower_loss"] == "a"
    assert Fraction(data["loss_a"]) == Fraction(1, 4)
    assert Fraction(data["loss_b"]) == Fraction(81, 4)
    assert Fraction(data["accept_probability"]) == Fraction(1, 4)
    assert all(p["vector_edges"] and p["pixel_edges"] for p in evidence["panels"])
    assert not evidence["abstentions"]


def test_semantic_mutations_change_only_dependent_fields():
    base, _ = predict_pdf(_trial())
    swapped, trace = predict_pdf(_trial(swap=True))
    relaxed, _ = predict_pdf(_trial(predicate="at least"))
    assert swapped["lower_loss"] == "b"
    assert swapped["targets_b"] == base["targets_a"]
    assert trace["panels"][1]["calculation"]["squared_distances"] == ["1/4", "1/4"]
    assert {k for k in base if base[k] != relaxed[k]} == {"accept_rule", "accept_probability"}
    assert Fraction(relaxed["accept_probability"]) == Fraction(5, 16)
    assert read_rule("Toss four biased coins. Accept iff exactly three heads.").get("reason")
    ambiguous, raw = predict_pdf(_trial(duplicate=True))
    assert ambiguous["targets_a"] is None and ambiguous["lower_loss"] is None
    assert raw["status"] == "EVIDENCE_CONFLICT"


@pytest.mark.parametrize("text", [
    "Toss two independent fair coins. Do not accept if exactly one head.",
    "Never toss two independent fair coins. Accept if exactly one head.",
    "Toss two independent fair coins. Accept if exactly one head. Accept if at least two heads.",
])
def test_negation_and_competing_clauses_require_abstention(text):
    assert "probability" not in read_rule(text)


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_rendered_endpoint_uses_the_same_coordinates_across_rotations(rotation):
    from paperstudio.docgraph.numeric_labels import read_endpoint

    with pdf.open() as doc:
        native = doc.new_page(width=400, height=180)
        native.insert_text((325, 84), "7", fontsize=12)
        bitmap = native.get_pixmap(matrix=pdf.Matrix(3, 3))
        scan = doc.new_page(width=400, height=180)
        scan.insert_image(scan.rect, pixmap=bitmap)
        scan.set_rotation(rotation)
        receipt = read_endpoint(scan, (306, 80), 1, 105, 57)
        assert receipt["backend"] == "rendered_digit_matching"
        assert receipt["value"] == "7"


def test_only_pdf_inputs_and_separate_outputs(tmp_path):
    blind = tmp_path / "inputs"
    blind.mkdir()
    (blind / "test.pdf").write_bytes(_trial())
    (blind / "ignore.txt").write_text("invalid")
    pred, raw = tmp_path / "pred.json", tmp_path / "receipts.json"
    with pytest.raises(ValueError):
        run(blind, blind / "unsafe.json", raw)
    with pytest.raises(ValueError):
        run(blind, pred, pred)
    result = run(blind, pred, raw)
    assert result == {"documents": 1, "abstentions": 0, "conflicts": 0}
    assert list(json.loads(raw.read_text(encoding="utf-8"))) == ["test.pdf"]


@pytest.mark.skipif(not os.getenv("PAPERSTUDIO_BLIND_DIR"), reason="external blind PDF directory")
def test_external_blind_evidence_consistency(tmp_path):
    directory = Path(os.environ["PAPERSTUDIO_BLIND_DIR"])
    pred, raw = tmp_path / "predictions.json", tmp_path / "raw_evidence.json"
    result = run(directory, pred, raw)
    assert not result["abstentions"] and not result["conflicts"]
    rows = json.loads(raw.read_text(encoding="utf-8"))
    answers = json.loads(pred.read_text(encoding="utf-8"))
    assert rows.keys() == answers.keys()
    for key, receipt in rows.items():
        for panel in receipt["panels"]:
            result = panel["calculation"]
            expected = sum((Fraction(row["input"]["value"]) - Fraction(row["target"]["value"]))**2
                           for row in result["rows"]) / len(result["rows"])
            assert expected == Fraction(answers[key]["loss_" + panel["name"]["label"]])
