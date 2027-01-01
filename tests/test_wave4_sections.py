"""Only visible statement prose counts, and styling cannot close a section."""

import json

import pytest

from paperstudio.ingest import ingest_markdown
from paperstudio.manuscript.venue_audit import (
    V11AuditRequest,
    _snapshot_digest,
    audit_project_venue,
    read_current_venue_audit,
)
from paperstudio.service import PaperStudioService
from paperstudio.venue import VENUE_POLICIES, audit_venue_compliance


_ICML = VENUE_POLICIES["icml_2026_initial"]
_ACL = VENUE_POLICIES["acl_2026_long_initial"]
_PROSE = (
    "Our study covers one site in a single season. Independent teams should repeat "
    "the analysis in other populations before using our findings to set clinical guidelines."
)


@pytest.mark.parametrize("heading", ["## Impact Statement", "Impact Statement\n===", "Impact Statement"])
@pytest.mark.parametrize("hidden", [
    f"<!-- {_PROSE} -->",
    f"<!--\n{_PROSE}\n-->",
    f"<!-- first --> <!-- {_PROSE} -->",
    f"<!-- {_PROSE}",
])
def test_comments_cannot_supply_required_words(heading, hidden):
    report = audit_venue_compliance(_ICML, f"{heading}\n{hidden}")
    assert report.checked_mandatory_sections["Impact Statement"] == "EMPTY_OR_STUB (0w < 15w)"
    assert report.findings[0].evidence == ""


@pytest.mark.parametrize("prefix", ["- Brief.", "[^1]: Note."])
def test_indented_prose_continuations_cannot_count_comments(prefix):
    paper = f"# Impact Statement\n{prefix}\n    <!-- {_PROSE} -->"
    report = audit_venue_compliance(_ICML, paper)
    assert report.status == "FAIL"
    assert report.findings[0].evidence == prefix


@pytest.mark.parametrize("subheading", ["## Discussion", "Discussion\n---"])
def test_subsection_after_multiline_comment_keeps_its_own_prose(subheading):
    hidden = "<!--\n~~~md\n# References\n\\section{Impact Statement}\n" + _PROSE + "\n-->"
    paper = f"# Impact Statement\nBrief. <!-- {_PROSE} -->\n{hidden} {subheading}\n{_PROSE}"
    report = audit_venue_compliance(_ICML, paper)
    assert report.checked_mandatory_sections["Impact Statement"] == "EMPTY_OR_STUB (1w < 15w)"
    assert report.findings[0].evidence == "Brief."


def test_hidden_headings_images_and_reference_boundaries_are_ignored():
    fake = "<!--\n# References\n# Impact Statement\n" + _PROSE + "\n![hidden](example.png)\n-->"
    assert audit_venue_compliance(_ICML, fake).checked_mandatory_sections["Impact Statement"] == "MISSING"
    paper = f"# Limitations\n{_PROSE}\n{fake}\n## Coverage"
    assert audit_venue_compliance(_ACL, paper).status == "PASS"
    report = audit_venue_compliance(_ACL, paper + "\n![real](example.png)")
    assert report.checked_mandatory_sections["Limitations"] == "CONTAINS_FLOATS"


@pytest.mark.parametrize("example", ["~~~html\n<!--\n~~~", "    <!--", "Literal \x60<!--\x60"])
def test_literal_comment_opener_does_not_hide_real_statement(example):
    paper = f"{example}\n# Impact <!-- title -->Statement\n{_PROSE}"
    assert audit_venue_compliance(_ICML, paper).status == "PASS"


def test_links_and_definitions_use_the_same_visible_source_as_headings(tmp_path):
    source = tmp_path / "draft.md"
    source.write_text(
        "# Samples\nSee ![use][plot]. <!-- ![omit](hidden.png) -->\n"
        "[plot]: sample.png <!-- reviewer note -->", encoding="utf-8",
    )
    for name in ("sample.png", "hidden.png"):
        (tmp_path / name).write_bytes(b"image")
    document = ingest_markdown(source)
    assert document.nodes[1].metadata["links"] == ["sample.png"]
    assert {f.path for f in document.files} == {"draft.md", "sample.png"}


def test_ingest_and_accepted_audit_preserve_original_spans_and_invalidate_old_verdicts(tmp_path):
    source = tmp_path / "draft.md"
    raw = (
        "\ufeff# Impact Statement\r\n<!-- 🖼\r\n# Hidden\r\n"
        + _PROSE + "\r\n--> ## Discussion\r\n" + _PROSE + "\r\n"
    ).encode()
    source.write_bytes(raw)
    document = ingest_markdown(source)
    impact, child, paragraph = document.nodes
    assert child.title == "Discussion" and child.parent_id == impact.id
    assert paragraph.parent_id == child.id
    for node in document.nodes:
        assert raw[node.anchor.byte_start:node.anchor.byte_end] == node.text.encode()
    service = PaperStudioService()
    folder = tmp_path / "draft.paperproject"
    project = service.open_project(source, folder)
    snapshot = audit_project_venue(service, project.id, V11AuditRequest())
    result = snapshot["compliance"]
    assert result["checked_mandatory_sections"]["Impact Statement"] == "EMPTY_OR_STUB (0w < 15w)"
    state = service.get_state(project.id)
    assert read_current_venue_audit(service, state) == snapshot
    snapshot["section_evaluator_version"] = 3
    snapshot["snapshot_sha256"] = _snapshot_digest(snapshot)
    (folder / "artifacts" / "v11" / "v11_snapshot.json").write_text(json.dumps(snapshot), encoding="utf-8")
    assert read_current_venue_audit(service, state) is None


@pytest.mark.parametrize("placement", [
    r"\bibliographystyle{plain}\subsection{Samples}",
    r"\subsection{Samples}\bibliographystyle{plain}\subsubsection{Sites}",
    r"\subsection{Samples}\bibliographystyle{plain}",
])
def test_bibliography_style_does_not_end_float_restrictions(placement):
    root = r"\section{Limitations}" + _PROSE + placement
    figure = r"\begin{figure}Data.\end{figure}"
    report = audit_venue_compliance(_ACL, root + figure)
    assert report.checked_mandatory_sections["Limitations"] == "CONTAINS_FLOATS"
    assert audit_venue_compliance(_ACL, root + r"\bibliography{refs}" + figure).status == "PASS"


def test_bibliography_style_neither_contributes_words_nor_ends_statement():
    root = r"\section{Impact Statement}\bibliographystyle{" + _PROSE + "}"
    result = audit_venue_compliance(_ICML, root)
    assert result.checked_mandatory_sections["Impact Statement"] == "EMPTY_OR_STUB (0w < 15w)"
    assert audit_venue_compliance(_ICML, root + _PROSE).status == "PASS"


def test_tex_comment_with_literal_html_opener_cannot_hide_active_figure():
    paper = (
        r"\begin{document}\section{Limitations}" + _PROSE + "% <!--\n"
        r"\bibliographystyle{plain}\subsection{Coverage}\begin{figure}Data.\end{figure}\end{document}"
    )
    report = audit_venue_compliance(_ACL, paper)
    assert report.checked_mandatory_sections["Limitations"] == "CONTAINS_FLOATS"
