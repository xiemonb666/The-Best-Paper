"""Required statements have their own prose and restrict all descendant blocks."""

import pytest

from paperstudio.ingest import ingest_markdown
from paperstudio.manuscript.venue_audit import V11AuditRequest, audit_project_venue
from paperstudio.service import PaperStudioService
from paperstudio.venue import VENUE_POLICIES, audit_venue_compliance


_ICML = VENUE_POLICIES["icml_2026_initial"]
_ACL = VENUE_POLICIES["acl_2026_long_initial"]
_PROSE = (
    "Our measurements cover only one site and one time period. Independent teams "
    "should assess the impact of sampling bias before applying these findings to "
    "other populations or clinical settings."
)
_TABLE = "| Cohort | Size |\n| :--- | ---: |\n| A | 10 |"


@pytest.mark.parametrize("first", ["# Impact Statement", "Impact Statement\n===", "Impact Statement\n---"])
@pytest.mark.parametrize("following", ["## Discussion", "Discussion\n===", "Discussion\n---"])
def test_empty_statement_never_borrows_prose_from_following_heading(first, following):
    paper = f"{first}\n\n{following}\n{_PROSE}"
    report = audit_venue_compliance(_ICML, paper)
    assert report.status == "FAIL"
    assert report.checked_mandatory_sections["Impact Statement"] == "EMPTY_OR_STUB (0w < 15w)"
    assert report.findings[0].evidence == ""
    assert audit_venue_compliance(_ICML, f"{first}\n{_PROSE}\n{following}").status == "PASS"


def test_setext_levels_spans_and_accepted_project_audit(tmp_path):
    source = tmp_path / "study.md"
    source.write_bytes((
        "\ufeffStudy\r\n=====\r\nImpact Statement\r\n  ---  \r\n"
        "Discussion\r\n---\r\n" + _PROSE
    ).encode())
    title, impact, discussion, paragraph = ingest_markdown(source).nodes
    assert [node.metadata["level"] for node in (title, impact, discussion)] == [1, 2, 2]
    assert impact.parent_id == discussion.parent_id == title.id
    assert impact.text == "Impact Statement\r\n  ---  "
    assert paragraph.parent_id == discussion.id
    service = PaperStudioService()
    project = service.open_project(source, tmp_path / "study.paperproject")
    result = audit_project_venue(service, project.id, V11AuditRequest())["compliance"]
    assert result["checked_mandatory_sections"]["Impact Statement"].startswith("EMPTY_OR_STUB (0w")


def test_setext_order_and_opaque_examples():
    examples = "~~~md\nImpact Statement\n===\n" + _PROSE + "\n~~~\n"
    assert audit_venue_compliance(_ICML, examples).checked_mandatory_sections["Impact Statement"] == "MISSING"
    paper = f"References\n---\n{examples}\nImpact Statement\n---\n{_PROSE}"
    report = audit_venue_compliance(_ICML, paper)
    assert report.checked_mandatory_sections["Impact Statement"] == "ORDER_VIOLATION"


def test_unmarked_references_do_not_supply_statement_prose():
    paper = f"Impact Statement\n===\n\nReferences\n{_PROSE}"
    report = audit_venue_compliance(_ICML, paper)
    assert report.checked_mandatory_sections["Impact Statement"].startswith("EMPTY_OR_STUB (0w")


def test_tex_metadata_does_not_fall_back_to_plain_text_matching():
    paper = "\\caption{\n\\section*{Impact Statement}\n" + _PROSE + "}"
    report = audit_venue_compliance(_ICML, paper)
    assert report.checked_mandatory_sections["Impact Statement"] == "MISSING"


@pytest.mark.parametrize("item", [_TABLE, "![Panel](panel.png)"])
def test_markdown_disallows_nested_displays_but_stops_at_peer_sections(item):
    root = f"Limitations\n===\n{_PROSE}\nSampling\n---\n#### Demographics\n"
    blocked = audit_venue_compliance(_ACL, root + item)
    assert blocked.status == "FAIL"
    assert "LIMITATIONS_CONTAINS_FLOATS" in {f.code for f in blocked.findings}
    assert blocked.checked_mandatory_sections["Limitations"] != "PASS"
    assert audit_venue_compliance(_ACL, root + "Appendix\n===\n" + item).status == "PASS"
    assert audit_venue_compliance(_ACL, root + "~~~md\n" + item + "\n~~~").status == "PASS"


@pytest.mark.parametrize("env", ["table", "figure*"])
@pytest.mark.parametrize("body", ["", _PROSE])
def test_tex_limitations_restrict_all_descendants_even_when_stubbed(env, body):
    root = r"\section*{Limitations}" + body + r"\subsection[Short]{Coverage}\subsubsection*{Samples}"
    display = rf"\begin{{{env}}}Data.\end{{{env}}}"
    report = audit_venue_compliance(_ACL, root + display)
    assert report.status == "FAIL"
    assert "LIMITATIONS_CONTAINS_FLOATS" in {f.code for f in report.findings}
    if not body:
        assert "STUB_MANDATORY_LIMITATIONS" in {f.code for f in report.findings}


@pytest.mark.parametrize("boundary", [r"\section{Discussion}", r"\appendix", r"\bibliography{refs}"])
def test_tex_float_in_later_peer_or_after_document_boundary_is_outside_limitations(boundary):
    root = r"\section{Limitations}" + _PROSE + r"\subsection{Coverage}"
    display = r"\begin{table*}Data.\end{table*}"
    paper = root + r"\iffalse " + display + r"\fi" + boundary + display
    assert audit_venue_compliance(_ACL, paper).status == "PASS"


def test_accepted_tex_inherits_limitations_across_input_files(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    main = source / "main.tex"
    main.write_text(
        r"\begin{document}\section{Conclusion}Done.\section{Limitations}"
        + _PROSE + r"\input{coverage}\end{document}",
        encoding="utf-8",
    )
    (source / "coverage.tex").write_text(
        r"\subsection{Coverage}\begin{table}Data.\end{table}", encoding="utf-8",
    )
    service = PaperStudioService()
    project = service.open_project(main, tmp_path / "study.paperproject", source_bundle=True)
    request = V11AuditRequest(venue=_ACL.policy_id, save_snapshot=False)
    report = audit_project_venue(service, project.id, request)["compliance"]
    assert report["status"] == "FAIL"
    assert "LIMITATIONS_CONTAINS_FLOATS" in {f["code"] for f in report["findings"]}
