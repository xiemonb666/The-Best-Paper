"""Synthetic source-only controls for region, expansion and equation measurements."""

from pathlib import Path

import pytest

from paperstudio.ingest import ingest_latex
from paperstudio.ingest.tex_metrics import analyze_tex_tree, count_tex_prose_words


def _report(text, **parts):
    files = {"main.tex": text.encode(), **{p: t.encode() for p, t in parts.items()}}
    return analyze_tex_tree(Path("."), "main.tex", files=files)


def test_region_separation_real_inputs_and_exact_locations(tmp_path):
    (tmp_path / "parts").mkdir()
    (tmp_path / "main.tex").write_bytes(rb"""\documentclass{article}
\newcommand{\EndOfMain}{}
\begin{document}
\begin{abstract}Abstract $a$.\end{abstract}
\section[Short]{Introduction}
One \emph{short} paper~\cite{a,b}. % \appendix
\input{parts/body}
\EndOfMain
\bibliography{refs}
\input{references}
\appendix
\include{parts/body}
\end{document}
\[unreachable\]""")
    (tmp_path / "parts/body.tex").write_bytes(
        b"\xef\xbb\xbf% comment\r\n" + rb"A result $x$." + b"\r\n" + rb"\input local")
    (tmp_path / "parts/local.tex").write_bytes(rb"""\begin{align}
x &= 1 \\
y &= 2 \notag
\end{align}""")
    (tmp_path / "references.tex").write_bytes(rb"\bibitem{one} A title. \[r\]")
    doc = ingest_latex(tmp_path / "main.tex")
    metrics = doc.metadata["tex_metrics"]
    assert metrics == analyze_tex_tree(tmp_path, "main.tex")
    assert metrics["status"] == "VERIFIED"
    assert metrics["regions"]["main_body"] == dict(
        display_environments=1, equation_lines=2, numbered_equations=1, inline_math=1,
        prose_words=5, sections=1)
    assert metrics["regions"]["appendix"] == dict(
        display_environments=1, equation_lines=2, numbered_equations=1, inline_math=1,
        prose_words=2, sections=0)
    assert metrics["regions"]["references"] == dict(
        display_environments=1, equation_lines=1, numbered_equations=0, inline_math=0,
        prose_words=2, sections=0)
    intro, = metrics["section_details"]
    assert (intro["title"], intro["prose_words"], intro["line"]) == ("Introduction", 5, 5)
    events = metrics["drilldown"]
    assert all(e["page"] is None and e["file"] and e["line"] >= 1 and e["kind"] for e in events)
    assert [(e["file"], e["occurrence"], e["line"]) for e in events
            if e["kind"] == "equation_line" and e["region"] != "references"] == [
        ("parts/local.tex", 1, 2), ("parts/local.tex", 1, 3),
        ("parts/local.tex", 2, 2), ("parts/local.tex", 2, 3)]
    assert [n.metadata.get("tex_region") for n in doc.nodes if "A result" in n.text] == [
        "main_body", "appendix"]


@pytest.mark.parametrize(("fragment", "lines", "numbers"), [
    (r"\[a+b\]", 1, 0), (r"$$x=1$$", 1, 0),
    (r"\begin{equation*}x\tag*{A}\end{equation*}", 1, 1),
    (r"\begin{equation}\begin{split}a &=b \\ &=c\end{split}\end{equation}", 2, 1),
    (r"\begin{alignat}{2}a&=b\\*[3pt] c&=d\notag\\e&=3\end{alignat}", 3, 2),
    (r"\begin{align*}a&=1\tag{T}\\b&=2\end{align*}", 2, 1),
    (r"\begin{gather}x\\\intertext{Explanation.}y\nonumber\\z\\\end{gather}", 3, 2),
    (r"\begin{multline}x\\y\\z\end{multline}", 3, 1),
    (r"\begin{equation}\begin{cases}x\\y\end{cases}\end{equation}", 1, 1),
    (r"\[\begin{aligned}a&=\begin{bmatrix}a\\b\end{bmatrix}\\b&=2\end{aligned}\]", 2, 0),
    (r"\begin{eqnarray}a&=&1\\b&=&2\end{eqnarray}", 2, 2),
])
def test_equation_units_and_number_suppression(fragment, lines, numbers):
    report = _report(fragment)
    assert report["status"] == "VERIFIED"
    main = report["regions"]["main_body"]
    assert (main["display_environments"], main["equation_lines"], main["numbered_equations"]) == (
        1, lines, numbers)
    assert not main["inline_math"] and not main["prose_words"]


def test_expansion_and_boolean_control_with_excluded_and_unused_branches(tmp_path):
    (tmp_path / "main.tex").write_bytes(rb"""\documentclass{article}
\input{defs}
\newif\ifdraft\drafttrue
\includeonly{results}
\begin{document}
\ifdraft
  \ifnum 2>1 \load{results}\else \input{absent}\fi
\else\input{absent}\fi
\include{unused}
\iffalse\section{Never}\input{absent}\fi
\ifdefined\showpair \showpair{x}\fi
\begin{mydisplay}z \\ w\end{mydisplay}
\end{document}""")
    (tmp_path / "defs.tex").write_bytes(rb"""\def\load#1{\include{#1}}
\newcommand{\showpair}[2][y]{\begin{align}#2\\#1\notag\end{align}}
\newenvironment{mydisplay}{\begin{gather}}{\end{gather}}
\newcommand{\unused}{\input{absent}}""")
    (tmp_path / "results.tex").write_bytes(rb"\section{Findings}One test.\endinput\input{absent}")
    doc = ingest_latex(tmp_path / "main.tex")
    report = doc.metadata["tex_metrics"]
    assert report["status"] == "VERIFIED"
    assert report["regions"]["main_body"] == dict(
        display_environments=2, equation_lines=4, numbered_equations=3, inline_math=0,
        prose_words=2, sections=1)
    macro = next(e for e in report["drilldown"] if e.get("macro") == "showpair")
    assert (macro["file"], macro["line"], macro["defined_in"], macro["definition_line"]) == (
        "main.tex", 11, "defs.tex", 2)
    snapshot = {f.path: doc.objects[f.id] for f in doc.files}
    assert "results.tex" in snapshot
    assert report == analyze_tex_tree(tmp_path, "main.tex", files=snapshot)


def test_prose_tokenization_and_opaque_regions():
    raw = r"""\section{Heading $a$}\subsection{Other}
Well-tested models cost 0.5 and 10\%. 中文 \href{https://example.invalid}{linked words}.
\verb|$ignored$| \begin{verbatim}% \[ignored\]
\end{verbatim}
\begin{figure}\caption{Wrong $x$.}\end{figure}
\label{eq:ignored}\ref{s}\footnote{Excluded.}
\(x\) $y$ \begin{math}z\end{math} \ensuremath{u} \$"""
    result = _report(raw)
    assert result["status"] == "VERIFIED"
    assert result["regions"]["main_body"]["inline_math"] == 4
    assert result["regions"]["main_body"]["sections"] == 1
    assert count_tex_prose_words(raw) == 10


@pytest.mark.parametrize("boundary", [
    r"\EndOfMain", r"\printbibliography[heading=bibintoc]", r"\bibliography{keys}",
    r"\section*{Works Cited}", r"\section{Acknowledgments}", r"\section{Literature Cited}",
    r"\begin{thebibliography}{999}\bibitem{a}\end{thebibliography}",
])
def test_explicit_boundary_on_same_line(boundary):
    result = _report(r"\section{References to prior work}$a$" + boundary +
                     r"$b$\section*{Appendix A: Extra details}$c$")
    assert result["status"] == "VERIFIED"
    assert [r["inline_math"] for r in result["regions"].values()] == [1, 1, 1]


@pytest.mark.parametrize(("raw", "code"), [
    (r"\input{\unknown}", "unresolved_input"),
    (r"\input{../private}", "unresolved_input"),
    (r"\input{main}", "include_cycle"),
    (r"\ifx\foo\bar $a$\else $b$\fi", "unresolved_conditional"),
    (r"\ifdraft $x$\fi", "unresolved_conditional"),
    (r"\newcommand{\recurse}{\recurse}\recurse", "recursive_macro"),
    (r"\begin{equation}unclosed", "unclosed_math"),
    (r"\csname appendix\endcsname", "dynamic_control"),
    (r"\mystery{\input{missing}}", "unknown_command"),
    (r"\begin{Unfamiliar}Text.\end{Unfamiliar}", "unknown_environment"),
])
def test_dynamic_tex_reports_located_uncertainties(raw, code):
    report = _report("Ordinary sentence.\n" + raw)
    assert report["status"] == "REVIEW_REQUIRED"
    assert any(item["code"] == code and item["line"] == 2 and item["file"] == "main.tex"
               for item in report["uncertainties"])
    assert report["regions"]["main_body"]["inline_math"] == 0


def test_in_memory_input_cannot_fall_back_to_local_project(tmp_path):
    (tmp_path / "piece.tex").write_text("Disk only.", encoding="utf-8")
    report = analyze_tex_tree(tmp_path, "main.tex", files={"main.tex": rb"\input{piece}"})
    assert report["status"] == "REVIEW_REQUIRED"
    assert report["regions"]["main_body"]["prose_words"] == 0


def test_inactive_file_and_tail_are_not_opened_by_direct_ingestion(tmp_path):
    entry = tmp_path / "main.tex"
    entry.write_bytes(rb"""\includeonly{live}
\include{inactive}\include{live}
\section{After}Still here.""")
    (tmp_path / "live.tex").write_bytes(rb"Active.\endinput\input{inactive}")
    (tmp_path / "inactive.tex").write_bytes(b"\xff")
    bundle = ingest_latex(entry)
    assert [f.path for f in bundle.files] == ["main.tex", "live.tex"]
    assert bundle.metadata["tex_metrics"]["regions"]["main_body"]["prose_words"] == 3
    assert bundle.metadata["tex_metrics"]["status"] == "VERIFIED"
    assert not bundle.warnings


def test_macro_input_precedes_the_direct_anchor_in_execution_order(tmp_path):
    entry = tmp_path / "main.tex"
    entry.write_bytes(rb"\newcommand{\again}{\input{part}}\again\appendix\input{part}")
    (tmp_path / "part.tex").write_bytes(b"Same words.")
    bundle = ingest_latex(entry)
    part = next(f for f in bundle.files if f.path == "part.tex")
    assert len(part.occurrence_ids) == 2
    node, = [n for n in bundle.nodes if n.anchor.source_file_id == part.id]
    assert node.anchor.occurrence_id == part.occurrence_ids[1]
    assert node.metadata["tex_region"] == "appendix"
    events = bundle.metadata["tex_metrics"]["drilldown"]
    words = [(e["region"], e["occurrence"]) for e in events if e["kind"] == "prose_words"
             for _ in range(e["count"])]
    assert words == [("main_body", 1)] * 2 + [("appendix", 2)] * 2


def test_unfamiliar_abstract_heading_adjacent_inline_and_verbatim_line_origins():
    report = _report(r"""\section*{Abstract}Excluded words. \[a\]
\section{Introduction}
\begin{verbatim}
$ignored$
\end{verbatim}Words $x$$y$.
\section*{Supplementary Information}
\[z\]""")
    assert report["status"] == "VERIFIED"
    assert report["regions"]["main_body"] == dict(
        display_environments=0, equation_lines=0, numbered_equations=0, inline_math=2,
        prose_words=1, sections=1)
    assert report["regions"]["appendix"]["display_environments"] == 1
    assert [r["line"] for r in report["drilldown"] if r["kind"] == "prose_words"] == [5]


def test_math_across_files_and_bounded_groups():
    report = _report(r"\begin{align}\input{rows}\end{align}", **{
        "rows.tex": "a &= b " + r"\\" + "\n" + r"c &= d\notag"})
    assert report["status"] == "VERIFIED"
    assert [(r["file"], r["line"]) for r in report["drilldown"] if r["kind"] == "equation_line"] == [
        ("rows.tex", 1), ("rows.tex", 2)]
    deep = _report("{" * 600 + "Ignored." + "}" * 600)
    assert deep["status"] == "REVIEW_REQUIRED"
    assert deep["uncertainties"][0]["code"] == "expansion_limit"


def test_nested_entry_resolves_project_relative_and_sibling_inputs_without_escaping():
    tree = {
        "paper/main.tex": rb"\input{sections/result}",
        "paper/sections/result.tex": rb"\input{sections/plot}\input{notes}",
        "paper/sections/plot.tex": rb"\[x\]",
        "paper/sections/notes.tex": b"Two words.",
        "sections/result.tex": b"Wrong root.",
    }
    report = analyze_tex_tree(Path("."), r"paper\main.tex", files=tree)
    assert report["status"] == "VERIFIED"
    assert [e["file"] for e in report["drilldown"]] == [
        "paper/sections/plot.tex", "paper/sections/plot.tex", "paper/sections/notes.tex"]
