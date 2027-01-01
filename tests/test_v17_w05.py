"""Scope execution, source anchors, and asset collection through public import paths."""

import pytest

from paperstudio.ingest import ingest, open_tex_bundle
from paperstudio.ingest._visibility import visible_tex_nodes
from paperstudio.ingest.tex_metrics import analyze_tex_tree
from paperstudio.models import PatchOp, Project, ProjectState, Proposal
from paperstudio.patch import PatchError, apply_patches


def _write(root, files):
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode())
    return root / "main.tex"


@pytest.mark.parametrize("wrapper", ["footnote", "emph"])
@pytest.mark.parametrize("first", [True, False])
@pytest.mark.parametrize("directory", [True, False])
def test_nested_includes_lock_the_actual_editable_occurrence(tmp_path, wrapper, first, directory):
    direct = r"\input{shared}"
    nested = rf"\{wrapper}{{\input{{shared}}}}"
    entry = _write(tmp_path, {
        "main.tex": (nested + direct if first else direct + nested)
                    + r"\ifnum0=1 \input{shared}\fi",
        "shared.tex": "Shared.\r\n" + r"\input{inner}",
        "inner.tex": "Nested.",
    })
    doc = ingest(tmp_path if directory else entry)
    project = Project(name="Test", project_dir=str(tmp_path), format="latex", entrypoint=entry.name)
    state = ProjectState(project=project, files=doc.files, nodes=doc.nodes)
    for file in (f for f in doc.files if f.path in {"shared.tex", "inner.tex"}):
        assert len(file.occurrence_ids) == 2
        prose, = [n for n in doc.nodes if n.anchor.source_file_id == file.id and not n.read_only]
        anchor = prose.anchor
        assert anchor.occurrence_id == file.occurrence_ids[int(first)]
        assert doc.objects[file.id][anchor.byte_start:anchor.byte_end] == prose.text.encode()
        state.proposals = [Proposal(status="accept", suggested_ops=[
            PatchOp(op="replace", anchor=anchor, new_text="Changed.")])]
        with pytest.raises(PatchError, match="shared_source"):
            apply_patches(state, doc.objects, shared_policy="reject")
    assert len(doc.files) == 3
    words = doc.metadata["tex_metrics"]["regions"]["main_body"]["prose_words"]
    assert words == (2 if wrapper == "footnote" else 4)


@pytest.mark.parametrize("directory", [False, True])
def test_active_assets_and_split_float_survive_import(tmp_path, directory):
    entry = _write(tmp_path, {
        "main.tex": r"""\input{defs}
\providecommand{\Stem}{decoy}
\graphicspath{{graphics/}}
\begin{document}
\begin{figure}
\ifnum0=1\includegraphics{decoy}\else\panel{A}\fi
\input{draw/curve.tikz}
\begin{tikzpicture}\addplot table {data/other.csv};\end{tikzpicture}
\caption{Two measurements.}\label{fig:pair}
\end{figure}
\end{document}""",
        "defs.tex": r"\newcommand{\Stem}{real}\NewDocumentCommand{\panel}{m}{\includegraphics{\Stem#1.pdf}}",
        "draw/curve.tikz": r"""\begin{tikzpicture}
\pgfplotstableread[col sep=comma]{data/raw.csv}\records
\addplot table[x=x,y=y] {\records};
\end{tikzpicture}""",
        "graphics/realA.pdf": b"%PDF-\xff",
        "graphics/decoy.pdf": b"unused",
        "data/raw.csv": "x,y\r\n1,2\r\n",
        "data/other.csv": "x,y\n3,4\n",
    })
    doc = ingest(tmp_path if directory else entry)
    sealed = {f.path: doc.objects[f.id] for f in doc.files}
    assert {"draw/curve.tikz", "graphics/realA.pdf", "data/raw.csv", "data/other.csv"} <= sealed.keys()
    assert ("graphics/decoy.pdf" in sealed) == directory
    assert sealed["data/raw.csv"] == b"x,y\r\n1,2\r\n"
    assert all(f.read_only for f in doc.files if f.path.endswith((".pdf", ".csv", ".tikz")))
    figure, = [n for n in doc.nodes if n.type == "figure"]
    caption, = [n for n in doc.nodes if n.text == r"\caption{Two measurements.}"]
    assert caption.parent_id == figure.id and not caption.read_only
    assert not doc.warnings
    assert doc.metadata["tex_metrics"] == analyze_tex_tree(tmp_path, "main.tex", files=sealed)
    assert doc.metadata["tex_metrics"]["status"] == "VERIFIED"


@pytest.mark.parametrize("command", [
    r"\addplot table[col sep=comma] {data/absent.csv};",
    r"\pgfplotstableread{data/absent.csv}\points",
])
@pytest.mark.parametrize("external", [False, True])
def test_missing_plot_data_is_never_verified(tmp_path, external, command):
    picture = r"\begin{tikzpicture}" + command + r"\end{tikzpicture}"
    body = r"\input{curve.tikz}" if external else picture
    files = {"main.tex": r"\begin{figure}" + body + r"\caption{Plot.}\end{figure}"}
    if external:
        files["curve.tikz"] = picture
    entry = _write(tmp_path, files)
    for source in (entry, tmp_path):
        doc = ingest(source)
        assert doc.metadata["tex_metrics"]["status"] == "REVIEW_REQUIRED"
        assert any("absent.csv" in warning for warning in doc.warnings)
    assert open_tex_bundle("main.tex", files)["status"] == "HOLD"


def test_visible_nodes_and_metrics_share_branch_and_opaque_policy(tmp_path):
    entry = _write(tmp_path, {
        "main.tex": r"""\NewDocumentCommand{\unused}{m}{\section{Decoy}#1}
\begin{SaveVerbatim}{demo}\section{Decoy}\input{absent}\end{SaveVerbatim}
\VerbatimInput[
 label={\section{Decoy}\input{absent}}
]{example.txt}
\ifnum0=1 \section{Decoy}\else Active words.\fi
\section{Results}Observed values.""",
    })
    doc = ingest(entry)
    reading = " ".join(n.text for n in visible_tex_nodes(doc.nodes))
    assert "Decoy" not in reading and "Active words." in reading
    assert not doc.warnings
    assert doc.metadata["tex_metrics"]["regions"]["main_body"]["prose_words"] == 4
    assert [s["title"] for s in doc.metadata["tex_metrics"]["section_details"]] == ["Results"]


def test_macro_prose_keeps_token_boundaries_and_source_of_invocation(tmp_path):
    entry = _write(tmp_path, {
        "main.tex": "\\input{defs}\r\n\\statement{Results}",
        "defs.tex": r"\NewDocumentCommand{\statement}{m}{\section{#1}A pre-trained model scores 0.5.}",
    })
    metrics = ingest(entry).metadata["tex_metrics"]
    section, = metrics["section_details"]
    assert section["title"] == "Results" and section["prose_words"] == 5
    assert (section["file"], section["line"], section["defined_in"]) == ("main.tex", 2, "defs.tex")


def test_missing_external_picture_holds_and_unused_graphics_are_not_imported(tmp_path):
    entry = _write(tmp_path, {
        "main.tex": r"\iffalse\includegraphics{decoy.pdf}\else\input{missing.tikz}\fi",
        "decoy.pdf": b"Unused",
    })
    doc = ingest(entry)
    assert [f.path for f in doc.files] == ["main.tex"]
    assert doc.metadata["tex_metrics"]["status"] == "REVIEW_REQUIRED"
    assert any(issue["at"] == "missing.tikz" for issue in doc.metadata["tex_path_issues"])


def test_sealed_inventory_includes_active_plot_data_only():
    result = open_tex_bundle("main.tex", {
        "main.tex": r"\begin{figure}\input{plot.tikz}\end{figure}",
        "plot.tikz": r"\begin{tikzpicture}\addplot table {plot.csv};\end{tikzpicture}",
        "plot.csv": "x,y\n1,2",
        "decoy.csv": "x,y\n3,4",
    })
    assert result["status"] == "PASS"
    assert result["facts"]["used_files"] == ["main.tex", "plot.csv", "plot.tikz"]
