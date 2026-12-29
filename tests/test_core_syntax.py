from hashlib import sha256

import pytest

from paperstudio.ingest import SourceMap, ingest


def assert_spans(doc):
    last = {}
    for index, node in enumerate(doc.nodes):
        a = node.anchor
        raw = doc.objects[a.source_file_id]
        decoded = raw.decode()
        assert a.source_sha256 == sha256(raw).hexdigest()
        assert a.original_span_sha256 == sha256(node.text.encode()).hexdigest()
        assert raw[a.byte_start:a.byte_end] == node.text.encode()
        assert decoded[a.char_start:a.char_end] == node.text
        assert decoded.encode("utf-16-le")[2*a.utf16_start:2*a.utf16_end] == node.text.encode("utf-16-le")
        assert a.node_id == node.id
        assert node.order_index == index
        assert last.get(a.occurrence_id, 0) <= a.byte_start < a.byte_end
        last[a.occurrence_id] = a.byte_end


def test_source_map_mixed_newlines_and_eof():
    data = "\ufeff文🪴\r\nx\ry\n".encode()
    source = SourceMap(data)
    a = source.anchor("file", 2, 5)
    assert (a.byte_start, a.byte_end) == (6, 12)
    assert (a.utf16_start, a.utf16_end) == (2, 6)
    assert (a.line_start, a.line_end) == (1, 1)
    assert a.left_context == "\ufeff文" and a.right_context == "x\ry\n"
    assert source.anchor("file", 5, 8).line_end == 3
    eof = source.anchor("file", 9, 9)
    assert eof.line_start == eof.line_end == 4
    assert eof.byte_start == eof.byte_end == len(data)
    for pair in [(-1, 0), (5, 4), (9, 10)]:
        with pytest.raises(ValueError):
            source.anchor("file", *pair)


def test_multifile_latex(tmp_path):
    parts = tmp_path / "章节"
    parts.mkdir()
    main = tmp_path / "main.tex"
    main.write_bytes(("\ufeff" + r"""\documentclass{article}
\newcommand{\example}[1]{\textbf{#1} \input{ignored}}
\graphicspath{{missing/}{plots/}}
\begin{document}
% \input{ignored}
\section[Short]{A {nested} 标题🧪}\label{sec:one}
\input{章节/片段}
\subsection{Second}
\include{章节/片段.tex}
\begin{figure*}\includegraphics[width=2cm]{chart}\caption[Short]{The {plot}}\label{fig:a}\end{figure*}
\bibliography{refs}
\end{document}
""").encode())
    (tmp_path / "ignored.tex").write_bytes(b"not expanded")
    (tmp_path / "plots").mkdir()
    (tmp_path / "plots" / "chart.png").write_bytes(b"\x89PNG\0\xff")
    (tmp_path / "refs.bib").write_bytes(b"@string{A = {B}}\n@article{a, title={test}}\n@book(b, year=2026)")
    (parts / "片段.tex").write_bytes(("首行🪴 42\\%\r\n" +
        r"and \ref{sec:one}, \eqref{eq:a}, \cref{a,b}, \cite[p. 1]{a,b}." +
        "\n\n" + r"\input{local}").encode())
    (parts / "local.tex").write_bytes(b"more")
    doc = ingest(main)
    assert doc.format == "latex" and doc.entrypoint == "main.tex"
    assert doc.warnings == []
    assert doc.bib_keys == ["a", "b"]
    assert_spans(doc)
    files = {f.path: f for f in doc.files}
    assert set(files) == {"main.tex", "章节/片段.tex", "章节/local.tex", "refs.bib", "plots/chart.png"}
    assert len(files["章节/local.tex"].occurrence_ids) == 2
    assert all(doc.objects[f.id] == (tmp_path / f.path).read_bytes() for f in doc.files)
    sections = [n for n in doc.nodes if n.type == "section"]
    assert sections[0].title == "A {nested} 标题🧪" and sections[0].label == "sec:one"
    assert sections[1].parent_id == sections[0].id
    passages = [n for n in doc.nodes if n.text.startswith("首行")]
    assert [p.parent_id for p in passages] == [s.id for s in sections]
    assert [p.anchor.occurrence_id for p in passages] == files["章节/片段.tex"].occurrence_ids
    assert passages[0].metadata["refs"] == ["sec:one", "eq:a", "a", "b"]
    assert passages[0].metadata["cites"] == ["a", "b"]
    figure = next(n for n in doc.nodes if n.type == "figure")
    assert figure.label == "fig:a" and figure.metadata["caption"] == "The {plot}"
    assert any(n.type == "comment" and n.read_only for n in doc.nodes)
    assert any(n.metadata.get("macro") == "newcommand" and n.read_only for n in doc.nodes)


def test_environments_and_readonly(tmp_path):
    path = tmp_path / "paper.tex"
    kinds = "abstract theorem lemma proposition corollary definition assumption proof table algorithm".split()
    names = kinds + ["equation", "align*", "gather", "multline", "mystery"]
    path.write_bytes(("".join(r"\begin{%s}x\end{%s}" % (n, n) for n in names) +
                      r"$$u$$\[v\]\unknown{arg}\begin{theorem}unclosed").encode())
    doc = ingest(path)
    assert_spans(doc)
    assert [n.type for n in doc.nodes] == kinds + ["equation"] * 4 + [
        "other", "equation", "equation", "other", "theorem"]
    assert all(n.read_only for n in (doc.nodes[-5], *doc.nodes[-2:]))
    assert any("unclosed" in warning for warning in doc.warnings)


def test_nested_inputs_and_opaque_commands(tmp_path):
    main = tmp_path / "main.tex"
    main.write_bytes(
        rb"Text $\alpha + \beta$ and \(\gamma\). \custom{\input{skip}}"
        rb"\begin{table}\input{data}\caption{Result}\label{tab:d}\end{table}"
        rb"\begin{itemize}\item A\begin{itemize}\item B\end{itemize}\end{itemize}"
        rb"\verb|\input{skip}|"
    )
    (tmp_path / "data.tex").write_bytes(b"A & B")
    (tmp_path / "skip.tex").write_bytes(b"not evaluated")
    doc = ingest(main)
    assert_spans(doc)
    assert doc.warnings == []
    assert {f.path for f in doc.files} == {"main.tex", "data.tex"}
    assert doc.nodes[0].text == r"Text $\alpha + \beta$ and \(\gamma\)."
    assert doc.nodes[1].read_only and doc.nodes[1].text == r"\custom{\input{skip}}"
    table = next(n for n in doc.nodes if n.type == "table")
    assert table.metadata["caption"] == "Result" and table.label == "tab:d"
    assert next(n for n in doc.nodes if n.text == "A & B").parent_id == table.id
    assert next(n for n in doc.nodes if n.type == "list").text.count(r"\end{itemize}") == 2


def test_local_only_and_directory_import(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (tmp_path / "private.tex").write_bytes(b"private")
    (project / "main.tex").write_bytes(
        rb"\input{../private}\input{\dynamic}\input{main}\iffalse\input{x}\fi")
    (project / "x.tex").write_bytes(b"hidden branch")
    (project / "style.sty").write_bytes(b"style")
    (project / ".env").write_bytes(b"private")
    (project / "old.paperproject").mkdir()
    (project / "old.paperproject" / "nested.tex").write_bytes(b"old")
    doc = ingest(project)
    assert {f.path for f in doc.files} == {"main.tex", "x.tex", "style.sty"}
    assert len(doc.warnings) == 3
    assert all(node.read_only for node in doc.nodes)
    assert all(not f.occurrence_ids for f in doc.files if f.path != "main.tex")
    assert_spans(doc)


def test_markdown_blocks(tmp_path):
    md = tmp_path / "稿.md"
    md.write_bytes(("\ufeff---\r\ntitle: 稿件\n---\n# 标题🪴\r\n" +
        "A [link](https://example.com)\r\nsecond line [^1].\n\n" +
        "Subhead\n=======\n- abc\n- def\n  - nested\n" +
        "~~~python\n# code\n$$\n~~~\n" +
        "$$\nx+y\r\n$$\n\\[z\\]\n" +
        "| C | D |\n|:---|---:|\n| 3 | 4 |\n" +
        "[^1]: footnote\n    continued\n\n![image](a%20b.png)").encode())
    (tmp_path / "a b.png").write_bytes(b"\xff\x01")
    doc = ingest(md)
    assert_spans(doc)
    assert doc.warnings == []
    assert [n.type for n in doc.nodes] == ["other", "heading", "paragraph", "heading",
        "list", "code", "equation", "equation", "table", "paragraph", "paragraph"]
    assert doc.nodes[0].metadata["kind"] == "front_matter" and doc.nodes[0].read_only
    assert doc.nodes[2].parent_id == doc.nodes[1].id
    assert doc.nodes[2].metadata["links"] == ["https://example.com"]
    assert doc.nodes[5].metadata["language"] == "python"
    assert doc.nodes[-2].metadata["kind"] == "footnote" and doc.nodes[-2].label == "1"
    assert doc.files[-1].path == "a b.png" and doc.files[-1].read_only


def test_invalid_and_empty(tmp_path):
    path = tmp_path / "x.md"
    path.write_bytes(b"")
    assert ingest(path).nodes == []
    path.write_bytes(b"~~~\n# title")
    doc = ingest(path)
    assert len(doc.nodes) == 1 and doc.nodes[0].read_only and doc.warnings
    with pytest.raises(ValueError):
        ingest(path, compare_path=path)
    path.write_bytes(b"\xff")
    with pytest.raises(UnicodeDecodeError):
        ingest(path)
