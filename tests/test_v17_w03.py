"""Anonymous publication boundaries and all-or-nothing private recovery."""

from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import subprocess
from zipfile import ZipFile

import pytest

from paperstudio.ingest import SourceMap
from paperstudio.models import PatchOp, Project, ProjectState, Proposal, SourceFile, ValidationReport
from paperstudio.patch import apply_patches, export
from tests._valid_pdf import make_valid_pdf


def _snapshot(tmp_path, *, latex=False, extra=None):
    old = "Byline Removed, removed@example.org"
    entry = "paper.tex" if latex else "paper.md"
    data = {entry: (old + "\r\nThe result holds.\r\n").encode(),
            "tables/plot.csv": b"x,y\r\n1,2\r\n", **(extra or {})}
    files = [
        SourceFile(path=name, sha256=sha256(raw).hexdigest(), size_bytes=len(raw),
                   encoding="utf-8" if name == entry else None, read_only=name != entry)
        for name, raw in data.items()
    ]
    anchor = SourceMap(data[entry]).anchor(files[0].id, 0, len(old))
    proposal = Proposal(status="accept", source_anchors=[anchor], suggested_ops=[
        PatchOp(op="replace", anchor=anchor, new_text="Anonymous submission"),
    ])
    state = ProjectState(
        project=Project(name="Paper", project_dir=str(tmp_path / "draft.paperproject"),
                        format="latex" if latex else "markdown", entrypoint=entry),
        files=files, proposals=[proposal], source_directories=["tables", "author_notes/empty"],
    )
    originals = {file.id: data[file.path] for file in files}
    return state, originals, apply_patches(state, originals)


def _private(tmp_path):
    inputs = _snapshot(tmp_path, extra={"notes/report.html": b"<html>Byline Removed</html>"})
    target = tmp_path / "audit"
    result = export.export_files(*inputs, target, validation=ValidationReport(), export_mode="private_audit")
    assert result.success and Path(result.diff_path).is_file() and Path(result.reverse_path).is_file()
    assert b"removed@example.org" in Path(result.reverse_path).read_bytes()
    return target, inputs[1]


@pytest.mark.parametrize("finalize", [False, True])
def test_anonymous_export_never_stages_private_history(tmp_path, monkeypatch, finalize):
    inputs = _snapshot(tmp_path, extra={
        "review/REPORT.HTM": b"Byline Removed", "report.html": b"removed@example.org",
        "old/changes.diff": b"deleted", "archive/reverse.json": b"{}",
        "comparison/chapter.tex": b"deleted", "original_manuscript/plot.csv": b"deleted",
        "notes.md": b"Byline Removed", "preprint.pdf": make_valid_pdf("Byline Removed"),
        "private.zip": b"unexpected", "edit.log": b"Byline Removed",
    })
    writes = []
    write = export._write

    def record(path, raw):
        assert b"Byline Removed" not in raw and b"removed@example.org" not in raw
        writes.append(path.name)
        write(path, raw)

    monkeypatch.setattr(export, "_write", record)
    target = tmp_path / "public"
    result = export.export_files(*inputs, target, validation=ValidationReport(), finalize=finalize)
    assert result.success and result.diff_path is result.reverse_path is None
    assert set(result.files) == {"paper.md", "tables/plot.csv"}
    expected = {"paper.md", "tables", "tables/plot.csv"}
    if finalize:
        expected.add("EXPORT_MANIFEST.json")
        with pytest.raises(ValueError, match="private_audit"):
            export.restore_export(target, tmp_path / "invalid")
    assert {p.relative_to(target).as_posix() for p in target.rglob("*")} == expected
    assert set(writes) == {Path(name).name for name in expected if name != "tables"}
    assert (target / "paper.md").read_bytes() == b"Anonymous submission\r\nThe result holds.\r\n"


@pytest.mark.parametrize("payload", [
    b"Contact: keep-private@example.org",
    b"<HTML><body>Byline Removed</body></HTML>",
    b'{"version":2,"reverse_ops":[{"old":"Byline Removed"}]}',
    b"--- a/paper.md\n+++ b/paper.md\n@@ -1 +1 @@\n-Byline Removed\n+Anonymous\n",
    None,
])
def test_disguised_private_artifact_cannot_bypass_allowed_extension(tmp_path, payload):
    from paperstudio.release import ExportLeak

    if payload is None:
        buffer = BytesIO()
        with ZipFile(buffer, "w") as archive:
            archive.writestr("changes.diff", "Byline Removed")
        payload = buffer.getvalue()
    inputs = _snapshot(tmp_path, extra={"data/test.dat": payload})
    with pytest.raises(ExportLeak) as failure:
        export.export_files(*inputs, tmp_path / "public", validation=ValidationReport())
    assert "keep-private" not in str(failure.value)
    assert not (tmp_path / "public").exists()


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("fault", ["staging_write", "rename"])
def test_failed_restore_is_atomic_and_retryable(tmp_path, monkeypatch, existing, fault):
    source, originals = _private(tmp_path)
    target = tmp_path / "recovered"
    if existing:
        target.mkdir()
    before = set(tmp_path.iterdir())
    write, rename = export._write, Path.rename

    def fail_write(path, data):
        write(path, data)
        if path.name == "plot.csv":
            raise OSError("staging failure")

    def fail_rename(path, dest):
        if dest == target:
            assert (path / "paper.md").is_file() and (path / "tables/plot.csv").is_file()
            raise PermissionError("publication failure")
        return rename(path, dest)

    with monkeypatch.context() as errors:
        if fault == "staging_write":
            errors.setattr(export, "_write", fail_write)
        else:
            errors.setattr(Path, "rename", fail_rename)
        with pytest.raises(OSError, match="failure"):
            export.restore_export(source, target)
    assert set(tmp_path.iterdir()) == before
    if existing:
        assert not list(target.iterdir())
    assert export.restore_export(source, target) == originals
    assert (target / "author_notes/empty").is_dir()
    assert (target / "notes/report.html").read_bytes() == b"<html>Byline Removed</html>"
    assert (target / "paper.md").read_bytes().startswith(b"Byline Removed, removed@example.org")


def test_concurrent_creation_at_target_is_never_overwritten(tmp_path, monkeypatch):
    source, _ = _private(tmp_path)
    target = tmp_path / "recovered"
    publish = export._publish

    def concurrent_writer(tree, destination):
        destination.mkdir()
        (destination / "user.txt").write_bytes(b"concurrent")
        publish(tree, destination)

    monkeypatch.setattr(export, "_publish", concurrent_writer)
    with pytest.raises(FileExistsError):
        export.restore_export(source, target)
    assert (target / "user.txt").read_bytes() == b"concurrent"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["audit", "recovered"]


def test_directory_spelling_must_be_consistent_including_empty_folders():
    files = [("a", "assets/images/one.bin")]
    for other in ("Assets/two.bin", "assets/Images/two.bin", "ASSETS"):
        with pytest.raises(ValueError):
            export.validated_source_paths([*files, ("b", other)])
    with pytest.raises(ValueError, match="AMBIGUOUS_PATH"):
        export.validated_source_paths(files, directories=["Assets/images/empty"])
    assert export.validated_source_paths(files, directories=["assets/images/empty"]) == {
        "a": Path("assets/images/one.bin"),
    }


def test_only_current_includes_and_referenced_pdf_figures_are_released(tmp_path):
    inputs = _snapshot(tmp_path, latex=True, extra={
        "sections/active.tex": rb"\includegraphics{figures/plot.pdf}",
        "sections/removed.tex": b"Previous byline",
        "figures/plot.pdf": make_valid_pdf("graph"),
        "old.pdf": make_valid_pdf("Previous byline"),
    })
    state, originals, _ = inputs
    entry = state.files[0]
    entry_data = rb"\input{sections/active}\iffalse\includegraphics{old.pdf}\fi"
    entry.sha256 = sha256(entry_data).hexdigest()
    entry.size_bytes = len(entry_data)
    originals[entry.id] = entry_data
    state.proposals.clear()
    next(f for f in state.files if f.path.endswith("removed.tex")).occurrence_ids.append("old-visit")
    target = tmp_path / "public"
    result = export.export_files(state, originals, apply_patches(state, originals), target,
                                 validation=ValidationReport())
    assert result.success
    assert set(result.files) == {"paper.tex", "tables/plot.csv", "sections/active.tex", "figures/plot.pdf"}


def test_compiler_cannot_expand_anonymous_inventory(tmp_path, monkeypatch):
    from paperstudio.release import ExportLeak

    def injected(tree, _entry, *, out_pdf):
        (tree / "unapproved.csv").write_bytes(b"Previous byline")
        return "failed", "unapproved"

    monkeypatch.setattr(export, "_compile", injected)
    target = tmp_path / "public"
    with pytest.raises(ExportLeak, match="inventory"):
        export.export_files(*_snapshot(tmp_path, latex=True), target,
                            validation=ValidationReport(), compile_tex=True)
    assert not target.exists()


def test_report_request_does_not_restore_deleted_names_to_public_service_export(tmp_path):
    from paperstudio.release.package import verify_export_tree
    from paperstudio.service import PaperStudioService

    source = tmp_path / "source/study.md"
    source.parent.mkdir()
    source.write_bytes(b"# Study\n\nWe thank Lane Foss.\n")
    svc = PaperStudioService()
    project = svc.open_project(source, project_dir=tmp_path / "review.paperproject")
    anchor = next(n.anchor for n in svc.get_state(project.id).nodes if "Lane Foss" in n.text)
    svc.add_proposals(project.id, [Proposal(
        id="thanks", source_anchors=[anchor], actual_replacement_text="We thank the reviewers.",
    )])
    svc.decide_proposal(project.id, "thanks", "accept")
    target = tmp_path / "public"
    result = svc.export_project(project.id, target, export_kind="draft", include_report=True)
    assert result.success and result.diff_path is result.reverse_path is None
    assert set(verify_export_tree(target)["files"]) == {
        "study.md", "release_manifest.json", "UNVERIFIED_DRAFT_WARNING.txt",
    }
    assert not any(b"Lane Foss" in p.read_bytes() for p in target.rglob("*") if p.is_file())
    audit = tmp_path / "audit"
    private = svc.export_project(project.id, audit, export_mode="private_audit",
                                 export_kind="draft", include_report=True)
    assert private.success and (audit / "paperstudio_report.html").is_file()
    assert list(export.restore_export(audit, tmp_path / "restore").values()) == [source.read_bytes()]


def test_committed_restore_needs_no_backup_cleanup(tmp_path, monkeypatch):
    source, originals = _private(tmp_path)

    def locked(*args, **kwargs):
        raise PermissionError("locked backup")

    monkeypatch.setattr(export.shutil, "rmtree", locked)
    assert export.restore_export(source, tmp_path / "recovered") == originals


@pytest.mark.parametrize("engine_status", ["compiled", "failed", "timeout"])
def test_anonymous_compiler_status_without_compiler_log(tmp_path, monkeypatch, engine_status):
    inputs = _snapshot(tmp_path, latex=True)
    suffix = ".exe" if os.name == "nt" else ""
    executable = tmp_path / ("tectonic" + suffix)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path))
    for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        monkeypatch.setenv(key, str(tmp_path))
    monkeypatch.setattr(export.shutil, "which",
                        lambda name: str(executable) if name == executable.name else None)
    assert export.detect_tex_compilers() == {"tectonic": str(executable)}

    def run(argv, **kwargs):
        assert argv[0] == str(executable) and "--only-cached" in argv
        assert not (kwargs["cwd"] / "reverse.json").exists()
        kwargs["stdout"].write(b"Private diagnostic: removed@example.org")
        if engine_status == "timeout":
            raise subprocess.TimeoutExpired(argv, 60)
        if engine_status == "compiled":
            out = Path(argv[argv.index("--outdir") + 1])
            (out / "paper.pdf").write_bytes(make_valid_pdf("compiled"))
        return subprocess.CompletedProcess(argv, int(engine_status == "failed"))

    monkeypatch.setattr(export.subprocess, "run", run)
    target = tmp_path / "public"
    result = export.export_files(*inputs, target, validation=ValidationReport(), compile_tex=True)
    assert result.success and result.compiler_status == engine_status and not result.compiler_log
    assert (target / "compiled/paper.pdf").is_file() == (engine_status == "compiled")
