"""Regression coverage for TeX option lookahead and ordered visual evidence."""

import pytest

from paperstudio.ingest import ingest
from paperstudio.ingest._tex_scope import _Stream, _join, _lex, analyze_tex
from paperstudio.ingest._visibility import visible_tex_nodes


@pytest.mark.parametrize("formula", [
    r"$A \cap [0,1)$",
    r"$A \cap[0,1)$",
    r"\[X\setminus[a,b)\]",
    r"\begin{equation}X\cap[0,1)\end{equation}",
])
def test_interval_preserves_all_visible_spans_and_theorem_label(tmp_path, formula):
    theorem = r"\begin{theorem}[Bound]\label{thm:x}All values are bounded.\end{theorem}"
    tail = "The argument remains valid. " * 1000 + r"See Theorem~\ref{thm:x}."
    source = "\r\n".join((r"\begin{document}", formula, theorem, tail, r"\end{document}"))
    scope = analyze_tex("main.tex", {"main.tex": source})
    assert scope.visible["main.tex", 1] == scope.projection == source
    assert not scope.issues

    path = tmp_path / "main.tex"
    path.write_bytes(source.encode())
    doc = ingest(path)
    assert not doc.warnings
    assert doc.metadata["tex_metrics"]["status"] == "VERIFIED"
    nodes = visible_tex_nodes(doc.nodes)
    witness, = [node for node in nodes if node.type == "theorem"]
    assert witness.text == theorem and witness.label == "thm:x"
    assert any(node.text == tail for node in nodes)
    for node in nodes:
        assert source[node.anchor.char_start:node.anchor.char_end] == node.text


@pytest.mark.parametrize("fragment", [
    "[unterminated", "[a,b) extra ]", "[missing$ text ]", r"[missing\] next ]",
    r"[missing\) next ]", r"[x \end{equation} later ]", "[x\r\n \r\nlater ]",
    "[x\n\nlater ]", r"[x\par later ]", "[x} later ]",
    pytest.param("[" + "a " * 5000 + "]", id="lookahead-limit"),
])
def test_failed_option_probe_restores_whitespace_tokens_and_cursor(fragment):
    text = "before  " + fragment
    stream = _Stream(_lex(text))
    assert stream.take().value == "before"
    assert stream.group("[") is None
    assert stream.end == len("before")
    restored = []
    while stream.peek():
        restored.append(stream.take())
    assert _join(restored) == "  " + fragment
    assert [item.start for item in restored] == [item.start for item in list(_lex(text))[1:]]


@pytest.mark.parametrize("math", ["$", "$$"])
@pytest.mark.parametrize("split", [False, True])
def test_declared_option_cannot_consume_text_between_math_spans(math, split):
    middle = math + r" prose \label{thm:outside} " + math
    body = r"A\op[0,1" + middle + "]" + math
    raw = r"\newcommand{\op}[1][default]{X}" + math + (r"\input{piece}" if split else body)
    scope = analyze_tex("main.tex", {"main.tex": raw, "piece.tex": body})
    assert scope.projection == math + "AX[0,1" + middle + "]" + math
    assert not scope.issues


def test_literal_input_lookahead_also_preserves_the_tail():
    tail = r"[0,1)\begin{theorem}\label{thm:x}Proof.\end{theorem}"
    raw = ("\\VerbatimInput[frame=single,% ] ignored\r\n label={secret}]{example.txt}"
           r"\VerbatimInput" + tail)
    scope = analyze_tex("main.tex", {"main.tex": raw})
    assert scope.projection == tail
    assert scope.visible["main.tex", 1].endswith(tail)


def test_declared_options_allow_nested_content_and_recover_inside_a_macro():
    raw = (r"\newcommand{\op}[1][default]{<#1>}"
           r"\op [nested [a] {]} (unit) $x$ " + "\r\n" + r"{$[0,1)$}] "
           r"\newcommand{\interval}{\op[0,1)}"
           r"$\interval$\begin{theorem}\label{thm:tail}Proof.\end{theorem}")
    scope = analyze_tex("main.tex", {"main.tex": raw})
    assert not scope.issues
    assert scope.projection == (
        "<nested [a] {]} (unit) $x$ \r\n" + r"{$[0,1)$}> "
        r"$<default>[0,1)$\begin{theorem}\label{thm:tail}Proof.\end{theorem}")


def test_execution_positions_keep_identical_expansions_and_each_drawing_visit():
    drawing = (r"\addplot+[solid] table[x=x,y=y]{\series};"
               r"\addplot3[dashed] table second.dat;"
               r"\addplot table \series;")
    call = r"\input{graph.tikz}"
    source = (r"\pgfplotstableread[col sep=comma]{first.csv}\series"
              r"\newcommand{\twice}{\includegraphics{a}\includegraphics{a}}"
              r"\twice" + call + call)
    scope = analyze_tex("main.tex", {
        "main.tex": source, "graph.tikz": drawing, "first.csv": "x,y\n1,2",
        "second.dat": "x y\n3 4", "a.pdf": b"a",
    })
    assert not scope.issues
    assert [d.path for d in scope.assets] == (
        ["first.csv", "a.pdf", "a.pdf"] + ["graph.tikz", "first.csv", "second.dat", "first.csv"] * 2)
    assert scope.assets[1] == scope.assets[2]
    assert scope.dependency_indices_for("main.tex", source.index(r"\twice" + call),
                                        source.index(call), 1) == [1, 2]
    assert scope.dependency_indices_for("main.tex", source.rindex(call), len(source), 1) == [7, 8, 9, 10]
    assert scope.dependency_indices_for("graph.tikz", 0, len(drawing), 2) == [8, 9, 10]
    assert scope.dependencies_for("graph.tikz", 0, len(drawing), 1) == scope.assets[4:7]
    assert scope.assets[4].definitions[-1] == scope.assets[0]


def test_read_rebinds_a_table_in_its_group_and_inline_rows_need_no_file():
    raw = (r"\def\series{old.csv}"
           r"{\pgfplotstableread{new.csv}{\series}\addplot table{\series};"
           r"{\pgfplotstableread[row sep=\\]{x y\\1 2\\}\series\addplot table{\series};}"
           r"\addplot table \series;}\addplot table{\series};"
           r"\iffalse\addplot table{unused.csv};\fi\addplot table{missing.tsv};")
    scope = analyze_tex("main.tex", {"main.tex": raw, "old.csv": "a", "new.csv": "b"})
    assert [dep.path for dep in scope.assets] == ["new.csv", "new.csv", "new.csv", "old.csv", None]
    assert [(i["code"], i["detail"]) for i in scope.issues] == [("unresolved_asset", "missing.tsv")]
