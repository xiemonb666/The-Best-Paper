"""A PDF may already contain effects of inputs not copied into a public draft."""

from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from paperstudio.release import ExportLeak
from paperstudio.release.review import build_review_bundle_bytes
from paperstudio.service import PaperStudioService
from tests._valid_pdf import make_valid_pdf


def _project(tmp_path, preamble, helper):
    source = tmp_path / "source"
    source.mkdir()
    files = {
        "main.tex": b"\n".join((
            rb"\documentclass{article}\title{An Experiment}", preamble,
            rb"\begin{document}\maketitle We measure two samples.\end{document}",
        )),
        "credits.custom": helper,
        "notes.custom": rb"\author{Private Notes}",
    }
    if b"outer.def" in preamble:
        files["outer.def"] = rb"\input{credits.custom}"
    if b"usepackage" in preamble:
        files["credits.sty"] = rb"\ProvidesPackage{credits}\input{credits.custom}"
        files["unused.sty"] = rb"\ProvidesPackage{unused}\input{notes.custom}"
    for name, data in files.items():
        (source / name).write_bytes(data)
    service = PaperStudioService()
    pid = service.open_project(source, project_dir=tmp_path / "study.paperproject").id
    return service, pid


@pytest.mark.parametrize("preamble", [
    rb"\input{credits.custom}",
    rb"\input{outer.def}",
    rb"\usepackage{credits}",
    rb"\newcommand{\credits}{credits.custom}\input{\credits}",
])
def test_omitted_active_tex_input_cannot_leak_into_render_or_review(tmp_path, monkeypatch, preamble):
    service, pid = _project(tmp_path, preamble, rb"\author{Real Name}")
    rendered = make_valid_pdf("Real Name")

    def compile_pdf(snapshot, paths, entry, output):
        assert entry == Path("main.tex")
        assert {path.as_posix(): snapshot[key] for key, path in paths.items()}["credits.custom"] == rb"\author{Real Name}"
        output.write_bytes(rendered)
        return "compiled", ""

    monkeypatch.setattr("paperstudio.v8.materialize.compile_latex_to_pdf", compile_pdf)
    target = tmp_path / "anonymous"
    with pytest.raises(ExportLeak) as draft:
        service.export_project(pid, target, compile_tex=True, export_kind="draft")
    assert not target.exists() and draft.value.reason == "LOCAL_IDENTITY"
    with pytest.raises(ExportLeak) as review:
        build_review_bundle_bytes(service, pid, mode="accepted")
    assert review.value.reason == "LOCAL_IDENTITY"
    private = service.export_project(pid, tmp_path / "audit", compile_tex=True,
                                     export_kind="draft", export_mode="private_audit")
    assert private.success and Path(private.compiled_pdf_path).read_bytes() == rendered


def test_inactive_excluded_inputs_stay_private_without_blocking_publication(tmp_path):
    service, pid = _project(
        tmp_path, rb"\iffalse\usepackage{unused}\input{notes.custom}\fi\usepackage{credits}", rb"\author{Anonymous}",
    )
    output = service.export_project(pid, tmp_path / "draft", export_kind="draft")
    assert output.success and set(output.files) == {"main.tex", "credits.sty", "unused.sty"}
    _, payload = build_review_bundle_bytes(service, pid, mode="accepted")
    with ZipFile(BytesIO(payload)) as archive:
        assert "revised_manuscript/main.tex" in archive.namelist()
        assert not any(name.endswith(".custom") for name in archive.namelist())
