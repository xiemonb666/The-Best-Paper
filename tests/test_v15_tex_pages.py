"""Small text-layer PDFs for conservative source-to-page localization."""

from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from paperstudio.ingest.tex_metrics import analyze_tex_tree
from paperstudio.ingest.tex_pages import bind_pages
from paperstudio.manuscript.binding import bind_tree


def _pdf(*pages, invisible=False):
    # Use the required PDF backend so this works with all optional engines absent.
    writer = PdfWriter()
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    for lines in pages:
        page = writer.add_blank_page(width=610, height=790)
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
        })
        stream = DecodedStreamObject()
        content = ["BT /F1 12 Tf 64 730 Td 20 TL"]
        if invisible:
            content.append("3 Tr")
        for line in lines:
            content.append(f"<{line.encode('ascii').hex()}> Tj T*")
        stream.set_data(("\n".join(content) + "\nET").encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def _measure(tex, **extras):
    files = {"draft.tex": tex.encode(), **extras}
    return analyze_tex_tree(Path("."), "draft.tex", files=files), files


def _rows(report, kind):
    return [r for r in report["drilldown"] if r["kind"] == kind]


def test_unique_evidence_for_text_inline_and_derivation_rows_with_visible_tags():
    report, tree = _measure(r"""\begin{document}
\section{Ablation under rain}
Rain changes the measured cloud boundary.
\input{system}
The predicted width is $a + b = 257$.
\end{document}""", **{"system.tex": rb"""\begin{align}
u &= x + 153\label{eq:a} \\
v &= y + 254\tag{E}
\end{align}"""})
    pdf = _pdf(
        ["1. Ablation under rain", "Rain changes the measured", "cloud boundary."],
        ["u = x + 153       (1)", "v = y + 254       (E)", "The predicted width is a + b = 257."],
    )
    original = deepcopy(report)
    result = bind_pages(report, tree, pdf)
    assert report == original and report["regions"] == result["regions"]
    assert result["page_binding"]["pdf_sha256"] == sha256(pdf).hexdigest()
    assert result["page_binding"]["page_count"] == 2
    assert result["page_binding"]["status"] == "VERIFIED"
    assert result["section_details"][0]["page"] == 1
    assert [r["page"] for r in _rows(result, "prose_words")] == [1, 2]
    for kind in ("display_environment", "numbered_equation", "equation_line", "inline_math"):
        assert _rows(result, kind)
        assert all(r["page"] == 2 and r["page_evidence"]["status"] == "VERIFIED"
                   for r in _rows(result, kind))
    assert [r["page_evidence"]["pdf_text_line"] for r in _rows(result, "equation_line")] == [1, 2]


def test_repeated_page_content_and_short_math_are_unresolved_even_when_near_a_heading():
    report, files = _measure(r"""\section{Unusual evidence}
This repeated sentence appears near both figures.
\[x=1\] $x$""")
    repeated = ["This repeated sentence appears near both figures.", "x = 1"]
    result = bind_pages(report, files, _pdf(["Unusual evidence", *repeated], repeated))
    assert result["section_details"][0]["page"] == 1
    assert result["page_binding"]["resolved"] == 1
    for kind in ("equation_line", "display_environment", "inline_math", "prose_words"):
        row, = _rows(result, kind)
        assert row["page"] is None and row["page_evidence"]["reason"]
    assert _rows(result, "equation_line")[0]["page_evidence"]["reason"] == "ambiguous_pdf_match"


def test_repeated_include_and_changed_operator_can_never_borrow_a_page():
    report, files = _measure(r"\input{repeat}\input{repeat}\[a + b = 77\]",
                             **{"repeat.tex": rb"\[b=89\]"})
    result = bind_pages(report, files, _pdf(["b = 89", "a - b = 77"]))
    assert all(r["page"] is None for r in result["drilldown"])
    assert [r["page_evidence"]["reason"] for r in _rows(result, "equation_line")] == [
        "repeated_source", "repeated_source", "not_found"]


def test_display_spanning_pages_has_only_individual_row_locations():
    report, files = _measure(r"\begin{align}a &= 317 \\ b &= 412\end{align}")
    result = bind_pages(report, files, _pdf(["a = 317 (1)"], ["b = 412 (2)"]))
    assert [r["page"] for r in _rows(result, "equation_line")] == [1, 2]
    assert [r["page"] for r in _rows(result, "numbered_equation")] == [1, 2]
    display, = _rows(result, "display_environment")
    assert display["page"] is None
    assert display["page_evidence"]["reason"] == "multiple_display_pages"


@pytest.mark.parametrize("pdf", [b"not a PDF", _pdf([]), _pdf(["Unrelated body text."])])
def test_bad_or_replaced_pdf_clears_stale_page_evidence(pdf):
    report, files = _measure(r"\section{Climate measurements}The river moves north.")
    current = bind_pages(report, files, _pdf(["Climate measurements", "The river moves north."]))
    assert current["page_binding"]["resolved"] == 2
    updated = bind_pages(current, files, pdf)
    assert updated["page_binding"]["status"] == "REVIEW_REQUIRED"
    assert updated["page_binding"]["resolved"] == 0
    assert all(r["page"] is None for r in updated["drilldown"] + updated["section_details"])
    assert current["section_details"][0]["page"] == 1


def test_stale_tree_and_unknown_control_do_not_create_precise_locations():
    report, files = _measure(r"Clouds arrive on Tuesday.\[\alien{x}=123\]")
    report["analysis_binding"] = bind_tree(files)
    pdf = _pdf(["Clouds arrive on Tuesday.", "x = 123"])
    fresh = bind_pages(report, files, pdf)
    assert fresh["page_binding"]["resolved"] == 1
    assert _rows(fresh, "equation_line")[0]["page"] is None
    stale = bind_pages(fresh, files | {"extra.tex": b"An added source."}, pdf)
    assert stale["page_binding"]["resolved"] == 0
    assert stale["page_binding"]["reason"] == "source_binding_mismatch"


@pytest.mark.parametrize(("tex", "pages"), [
    (r"\[x=1\]", [["x = 1"], ["Another expression x = 1 occurs here."]]),
    (r"$a + b = 123$", [["The value is a+b=123+4."]]),
    (r"\[x=1\] $x=1$", [["x = 1"]]),
    (r"\[x=1\]", [["x = 1", "x = 1"]]),
])
def test_duplicates_and_proper_subexpressions_abstain(tex, pages):
    report, files = _measure(tex)
    result = bind_pages(report, files, _pdf(*pages))
    assert not result["page_binding"]["resolved"]
    assert all(r["page"] is None for r in result["drilldown"])


def test_invisible_text_cannot_bind_a_page():
    report, files = _measure("Visible clouds have bright borders.")
    result = bind_pages(report, files, _pdf(["Visible clouds have bright borders."], invisible=True))
    assert result["page_binding"]["reason"] == "pdf_text_unavailable"
    assert result["page_binding"]["resolved"] == 0


@pytest.mark.parametrize("variant", ["agreement", "different_page", "different_operator", "unavailable"])
def test_unmapped_glyphs_require_independent_span_agreement(monkeypatch, variant):
    from paperstudio.ingest import tex_pages

    report, files = _measure(r"\section{Result} \[a=318\] \[ab=942\]")
    first = ["1. Result\na = 318", "a\ufffdb = 942"]
    second = ["1. Result\na = 318", "ab = 942"]
    if variant == "different_page":
        second.reverse()
    elif variant == "different_operator":
        second[0] = "1. Result\na < 318"

    def independent(pdf, count):
        assert count == 2
        if variant == "unavailable":
            raise RuntimeError("Missing second reader")
        return second

    monkeypatch.setattr(tex_pages, "_extract", lambda pdf: first)
    monkeypatch.setattr(tex_pages, "_independent_pages", independent)
    result = bind_pages(report, files, b"synthetic")
    assert result["page_binding"]["status"] == "REVIEW_REQUIRED"
    assert result["page_binding"]["unmapped_glyph_pages"] == [2]
    a, b = _rows(result, "equation_line")
    assert b["page"] is None
    if variant == "agreement":
        assert a["page"] == a["page_evidence"]["corroboration"]["page"] == 1
    else:
        assert a["page"] is None
    assert _rows(result, "section")[0]["page"] == (1 if variant in {"agreement", "different_operator"} else None)


def test_independent_page_reader_handles_visible_and_invisible_text():
    pytest.importorskip("pymupdf")
    from paperstudio.ingest.tex_pages import _independent_pages

    assert "Sampling" in _independent_pages(_pdf(["Sampling"], ["Estimates"]), 2)[0]
    with pytest.raises(ValueError, match="Invisible"):
        _independent_pages(_pdf(["Sampling"], invisible=True), 1)


def _project(tmp_path):
    from paperstudio.models import PatchOp, Proposal
    from paperstudio.service import PaperStudioService

    svc = PaperStudioService()
    src = tmp_path / "draft.tex"
    src.write_bytes(rb"""\begin{document}
\section{Battery scheduling}
The intervals occupy  distinct slots.
\begin{equation}u = x + 153\end{equation}
\end{document}""")
    pid = svc.open_project(src, tmp_path / "sandbox.paperproject").id
    node = next(n for n in svc.get_state(pid).nodes if "intervals" in n.text)
    op = PatchOp(op="replace", anchor=node.anchor, new_text=node.text.replace("  ", " "))
    svc.add_proposals(pid, [Proposal(id="spacing", suggested_ops=[op])])
    return svc, pid


def _compile(files, paths, entry, dest, **options):
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(_pdf(["1. Battery scheduling", "The intervals occupy distinct slots."], ["u = x + 153 (1)"]))
    return "compiled", "Synthetic deterministic compiler"


@pytest.mark.parametrize("event", ["read", "approve", "reject", "change_source"])
def test_compiler_merges_only_decisions_with_unchanged_inputs(tmp_path, monkeypatch, event):
    from paperstudio.service import PaperStudioService
    from paperstudio.storage import VersionConflict

    svc, pid = _project(tmp_path)
    other = PaperStudioService()
    root = Path(svc.get_state(pid).project.project_dir)
    other.load_project(root)
    events = []

    def concurrent(*args, **kwargs):
        if not events:
            if event == "read":
                st = other.set_reading_status(pid, "spacing", "reviewed")
            elif event == "change_source":
                st = other.sync_external_source(pid, {"draft.tex": b"New experiment."})
            else:
                st = other.decide_proposal(pid, "spacing", "accept" if event == "approve" else "reject")
            events.append(st.project.version)
        return _compile(*args, **kwargs)

    monkeypatch.setattr("paperstudio.service.compile_latex_to_pdf", concurrent)
    if event in {"reject", "change_source"}:
        with pytest.raises(VersionConflict):
            svc.compile_preview_pdf(pid)
        st = svc.get_state(pid)
        assert st.project.version == events[0] and not st.revised_pdf_sha256
        assert not (root / "artifacts/pdf/revised.pdf").exists()
        return
    st, status, _ = svc.compile_preview_pdf(pid)
    assert status == "compiled" and st.project.version == events[0] + 1
    assert st.proposals[0].reading_status == ("reviewed" if event == "read" else "unread")
    assert st.proposals[0].author_decision == ("accepted" if event == "approve" else "pending")
    assert not st.revised_pdf_stale
    metrics = svc.project_metrics(pid)
    for side in ("original", "revised"):
        report = metrics[side]
        assert report["page_binding"]["pdf_sha256"]
        assert _rows(report, "equation_line")[0]["page"] == 2
        assert _rows(report, "section")[0]["page"] == 1
    wrong_mode = svc.project_metrics(pid, mode="accepted")["revised"]
    assert wrong_mode["page_binding"]["reason"] == "no_verified_rendering"
    assert all(r["page"] is None for r in wrong_mode["drilldown"])
    svc.decide_proposal(pid, "spacing", "reject")
    assert svc.project_metrics(pid)["revised"]["page_binding"]["resolved"] == 0


def test_read_only_assessment_can_reuse_but_never_publish_or_compile(tmp_path, monkeypatch):
    from paperstudio.v8 import materialize

    svc, pid = _project(tmp_path)
    monkeypatch.setattr(materialize, "compile_latex_to_pdf", _compile)
    initial = svc.assess_candidate(pid, compile_pdf=True)
    assert initial.compilation_status == "COMPLETE"
    record = tmp_path / "sandbox.paperproject/artifacts/v8/accepted-reject.json"
    saved = record.read_bytes()

    def forbidden(*args, **kwargs):
        pytest.fail("Read-only assessment attempted to compile or publish")

    monkeypatch.setattr(materialize, "_record_render", forbidden)
    monkeypatch.setattr(materialize, "compile_latex_to_pdf", forbidden)
    read = svc.assess_candidate(pid, compile_pdf=True, reviewed_hash=initial.candidate_hash, read_only=True)
    assert read.candidate_hash == initial.candidate_hash and read.compilation_status == "COMPLETE"
    svc.decide_proposal(pid, "spacing", "accept")
    for candidate in (initial.candidate_hash, "f" * 64, None):
        stale = svc.assess_candidate(pid, compile_pdf=True, reviewed_hash=candidate, read_only=True)
        assert stale.compilation_status == "FAILED" and not stale.verified_eligible
        assert stale.candidate_hash != initial.candidate_hash
        assert any(b.code == "rendering_unverified" for b in stale.blocking_reasons)
        assert record.read_bytes() == saved


def test_decisions_and_scientific_waivers_are_orthogonal(tmp_path):
    from paperstudio.models import PatchOp, ProjectState, Proposal
    from paperstudio.service import PaperStudioService

    src = tmp_path / "account.md"
    src.write_bytes(b"The approach improved loss.")
    svc = PaperStudioService()
    pid = svc.open_project(src).id
    anchor = svc.get_state(pid).nodes[0].anchor
    op = PatchOp(op="replace", anchor=anchor, new_text="The approach did not improve loss.")
    st = svc.add_proposals(pid, [Proposal(id="negation", suggested_ops=[op])])
    assert st.proposals[0].preview_status == "included"
    assert st.proposals[0].author_decision == "pending"
    assert st.signoffs_top == 0
    signed = svc.acknowledge_proposal(pid, "negation", "Rechecked the evaluation.")
    assert signed.proposals[0].author_decision == "pending"
    assert signed.proposals[0].author_signoff and signed.signoffs_top == 1
    assert signed.proposals[0].verification_status != "PROVED_BY_DETERMINISTIC_CHECK"
    assert ProjectState.model_validate({**signed.model_dump(), "signoffs_top": 0}).signoffs_top == 1
    approved = svc.decide_proposal(pid, "negation", "accept")
    assert approved.proposals[0].author_decision == "accepted"
    assert approved.signoffs_top == svc.get_export_preflight(pid)["signoffs_top"] == 1
    rejected = svc.decide_proposal(pid, "negation", "reject")
    assert rejected.signoffs_top == 0 and rejected.proposals[0].author_decision == "rejected"
    assert rejected.proposals[0].preview_status == "excluded"
    assert svc.undo(pid).signoffs_top == 1 and svc.redo(pid).signoffs_top == 0
