"""Execution order, token boundaries, provenance and non-prose controls."""

import pytest

from paperstudio.ingest._tex_scope import active_tex, analyze_tex, mask_opaque, project_tex


def _scope(source, **files):
    return analyze_tex("paper.tex", {"paper.tex": source, **files})


@pytest.mark.parametrize("declaration", [
    r"\def\show#1{\includegraphics{\Stem#1.pdf}}",
    r"\newcommand\show[1]{\includegraphics{\Stem#1.pdf}}",
    r"\DeclareRobustCommand{\show}[1]{\includegraphics{\Stem#1.pdf}}",
    r"\NewDocumentCommand{\show}{m}{\includegraphics{\Stem#1.pdf}}",
])
def test_definition_order_groups_and_token_boundaries(declaration):
    raw = ("\ufeff" + r"\input{defs}" + "\r\n" + declaration
           + r"\providecommand{\Stem}{wrong}\show{A}"
           + r"{\renewcommand{\Stem}{temp}\show{B}}\show{C}"
           + r"\begingroup\gdef\Stem{final}\endgroup\show{D}")
    files = {f"{base}.pdf": b"data" for base in ("liveA", "tempB", "liveC", "finalD", "wrongA")}
    result = _scope(raw, **{"defs.tex": r"\newcommand{\Stem}{live}", **files})
    assert not result.issues
    assert [dep.path for dep in result.assets] == ["liveA.pdf", "tempB.pdf", "liveC.pdf", "finalD.pdf"]
    first = result.assets[0]
    assert raw[first.char_start:first.char_end] == r"\show{A}"
    assert first.line == 2
    assert [span.file for span in first.definitions] == ["paper.tex", "defs.tex"]
    assert result.projection == "".join(event.text for event in result.events)
    assert "wrong" not in result.projection


def test_conditions_and_occurrence_provenance():
    raw = (r"\iffalse\iftrue\input{missing}\fi\else"
           r"\ifnum0=1\input{missing}\else\footnote{\input{piece}}\fi\fi"
           r"\emph{\input{piece}}\endinput\input{missing}")
    result = _scope(raw, **{"piece.tex": r"\input{graph.tikz}",
                            "graph.tikz": r"\addplot+[blue] table[col sep=comma] {x.csv};",
                            "x.csv": "a,b\n1,2"})
    assert not result.issues
    assert result.occurrences == {"paper.tex": 1, "piece.tex": 2, "graph.tikz": 2}
    assert [d.target_occurrence for d in result.includes] == [1, 1, 2, 2]
    dep = result.assets[-1]
    assert dep.path == "x.csv" and dep.occurrence == 2
    assert [p.file for p in dep.parents] == ["paper.tex", "piece.tex"]
    assert result.assets_for("paper.tex", 0, raw.index(r"\emph")) == {"graph.tikz", "x.csv"}
    masked = active_tex(raw)
    assert len(masked) == len(raw) and "missing" not in masked
    assert masked.index(r"\footnote") == raw.index(r"\footnote")


@pytest.mark.parametrize("env", ["SaveVerbatim", "BVerbatim", "LVerbatim", "VerbatimOut",
                                 "alltt", "lstlisting", "minted", "filecontents*", "verbatim*"])
def test_literal_environment_and_multiline_options_are_invisible(env):
    section = r"\section{Limitations}"
    raw = (r"\begin{" + env + "}\n" + section + r"\end{" + env + "}\n"
           + "\\VerbatimInput\n[frame=single,\nlabel={[a]" + section + "}]\n{code.txt}\n"
           + r"\def\unused{" + section + r"Fake.}\newcommand{\real}{" + section + r"Real.}\real")
    masked = mask_opaque(raw)
    assert len(masked) == len(raw) and masked.count(section) == 2
    assert project_tex(raw).strip() == section + "Real."


def test_table_variables_and_search_paths_are_local():
    raw = (r"\graphicspath{{charts/}}\pgfplotstableread{one.csv}\data"
           r"{\graphicspath{{local/}}\includegraphics{plot}\pgfplotstableread{two.csv}\data"
           r"\addplot table{\data};}\includegraphics{plot}\addplot table \data;"
           r"\addplot table{missing.csv};")
    paths = ["charts/plot.pdf", "local/plot.pdf", "one.csv", "two.csv"]
    result = _scope(raw, **dict.fromkeys(paths, b"sample"))
    assert [d.path for d in result.assets] == [
        "one.csv", "local/plot.pdf", "two.csv", "two.csv", "charts/plot.pdf", "one.csv", None,
    ]
    assert [issue["code"] for issue in result.issues] == ["unresolved_asset"]


def test_recursive_and_unsafe_inputs_are_located_without_fallback():
    result = _scope(r"\input{paper}\input{../hidden}\def\cycle{\cycle}\cycle")
    assert {i["code"] for i in result.issues} == {"include_cycle", "unresolved_input", "recursive_macro"}
    assert all(i["file"] == "paper.tex" and i["line"] == 1 for i in result.issues)


def test_ancillary_resources_are_resolved_only_when_active():
    raw = (r"\def\Bib{refs}\bibliography{\Bib, other.bib}"
           r"\iffalse\addbibresource{decoy.bib}\fi"
           r"\addbibresource[location=local]{third.bib}\bibliographystyle{plain}"
           r"\lstinputlisting[label={\section{Fake}}]{sample.py}")
    paths = ["refs.bib", "other.bib", "third.bib", "plain.bst", "sample.py"]
    result = _scope(raw, **dict.fromkeys([*paths, "decoy.bib"], b""))
    assert [d.path for d in result.resources] == paths
    assert not result.assets and not result.issues
    assert "Fake" not in result.projection
