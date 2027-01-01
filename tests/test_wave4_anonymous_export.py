"""Check the actual anonymous release and review members, including TeX inputs."""

from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from paperstudio.patch.export import _PUBLIC_EXTENSIONS, anonymous_source_allowed
from paperstudio.release import ExportLeak, scan_export_bytes
from paperstudio.release.review import build_review_bundle_bytes
from paperstudio.service import PaperStudioService
from tests._valid_pdf import make_valid_pdf


def _paper(tmp_path, suffix, byline):
    source = tmp_path / "source"
    source.mkdir()
    helper = "credits" + suffix
    files = {
        "main.tex": b"\n".join([
            rb"\documentclass{article}", rb"\title{A Measurement Study}",
            rb"\input{" + helper.encode() + b"}", rb"\begin{document}", rb"\maketitle",
            rb"We compare two estimates.", rb"\end{document}",
        ]),
        helper: byline,
    }
    for name, data in files.items():
        (source / name).write_bytes(data)
    service = PaperStudioService()
    project = service.open_project(source, project_dir=tmp_path / "study.paperproject")
    return service, project.id, files


@pytest.mark.parametrize("suffix", [".def", ".cfg", ".clo", ".inc", ".png"])
def test_pre_title_input_byline_blocks_draft_and_review(tmp_path, suffix):
    service, pid, _ = _paper(tmp_path, suffix, rb"\author{Real Name}")
    destination = tmp_path / "draft"
    with pytest.raises(ExportLeak) as draft:
        service.export_project(pid, destination, export_kind="draft")
    assert not destination.exists()
    with pytest.raises(ExportLeak) as review:
        build_review_bundle_bytes(service, pid, mode="accepted")
    for error in (draft, review):
        assert error.value.reason == "LOCAL_IDENTITY"
        assert "Real Name" not in str(error.value)


@pytest.mark.parametrize("suffix", [".def", ".cfg", ".clo", ".inc"])
def test_anonymous_pre_title_input_is_included_byte_for_byte(tmp_path, suffix):
    service, pid, files = _paper(tmp_path, suffix, rb"\author{Anonymous}")
    destination = tmp_path / "draft"
    result = service.export_project(pid, destination, export_kind="draft")
    assert result.success and result.export_mode == "anonymous"
    _, payload = build_review_bundle_bytes(service, pid, mode="accepted")
    with ZipFile(BytesIO(payload)) as archive:
        for name, data in files.items():
            assert (destination / name).read_bytes() == data
            assert archive.read("revised_manuscript/" + name) == data


def test_rendered_draft_with_a_pre_title_byline_is_private_only(tmp_path, monkeypatch):
    service, pid, files = _paper(tmp_path, ".def", rb"\author{Real Name}")
    rendered = make_valid_pdf("Real Name")

    def compile_pdf(snapshot, paths, entry, output):
        assert entry == Path("main.tex")
        assert {path.as_posix(): snapshot[key] for key, path in paths.items()} == files
        output.write_bytes(rendered)
        return "compiled", ""

    monkeypatch.setattr("paperstudio.v8.materialize.compile_latex_to_pdf", compile_pdf)
    destination = tmp_path / "draft"
    with pytest.raises(ExportLeak) as error:
        service.export_project(pid, destination, export_kind="draft", compile_tex=True)
    assert error.value.reason == "LOCAL_IDENTITY" and not destination.exists()
    private = service.export_project(pid, tmp_path / "audit", export_kind="draft",
                                     export_mode="private_audit", compile_tex=True)
    assert private.success and Path(private.compiled_pdf_path).read_bytes() == rendered


# A plain-text TeX input can have an image suffix. PDF members require a valid PDF.
_TEX_INPUTS = {".tex", ".ltx", ".sty", ".cls", ".def", ".cfg", ".clo", ".inc", ".bbl",
               ".bib", ".bst", ".bbx", ".cbx", ".lbx", ".pdf_tex", ".tikz", ".pgf"}
_PATH = "/Research & Data/draft.tex"


@pytest.mark.parametrize("suffix", sorted((_PUBLIC_EXTENSIONS - {".pdf"}) | _TEX_INPUTS) + ["．ＤＥＦ"])
def test_admission_and_publication_scan_agree_for_every_text_input(suffix):
    name = "inputs/credits" + suffix.upper()
    assert anonymous_source_allowed(name)
    for body, reason in [(r"\author{Real Name}", "LOCAL_IDENTITY"), (_PATH, "LOCAL_PATH")]:
        assert scan_export_bytes(name, body.encode("utf-16"), publication=True) == {
            "status": "BLOCK", "reason": reason, "at": name, "facts": {},
        }
    assert scan_export_bytes(name, rb"\author{Anonymous}", publication=True)["status"] == "PASS"


@pytest.mark.parametrize("metadata", [
    r"\pdfinfo{/Title (A Study) /Author (Real Name)}",
    r"\pdfinfo{/Author <5265616C204E616D65>}",
    r"\pdfinfo{/Author (Anonymous) /Creator(Real Name)}",
    r"\pdfinfo{/Subject (Real \(Name\))}",
    r"\address{Example University}",
    r"\hypersetup{pdfauthor=Anonymous] Real Name, pdftitle={A Study}}",
    r"\hypersetup{pdfauthor=] Real Name}",
    r"\usepackage[pdfauthor={Anonymous] Real Name}]{hyperref}",
    r"\hypersetup{pdfcreator={Real Name}}",
    r"\hypersetup{pdfsubject={Real Name}}",
])
def test_publication_detects_identities_in_metadata_and_addresses(metadata):
    result = scan_export_bytes("credits.def", metadata.encode(), publication=True)
    assert (result["status"], result["reason"]) == ("BLOCK", "LOCAL_IDENTITY")
    assert "Real Name" not in repr(result)


@pytest.mark.parametrize(("name", "source"), [
    ("references.bib", "@article{sample,\n  author = {Writer, Example},\n  title = {A Study}\n}"),
    ("credits.cfg", r"\pdfinfo{/Title (A Study) /Author (Anonymous) /Creator (LaTeX) /Subject ()}"),
    ("credits.def", r"\pdfinfo{/Title (A Study)/Author(Anonymous)/Creator(LaTeX)/Subject()}"),
    ("paper.tex", r"\address{Anonymous Institution}\usepackage[pdfauthor=Anonymous]{hyperref}"),
    ("paper.tex", r"\hypersetup{pdftitle={A study [revised]}, pdfauthor={Anonymous Authors}}"),
])
def test_cited_authors_and_anonymous_metadata_remain_publishable(name, source):
    assert scan_export_bytes(name, source.encode(), publication=True)["status"] == "PASS"


@pytest.mark.parametrize("path", [
    r"\verb|" + _PATH + "|", r"\path{/Research \& Data/draft.tex}",
    r"\pdfinfo{/Title (" + _PATH + ")/Author(Anonymous)}",
    "/Research%20%26%20Data/draft.tex", "/Research (v2)/draft.tex", "/Research[1]/draft.tex",
    r"$a /b/c+d.tex$", r"$a /b/c+d/notes.tex$", r"\verb|$a /b/c+d$|",
])
def test_operators_do_not_hide_paths_in_the_same_file(path):
    for body in (path, r"$a /b/c+d$" + "\n" + path):
        assert scan_export_bytes("graph.tikz", body.encode(), publication=True)["reason"] == "LOCAL_PATH"


@pytest.mark.parametrize("formula", [
    r"$a /b/c+d$", r"$a /b/c+ d$", r"\(a /b/c-d\)", r"\[x /y/z+1=0\]",
    r"\begin{align*}a /b/c+d &= e\end{align*}",
])
def test_spaced_chained_division_followed_by_an_operator_is_clean(formula):
    assert scan_export_bytes("proof.tex", formula.encode(), publication=True)["status"] == "PASS"
