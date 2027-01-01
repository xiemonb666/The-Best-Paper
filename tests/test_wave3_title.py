"""ICML titles survive both physical ingestion and the venue's expanded TeX view."""

from pathlib import Path

import pytest

from paperstudio.craft.title_lab import build_title_candidate_lab, extract_title_bundle
from paperstudio.ingest.latex import ingest_latex
from paperstudio.manuscript.venue_audit import V11AuditRequest, audit_project_venue
from paperstudio.service import PaperStudioService

_TITLE = r"Sampling with \textsc{Adaptive} Weights on $[0,1]$"
_COMMAND = r"\icmltitle{" + _TITLE + "}"
_TEMPLATE = r"""\documentclass{article}
\icmltitlerunning{Adaptive Sampling}
\begin{document}
\twocolumn[
  % \icmltitle{Commented out} ]
  \iffalse\icmltitle{Hidden}\fi
  TITLE_COMMAND

  \begin{icmlauthorlist}
  \icmlauthor{Anonymous Author}{anon}
  \end{icmlauthorlist}
  \icmlaffiliation{anon}{Anonymous Institute}
  \vskip 0.3in
]
\begin{abstract}We study adaptive sampling on the unit interval.\end{abstract}
\section{Introduction}
We compare sampling schemes.
\end{document}
"""


@pytest.mark.parametrize("included", [False, True])
def test_icml_title_in_twocolumn_reaches_venue_audit(tmp_path: Path, included: bool) -> None:
    if included:
        (tmp_path / "heading.tex").write_text(_COMMAND, encoding="utf-8")
    src = tmp_path / "main.tex"
    tex = _TEMPLATE.replace("TITLE_COMMAND", r"\input{heading}" if included else _COMMAND)
    src.write_text(tex, encoding="utf-8")
    doc = ingest_latex(src)
    title, = [n for n in doc.nodes if n.type == "title"]
    assert title.title == _TITLE and title.text == _COMMAND and not title.read_only
    assert title.metadata["zone"] == "frontmatter"
    assert title.metadata["command"] == "icmltitle"
    assert title.metadata["title_arg"] == _TITLE
    assert any(n.type == "abstract" for n in doc.nodes)
    authors = [n for n in doc.nodes if "Anonymous" in n.text]
    assert authors and all(n.read_only for n in authors)
    ends = {}
    for node in doc.nodes:
        anchor = node.anchor
        assert ends.get(anchor.occurrence_id, 0) <= anchor.byte_start < anchor.byte_end
        assert doc.objects[anchor.source_file_id][anchor.byte_start:anchor.byte_end] == node.text.encode()
        ends[anchor.occurrence_id] = anchor.byte_end

    service = PaperStudioService()
    project = service.open_project(src, project_dir=tmp_path / "sample.paperproject")
    audit = audit_project_venue(service, project.id, V11AuditRequest(save_snapshot=False))
    lab = audit["title_lab"]
    assert lab["original_bundle"]["full_title"] == _TITLE
    assert lab["original_bundle"]["running_title"] == "Adaptive Sampling"
    assert lab["original_audit"]["status"] == "PASS"


def test_icml_title_span_uses_original_source_and_skips_inactive_commands() -> None:
    tex = _TEMPLATE.replace("TITLE_COMMAND", _COMMAND)
    bundle = extract_title_bundle(tex)
    assert bundle.source_macro == r"\icmltitle"
    start, end = bundle.source_argument_span
    assert tex[start:end] == bundle.full_title == _TITLE
    assert bundle.running_title == "Adaptive Sampling"
    assert bundle.plain_text_title == "Sampling with Adaptive Weights on $[0,1]$"
    missing = extract_title_bundle(_TEMPLATE.replace("TITLE_COMMAND", ""))
    assert [f.code for f in build_title_candidate_lab(missing).original_audit.findings] == ["EMPTY_TITLE"]


def test_twocolumn_preserves_short_title_and_protects_included_authors(tmp_path: Path) -> None:
    tex = r"\twocolumn[\icmltitle[Short]{Long Title}\input{authors}]\section{Body}"
    src = tmp_path / "main.tex"
    src.write_text(tex, encoding="utf-8")
    (tmp_path / "authors.tex").write_text("Anonymous Author", encoding="utf-8")
    doc = ingest_latex(src)
    title, = [n for n in doc.nodes if n.type == "title"]
    assert title.metadata["short_title_arg"] == extract_title_bundle(tex).running_title == "Short"
    assert next(n for n in doc.nodes if n.text == "Anonymous Author").read_only
    assert [n.type for n in doc.nodes if not n.read_only] == ["title", "section"]
