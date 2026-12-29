"""Regression tests for editable prose and source-only LaTeX/Markdown spans."""

from hashlib import sha256

import pytest

from paperstudio.ingest import ingest


def _read(path, text):
    path.write_bytes(("\ufeff" + text.replace("\n", "\r\n")).encode())
    doc = ingest(path)
    last = {}
    for index, node in enumerate(doc.nodes):
        anchor = node.anchor
        raw = doc.objects[anchor.source_file_id]
        assert node.order_index == index
        assert raw[anchor.byte_start:anchor.byte_end] == node.text.encode()
        assert sha256(node.text.encode()).hexdigest() == anchor.original_span_sha256
        assert last.get(anchor.occurrence_id, 0) <= anchor.byte_start < anchor.byte_end
        last[anchor.occurrence_id] = anchor.byte_end
    return doc


def test_assignments_and_optional_controls(tmp_path):
    controls = [
        r"\looseness=-1", r"\clubpenalty=10000", r"\widowpenalty = 10000", r"\pdfoutput=1",
        r"\tolerance 3000", r"\count0=84", r"\dimen 2 = -.5pt", r"\emergencystretch=2em",
        r"\parskip=1pt plus 2pt minus .5pt", r"\allowdisplaybreaks[4]", r"\unknownlayout[wide]",
    ]
    doc = _read(tmp_path / "paper.tex", "前文🪴\n" + "\n".join(controls) + "\nNext paragraph.")
    assert [n.text for n in doc.nodes if n.read_only] == controls
    assert [n.text for n in doc.nodes if not n.read_only] == ["前文🪴", "Next paragraph."]


@pytest.mark.parametrize("macro", [
    r"\ifthenelse{\equal{x}{y}}{yes}{no}", r"\ifdef{\name}{yes}{no}",
    r"\ifstrempty{}{yes}{no}", r"\iff", r"\ifx\foo\bar", r"\ifx{a}{b}",
])
def test_conditional_lookalikes_never_truncate_the_paper(tmp_path, macro):
    doc = _read(tmp_path / "paper.tex", macro + "\n" + r"\section{Results}" + "\nBody text.")
    assert [(n.type, n.text) for n in doc.nodes[-2:] if not n.read_only] == [
        ("section", r"\section{Results}"), ("paragraph", "Body text."),
    ]


def test_real_conditionals_are_still_opaque(tmp_path):
    (tmp_path / "hidden.tex").write_bytes(b"Hidden text.")
    branch = r"\ifx\a\b\ifthenelse{x}{y}{z}\iffalse\input{hidden}\fi\else\iff\fi"
    doc = _read(tmp_path / "paper.tex", branch + "\nVisible.")
    assert [n.text for n in doc.nodes] == [branch, "Visible."]
    assert doc.nodes[0].read_only and len(doc.files) == 1 and not doc.warnings
    doc = _read(tmp_path / "paper.tex", r"\iffalse\input{hidden}")
    assert doc.nodes[0].read_only and len(doc.files) == 1 and doc.warnings


def test_author_and_unknown_inline_macros_preserve_sentences(tmp_path):
    sentence = (
        r"\specialname{} uses \textsc{A}, \textsf{B}, \textcolor{red}{nested {text}}, "
        r"\xspace \ie \eg \etal \url{https://example.org} and \novel[blue]{X} "
        r"with \ifthenelse{a}{b}{c} and \cite{key}."
    )
    doc = _read(tmp_path / "paper.tex", r"\newcommand{\specialname}{A}" + "\n" + sentence)
    definition, prose = doc.nodes
    assert definition.read_only and not prose.read_only
    assert prose.type == "paragraph" and prose.text == sentence
    assert prose.metadata["cites"] == ["key"]


def test_theorem_declarations_are_scoped_to_the_project(tmp_path):
    (tmp_path / "defs.tex").write_bytes(
        rb"\newtheorem{result}{Result}[section]\newtheorem{bound}[result]{Bound}"
        rb"\newtheorem*{insight}{Insight}"
    )
    names = ("result bound insight remark example claim fact observation conjecture "
             "corollary assumption").split()
    blocks = [rf"\begin{{{name}}}Text.\end{{{name}}}" for name in names]
    doc = _read(tmp_path / "paper.tex", r"\input{defs}" + "\n" + "\n".join(blocks))
    bodies = [n for n in doc.nodes if not n.read_only]
    assert [n.metadata["environment"] for n in bodies] == names
    assert [n.type for n in bodies] == ["theorem"] * 9 + ["corollary", "assumption"]
    assert [n.text for n in bodies] == blocks
    assert _read(tmp_path / "other.tex", blocks[0]).nodes[0].read_only


@pytest.mark.parametrize("drawing", [
    r"\begin{tikzpicture}\draw[gray!70] (0,0)--(1,1);\end{tikzpicture}",
    r"\begin{pgfpicture}\pgfusepath{stroke}\end{pgfpicture}",
    r"\resizebox{\linewidth}{!}{\begin{tikzpicture}\draw (1,1);\end{tikzpicture}}",
    r"\tikz[scale=2]{\draw (1,1);}",
])
def test_figure_drawing_protected_and_caption_editable(tmp_path, drawing):
    caption = r"\caption[Short]{结果🪴 with {nested} text.}"
    doc = _read(tmp_path / "paper.tex",
                r"\begin{figure*}[t]\begin{center}\centering" + drawing + caption
                + r"\label{fig:a}\end{center}\end{figure*}")
    figure = next(n for n in doc.nodes if n.type == "figure")
    assert figure.metadata["caption"] == "结果🪴 with {nested} text." and figure.label == "fig:a"
    code = next(n for n in doc.nodes if n.text == drawing)
    assert code.read_only and code.parent_id == figure.id
    assert [(n.text, n.parent_id) for n in doc.nodes if not n.read_only] == [(caption, figure.id)]


def test_static_includes_follow_wrappers_and_drawing_dependencies(tmp_path):
    for name, data in {
        "shared.tex": rb"\include{nested}\newif\ifdraft\ifdraft\input{hidden}\fi",
        "nested.tex": rb"\input{shared}",
        "fig.tikz": rb"\input{styles.pgf}\draw (0,0)--(1,1);", "styles.pgf": b"style",
        "hidden.tex": b"secret", "body.tex": b"Visible.",
    }.items():
        (tmp_path / name).write_bytes(data)
    doc = _read(tmp_path / "paper.tex", r"""
\begin{center}\input{shared}\include{body}\end{center}
\begin{figure}\input{fig.tikz}\caption{A drawing.}\end{figure}
\input{body}
% \input{hidden}
\verb|\input{hidden}|
\newcommand{\hidden}{\input{hidden}}
\custom{\input{hidden}}
\begin{verbatim}\input{hidden}\end{verbatim}
\iffalse\input{hidden}\fi""")
    files = {file.path: file for file in doc.files}
    assert set(files) == {"paper.tex", "shared.tex", "nested.tex", "fig.tikz", "styles.pgf", "body.tex"}
    assert all(files[name].read_only for name in ("shared.tex", "nested.tex", "fig.tikz", "styles.pgf"))
    assert not files["body.tex"].read_only and len(files["body.tex"].occurrence_ids) == 1
    assert any(n.text == "Visible." and not n.read_only for n in doc.nodes)
    assert not doc.warnings


def test_markdown_standalone_images_keep_caption_links_and_source(tmp_path):
    (tmp_path / "plot 1.png").write_bytes(b"\x89PNG\r\n")
    doc = _read(tmp_path / "paper.md", (
        "# 标题🪴\nIntro.\n![First plot](plot%201.png \"title\")\n"
        "![Another](https://example.org/p(a).png)\nSee ![inline](plot%201.png) here.\n"
        "~~~\n![code](plot%201.png)\n~~~"
    ))
    assert [n.type for n in doc.nodes] == [
        "heading", "paragraph", "figure", "figure", "paragraph", "code",
    ]
    figures = doc.nodes[2:4]
    assert [n.metadata["caption"] for n in figures] == ["First plot", "Another"]
    assert all(n.parent_id == doc.nodes[0].id and not n.read_only for n in figures)
    assert figures[0].metadata["links"] == ["plot%201.png"]
    assert [f.path for f in doc.files] == ["paper.md", "plot 1.png"]
