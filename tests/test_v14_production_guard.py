"""Production regressions using only authored text and synthetic PDF streams."""

from hashlib import sha256

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from paperstudio.guard import guard_change, validate_merged
from paperstudio.ingest import pdf
from paperstudio.models import Project, ProjectState, SourceFile


@pytest.mark.parametrize(("source", "edit"), [
    ("A may work. B may fail.", "A works. B may fail."),
    ("A may work. B may fail.", "A may work. B fails."),
    ("A may improve and B may fail.", "A improves and B may fail."),
])
def test_single_hedge_loss_is_reviewable_before_joint_validation(source, edit):
    report = guard_change(source, edit)
    assert report.status == "WARN"
    assert [c.code for c in report.checks] == ["certainty_drift"]


@pytest.mark.parametrize(("source", "edit", "code"), [
    ("A may work. B may fail.", "A works. B fails.", "certainty_drift"),
    ("A causes B. C is associated with D.", "A causes B. C causes D.", "causality_drift"),
    ("A causes B. C correlates with D.", "A causes B. C causes D.", "causality_drift"),
    ("A succeeds or B fails.", "A succeeds or B succeeds.", "negation_drift"),
    ("It is true that B fails.", "It is true that B succeeds.", "negation_drift"),
    ("A holds iff B fails.", "A holds iff B succeeds.", "negation_drift"),
    ("A holds. B works.", "A fails and this is not general. B works.", "negation_drift"),
    ("A holds if X fails.", "A holds if X succeeds.", "negation_drift"),
    ("A holds iff X holds.", "A holds.", "condition_drift"),
    ("A holds iff X holds.", "A holds if X holds.", "condition_drift"),
    ("A holds if X holds.", "A holds only if X holds.", "condition_drift"),
    ("A holds if X holds.", "A holds iff X holds.", "condition_drift"),
    ("A holds if X holds.", "A holds if X or Y holds.", "condition_drift"),
    ("A holds or B fails.", "A holds and B fails.", "condition_drift"),
    ("A works if X and Y or Z.", "A works if X or Y and Z.", "condition_drift"),
    ("A works if (X and Y) or Z.", "A works if X and (Y or Z).", "condition_drift"),
    ("A holds if X holds and Y works.", "Y works and A holds if X holds.", "condition_drift"),
    ("A holds if X exceeds 0.4 or Y works.", "A holds if X exceeds 0.4.", "condition_drift"),
    ("A holds if X exceeds 0.4\nor Y works.", "A holds if X exceeds 0.4.", "condition_drift"),
    ("If X holds, A converges. If Y holds, B converges.",
     "If Y holds, A converges. If X holds, B converges.", "condition_drift"),
    ("A converges if X holds. B converges if Y holds.",
     "A converges if Y holds. B converges if X holds.", "condition_drift"),
    ("Keep exactly two groups and at most three trials.",
     "Keep exactly two groups and at least three trials.", "operator_drift"),
    ("Keep exactly two groups and at most three trials.",
     "Keep exactly two groups and at most four trials.", "operator_drift"),
    ("Keep exactly twenty-one trials.", "Keep exactly twenty-two trials.", "operator_drift"),
    ("Keep the groups.", "Keep exactly two groups.", "operator_drift"),
])
def test_a_retained_clause_cannot_license_a_changed_one(source, edit, code):
    report = guard_change(source, edit)
    assert report.change_class == "UNSUPPORTED_DRIFT"
    check = next(c for c in report.checks if c.code == code and c.status == "BLOCK")
    assert check.details["before_tokens"] or check.details["after_tokens"]


@pytest.mark.parametrize(("source", "edit"), [
    ("A may work. B may fail.", "B may fail. A may work."),
    ("A holds iff X succeeds.", "A holds if and only if X succeeds."),
    ("A holds if X and Y hold.", "A holds if Y and X hold."),
    ("A holds if X and Y hold.", "A holds if (X and Y) hold."),
    ("A holds if X holds\n\nNotes and examples.", "A holds if X holds\n\nExamples."),
    ("If X holds, A converges. If Y holds, B converges.",
     "If Y holds, B converges. If X holds, A converges."),
    ("X causes Y. A is associated with B.", "A is associated with B. X causes Y."),
    ("X causes Y. A is associated with B.", "X causes Y. A correlates with B."),
    ("A holds. `B fails.`", "A holds. `B succeeds.`"),
    ("Keep at most three trials and exactly two groups.",
     "Keep exactly two groups and at most three trials."),
])
def test_unmodified_bindings_still_pass(source, edit):
    assert guard_change(source, edit).status == "PASS"


def test_merged_manuscript_checks_the_second_disjunct():
    source = b"A succeeds or B fails."
    path = "paper.md"
    state = ProjectState(
        project=Project(name="Example", project_dir=".", entrypoint=path, format="markdown"),
        files=[SourceFile(id=path, path=path, sha256=sha256(source).hexdigest(), size_bytes=len(source))],
    )
    review = validate_merged(state, {path: source}, {path: b"A succeeds or B succeeds."})
    assert any(c.code == "negation_drift" and c.status == "BLOCK" for c in review.checks)


def _write_pdf(path, pages):
    writer = PdfWriter()
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    for rows in pages:
        page = writer.add_blank_page(width=600, height=800)
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
        })
        stream = DecodedStreamObject()
        stream.set_data(b"".join(
            f"BT /F1 12 Tf {x} {800 - y} Td ({text}) Tj ET\n".encode("ascii") for x, y, text in rows
        ))
        page.replace_contents(stream)
    writer.write(path)


def test_pypdf_margin_filter_preserves_wrapped_threshold_and_body_occurrence(tmp_path, monkeypatch):
    monkeypatch.setattr(pdf, "_pymupdf", lambda: None)
    path = tmp_path / "synthetic.pdf"
    _write_pdf(path, [[
        (40, 80, "The effect holds only above"), (40, 110, "123"), (40, 130, "samples."),
        (245, 155, "Threshold"), (240, 170, "120"), (240, 190, "observations."),
        (40, 220, "120"), (40, 240, "121"), (40, 260, "122"),
        (300, 360, "007"), (300, 520, "008"),
    ]])
    result = pdf.ingest_pdf(path)
    lines = [line for node in result.nodes for line in node.text.splitlines()]
    assert lines == ["The effect holds only above", "123", "samples.", "Threshold",
                     "120", "observations.", "007", "008"]
    assert result.objects[result.files[0].id] == path.read_bytes()
    for node in result.nodes:
        anchor = node.anchor
        data = result.objects[anchor.source_file_id]
        assert data[anchor.byte_start:anchor.byte_end].decode() == node.text
        assert anchor.original_span_sha256 == sha256(node.text.encode()).hexdigest()


def test_header_removal_uses_visiting_order_instead_of_first_equal_text(tmp_path, monkeypatch):
    monkeypatch.setattr(pdf, "_pymupdf", lambda: None)
    path = tmp_path / "example.pdf"
    rows = [(40, 120, "The condition is"), (40, 145, "Independent trials"),
            (40, 170, "across groups."), (40, 40, "Independent trials")]
    _write_pdf(path, [rows, rows])
    result = pdf.ingest_pdf(path)
    assert [line for node in result.nodes for line in node.text.splitlines()] == [
        "The condition is", "Independent trials", "across groups.",
    ] * 2
