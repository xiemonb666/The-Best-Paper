"""Exercise anonymous publication with a stored, multi-file LaTeX project."""

from io import BytesIO
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from paperstudio.release import ExportLeak
from paperstudio.release.review import build_review_bundle_bytes
from paperstudio.server.app import create_app
from paperstudio.service import PaperStudioService


def _open_paper(tmp_path, *, preamble=b"", body=b"", package=b"", document_class=b""):
    source = tmp_path / "source"
    source.mkdir()
    files = {
        "main.tex": b"\n".join([
            rb"\documentclass{workshop}", rb"\usepackage{credits}", rb"\usepackage{hyperref}",
            preamble, rb"\begin{document}", b"We compare two estimates.", body, rb"\end{document}",
        ]),
        "workshop.cls": b"\n".join([
            rb"\ProvidesClass{workshop}", rb"\LoadClass{amsart}",
            rb"\providecommand{\affiliation}[1]{}", document_class,
        ]),
        "credits.sty": rb"\ProvidesPackage{credits}" + b"\n" + package,
    }
    for name, data in files.items():
        (source / name).write_bytes(data)
    service = PaperStudioService()
    project = service.open_project(source, project_dir=tmp_path / "study.paperproject")
    return service, project.id, files


@pytest.mark.parametrize(("source", "reason"), [
    ({"preamble": rb"\author[Synthetic Writer]{Anonymous}"}, "LOCAL_IDENTITY"),
    ({"preamble": rb"\hypersetup{pdfauthor=Synthetic Writer,pdftitle={Study}}"}, "LOCAL_IDENTITY"),
    ({"preamble": rb"\hypersetup{pdfauthor = Synthetic Writer}"}, "LOCAL_IDENTITY"),
    ({"package": rb"\author{Synthetic Writer}"}, "LOCAL_IDENTITY"),
    ({"document_class": rb"\affiliation{Synthetic University}"}, "LOCAL_IDENTITY"),
    ({"body": rb"\verb|/Research Data/Synthetic Study/results.csv|"}, "LOCAL_PATH"),
    ({"body": rb"\verb|" + b"\\".join((b"C:", b"Users", b"Synthetic Writer", b"results.csv|"))},
     "LOCAL_PATH"),
])
def test_anonymous_draft_and_review_block_leaks_before_publication(tmp_path, source, reason):
    service, pid, _ = _open_paper(tmp_path, **source)
    destination = tmp_path / "draft"
    with pytest.raises(ExportLeak) as draft:
        service.export_project(pid, destination, export_kind="draft")
    assert not destination.exists()
    with pytest.raises(ExportLeak) as review:
        build_review_bundle_bytes(service, pid)
    for error in (draft, review):
        assert error.value.reason == reason
        assert "Synthetic" not in str(error.value)


def test_anonymous_draft_and_zip_preserve_math_and_local_helpers(tmp_path):
    service, pid, files = _open_paper(
        tmp_path, preamble=rb"\author[Anonymous]{Anonymous}\hypersetup{pdfauthor=Anonymous}",
        body=rb"Compare $n:\|x\|$, $F:\|A\|_2\le 1$, $a/b/c$, $a /b/c\le 2$ and $\|x\|/b/c$.",
    )
    destination = tmp_path / "draft"
    result = service.export_project(pid, destination, export_kind="draft")
    assert result.success and result.export_mode == "anonymous"
    _, payload = build_review_bundle_bytes(service, pid, mode="accepted")
    with ZipFile(BytesIO(payload)) as archive:
        for name, data in files.items():
            assert archive.read("revised_manuscript/" + name) == data
            assert (destination / name).read_bytes() == data


def test_download_checks_the_packaged_snapshot_even_after_local_cleanup(tmp_path):
    service, pid, files = _open_paper(tmp_path, package=rb"\author{Synthetic Writer}")
    (tmp_path / "source/credits.sty").write_bytes(rb"\author{Anonymous}")
    url = f"/api/projects/{pid}/review-bundle.zip"
    with TestClient(create_app(service, workspace_root=tmp_path / "work")) as client:
        blocked = client.get(url)
        assert blocked.status_code == 400
        assert "Anonymous export" in blocked.json()["detail"]
        assert "Synthetic Writer" not in blocked.text
        private = client.get(url, params={"export_mode": "private_audit"})
        assert private.status_code == 200
        with ZipFile(BytesIO(private.content)) as archive:
            assert archive.read("revised_manuscript/credits.sty") == files["credits.sty"]
