"""Text import must preserve byte coordinates and protect non-prose dependencies."""

from pathlib import Path

import pytest

from paperstudio.ingest import SourceMap, ingest
from paperstudio.ingest.common import Manuscript, bib_keys
from paperstudio.models import PatchOp, Project, ProjectState, Proposal
from paperstudio.patch import PatchError, apply_patches


def _read(path, text):
    path.write_bytes(text.encode())
    doc = ingest(path)
    for node in doc.nodes:
        a = node.anchor
        assert doc.objects[a.source_file_id][a.byte_start:a.byte_end] == node.text.encode()
    return doc


@pytest.mark.parametrize("opaque", [
    r"\begin{center}\input{shared}\end{center}",
    r"\iftrue\input{shared}\else\input{hidden}\fi",
    r"\iffalse\input{hidden}\else\input{shared}\fi",
])
@pytest.mark.parametrize("opaque_first", [True, False])
def test_shared_file_and_descendants_reject_edits(tmp_path, opaque, opaque_first):
    (tmp_path / "shared.tex").write_bytes(rb"Shared.\input{child}")
    (tmp_path / "child.tex").write_bytes(b"Child.")
    (tmp_path / "hidden.tex").write_bytes(b"Hidden.")
    direct = r"\input{shared}"
    doc = _read(tmp_path / "main.tex", opaque + direct if opaque_first else direct + opaque)
    assert not doc.warnings
    assert [f.path for f in doc.files] == ["main.tex", "shared.tex", "child.tex"]
    project = Project(name="Draft", project_dir=str(tmp_path), format=doc.format, entrypoint="main.tex")
    state = ProjectState(project=project, files=doc.files, nodes=doc.nodes)
    for file in doc.files[1:]:
        assert not file.read_only and len(set(file.occurrence_ids)) == 2
        prose = next(n for n in doc.nodes if n.anchor.source_file_id == file.id and not n.read_only)
        assert prose.anchor.occurrence_id == file.occurrence_ids[int(opaque_first)]
        state.proposals = [Proposal(status="accept", suggested_ops=[
            PatchOp(op="replace", anchor=prose.anchor, new_text="Updated.")])]
        with pytest.raises(PatchError, match="shared_source"):
            apply_patches(state, doc.objects, shared_policy="reject")
        assert apply_patches(state, doc.objects, shared_policy="all_occurrences").merged[
            file.id].startswith(b"Updated.")


def test_static_boolean_inputs_in_opaque_blocks_and_declared_operands(tmp_path):
    for name in ("active", "unused"):
        (tmp_path / f"{name}.tex").write_bytes(b"Dependency.")
    doc = _read(tmp_path / "paper.tex", (
        r"\newif\ifdraft\ifdefined\ifdraft A\else B\fi"
        r"\begin{center}\iftrue\input{active}\else\input{unused}\fi\end{center}"
        r"\iftrue\ifdefined\ifdraft X\fi\input{active}\fi"
        r"\section{Visible}Body."
    ))
    assert not doc.warnings
    assert [f.path for f in doc.files] == ["paper.tex", "active.tex"]
    assert doc.files[1].read_only and len(doc.files[1].occurrence_ids) == 2
    assert [n.text for n in doc.nodes if not n.read_only] == [r"\section{Visible}", "Body."]


@pytest.mark.parametrize("picture", [
    r"\begin{tikzpicture}\draw (0,0)--(1,1);\end{tikzpicture}",
    r"\tikz \draw (0,0)--(1,1);",
    r"\tikz[scale=2] \node {x;y};",
])
def test_table_drawing_is_read_only_and_caption_editable(tmp_path, picture):
    caption = r"\caption{Visible.}"
    doc = _read(tmp_path / "paper.tex", r"\begin{table}[h]" + picture + caption + r"\end{table}")
    table = doc.nodes[0]
    assert table.type == "table" and table.metadata["caption"] == "Visible."
    assert any(n.read_only and n.text == picture and n.parent_id == table.id for n in doc.nodes)
    assert [n.text for n in doc.nodes if not n.read_only] == [caption]


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_inline_dollars_stop_at_blank_lines_and_tail_is_opaque(tmp_path, newline):
    (tmp_path / "hidden.tex").write_bytes(b"Unused.")
    tail = newline + r"\section{Ignored}\input{hidden} tail."
    doc = _read(tmp_path / "paper.tex", (
        "Costs $5." + newline + "  " + newline + r"\section{Visible}Costs $7."
        + r"\end{document}" + tail
    ))
    assert [n.text for n in doc.nodes if not n.read_only] == [
        "Costs $5.", r"\section{Visible}", "Costs $7.",
    ]
    assert doc.nodes[-1].read_only and doc.nodes[-1].text == tail and len(doc.files) == 1


def test_directory_finds_unique_document_and_rejects_ambiguous_projects(tmp_path):
    complete = rb"\documentclass{article}\begin{document}\input{body}\end{document}"
    (tmp_path / "Full.tex").write_bytes(complete)
    (tmp_path / "body.tex").write_bytes(b"% \\documentclass{article}\nBody.")
    doc = ingest(tmp_path)
    assert doc.entrypoint == "Full.tex"
    assert any(n.text == "Body." and not n.read_only for n in doc.nodes)
    (tmp_path / "other.tex").write_bytes(complete)
    with pytest.raises(ValueError, match="entrypoint"):
        ingest(tmp_path)


def test_directory_follows_literal_inputs_when_preamble_is_split(tmp_path):
    (tmp_path / "draft.tex").write_bytes(rb"\documentclass{article}\input{body}")
    (tmp_path / "body.tex").write_bytes(rb"\begin{document}Body.\end{document}")
    doc = ingest(tmp_path)
    assert doc.entrypoint == "draft.tex"
    assert all(not f.read_only for f in doc.files)


def test_plain_text_and_markdown_code_use_original_coordinates(tmp_path):
    doc = _read(tmp_path / "notes.TXT", (
        "\ufeff# Heading\r\nProse.\r\n\r\n    a = 1\r\n    b = 2\r\n"
        "> ~~~python\r\n> # code\r\n> ~~~\r\nBody."
    ))
    assert doc.format == "markdown" and doc.files[0].media_type == "text/plain"
    assert [n.type for n in doc.nodes] == ["heading", "paragraph", "code", "code", "paragraph"]
    assert all(n.read_only for n in doc.nodes[2:4])
    assert doc.nodes[3].metadata["language"] == "python" and not doc.warnings


def test_reference_image_resolves_later_definition_outside_code(tmp_path):
    (tmp_path / "plot 1.png").write_bytes(b"picture")
    doc = _read(tmp_path / "paper.md", (
        "Intro.\n![Plot][p]\n    [p]: wrong.png\n"
        '[P]: <plot 1.png> "title"\nBody with ![inline][p].'
    ))
    intro, image, code, definition, body = doc.nodes
    assert image.type == "figure" and image.metadata["caption"] == "Plot"
    assert image.read_only and code.read_only and definition.read_only
    assert not intro.read_only and not body.read_only
    assert image.metadata["links"] == body.metadata["links"] == ["plot 1.png"]
    assert [f.path for f in doc.files] == ["paper.md", "plot 1.png"]


@pytest.mark.parametrize(("following", "kind"), [
    ("# Heading | text", "heading"), ("Heading | text\n===", "heading"),
    ("~~~sh | sample\na | b\n~~~", "code"), ("> ~~~sh | sample\n> x\n> ~~~", "code"),
])
def test_markdown_table_stops_at_new_blocks(tmp_path, following, kind):
    table = "A | B\n--|--\n1 | 2"
    doc = _read(tmp_path / "paper.md", table + "\n" + following)
    assert [(n.type, n.text) for n in doc.nodes] == [("table", table), (kind, following)]


def test_ascii_coordinate_map_and_relative_root(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = Path("notes.md")
    path.write_bytes(b"abc\r\ndef")
    doc = Manuscript(path, "markdown")
    assert doc.root == tmp_path.resolve()
    assert doc.occurrence(path)[0].path == "notes.md"
    source = SourceMap(path.read_bytes())
    assert isinstance(source._bytes, range) and source._bytes is source._utf16
    a = source.anchor("file", 5, 8)
    assert a.byte_start == a.utf16_start == a.char_start == 5
    assert a.byte_end == a.utf16_end == 8 and a.line_start == a.line_end == 2


def test_bibliography_uses_verifier_entry_boundaries():
    data = (b"@comment{\n@article{hidden, title={ignore}}\n}\n"
            b'@book(a, title="Book") @misc{b, title={Other}}\n'
            b'% @article{ignored, title={ignore}}\n@string{pub = "Press"}')
    assert bib_keys(data) == ["a", "b"]
