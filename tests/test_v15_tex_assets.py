"""Direct entrypoint import must preserve localized metadata and support bytes."""

from hashlib import sha256

import pytest

from paperstudio.ingest import ingest


@pytest.mark.parametrize("environment", [
    "wrapfigure", "SCfigure", "sidewaysfigure", "minipage", "center", "tcolorbox", "subequations",
])
def test_wrapper_dependencies_and_metadata(tmp_path, environment):
    entry = tmp_path / "paper.tex"
    entry.write_text(
        r"\begin{" + environment + "}\n"
        r"\includegraphics[width=.5\linewidth]{chart}\label{fig:cost}" "\n"
        r"\ref{sec:data}\citep[see][p. 4]{alpha,beta}" "\n"
        r"% \includegraphics{ignored}\label{wrong}" "\n"
        r"\iffalse\includegraphics{ignored}\cite{ghost}\fi" "\n"
        r"\newcommand{\nevercalled}{\label{ghost}}" "\n"
        r"\begin{verbatim}\ref{ghost}\end{verbatim}" "\n"
        r"\end{" + environment + "}", encoding="utf-8")
    image = b"\x89PNG\x00\xff"
    (tmp_path / "chart.png").write_bytes(image)
    (tmp_path / "ignored.png").write_bytes(b"not an asset")
    bundle = ingest(entry)
    assert [f.path for f in bundle.files] == ["paper.tex", "chart.png"]
    assert bundle.objects[bundle.files[1].id] == image
    wrapper, = bundle.nodes
    assert wrapper.metadata["environment"] == environment
    assert wrapper.metadata["includegraphics"] == ["chart"]
    assert wrapper.label == "fig:cost"
    assert wrapper.metadata["labels"] == ["fig:cost"]
    assert wrapper.metadata["refs"] == ["sec:data"]
    assert wrapper.metadata["cites"] == ["alpha", "beta"]
    assert not bundle.warnings


def test_single_tex_support_files_are_byte_preserved_and_never_executed(tmp_path):
    entry = tmp_path / "draft.tex"
    entry.write_text(r"\section{A}The paper.", encoding="utf-8")
    (tmp_path / "figures").mkdir()
    (tmp_path / "other_project").mkdir()
    (tmp_path / "scripts-backup").mkdir()
    support = {
        "local.sty": b"\xff\x00", "journal.cls": b"a\r\n", "named.bst": b"\xff",
        "draft.bbl": b"compiled references", "plot.py": b"raise RuntimeError()",
        "figures/make.R": b"\xef\xbb\xbf", "figures/plot.jl": b"x",
        "figures/view.m": b"m", "figures/model.gp": b"gp",
    }
    for name, data in support.items():
        (tmp_path / name).write_bytes(data)
    for name in ("other_project/build.py", "scripts-backup/other.py", "other.tex", "notes.txt", ".hidden.sty"):
        (tmp_path / name).write_bytes(b"unrelated")
    bundle = ingest(entry)
    assets = {f.path: f for f in bundle.files if f.path != "draft.tex"}
    assert set(assets) == set(support)
    for name, file in assets.items():
        assert file.read_only
        assert bundle.objects[file.id] == support[name]
        assert file.sha256 == sha256(support[name]).hexdigest()


def test_macro_graphics_resolve_only_active_calls_and_keep_unreferenced_images_private(tmp_path):
    (tmp_path / "panels").mkdir()
    for name in ("used", "irrelevant", "inactive"):
        (tmp_path / "panels" / f"{name}.pdf").write_bytes(name.encode())
    entry = tmp_path / "draft.tex"
    entry.write_bytes(rb"""\documentclass{article}
\newcommand{\panel}[1]{\includegraphics[width=\linewidth]{panels/#1}}
\newcommand{\unused}{\includegraphics{panels/irrelevant.pdf}}
\begin{document}
\begin{figure}
\iffalse\panel{inactive}\else\panel{used}\fi
\end{figure}
\end{document}""")
    bundle = ingest(entry)
    assert {f.path for f in bundle.files} == {"draft.tex", "panels/used.pdf"}
    assert bundle.metadata["tex_metrics"]["status"] == "VERIFIED"
    assert not bundle.warnings
