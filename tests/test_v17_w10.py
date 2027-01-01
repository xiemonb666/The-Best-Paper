"""Artifact publication must survive process death on either side of COMMIT."""

from hashlib import sha256
from pathlib import Path
import subprocess
import sys

import pytest

from paperstudio.models import IngestResult, PdfPageInfo, Project, ProjectState, SourceFile
from paperstudio.storage import ProjectStore, _publication, snapshot
from paperstudio.storage.sidecars import sidecar_transition


def _write(path: Path, value: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(value)


def _source(name: str, raw: bytes) -> SourceFile:
    return SourceFile(path=name, sha256=sha256(raw).hexdigest(), size_bytes=len(raw))


@pytest.fixture
def store(tmp_path):
    db = ProjectStore(tmp_path / "paper")
    project = Project(name="Clouds", project_dir=str(db.project_dir), entrypoint="paper.md", format="markdown")
    file = _source(project.entrypoint, b"Clouds")
    state = ProjectState(project=project, files=[file], companion_pdf_sha256="a" * 64,
                         pdf_pages=[PdfPageInfo(page=1, width=10, height=10, image_filename="ignored")])
    db.create(state, {file.id: b"Clouds"})
    for name in ("analysis/latest.json", "v8/old.json", "render/before_p001.png", "pdf/original.pdf"):
        _write(db.project_dir / "artifacts" / name, b"first")
    return db


def _reset(store):
    previous = store.load()
    with sidecar_transition(store, previous, action="rollback_project") as switch:
        return store.sync_sources(previous, {previous.files[0].id: b"Clouds"}, action="rollback_project",
                                  expected_version=previous.project.version, before_commit=switch)


_CRASH = """
import os
import sys
from paperstudio.storage import ProjectStore, _publication, snapshot
from paperstudio.storage.sidecars import sidecar_transition
store = ProjectStore(sys.argv[1])
previous = store.load()
target = previous.model_copy(deep=True)
target.companion_pdf_sha256 = None
target.revised_pdf_sha256 = "b" * 64
target.pdf_pages[0].side = "after"
root = store.project_dir / "artifacts"
with (snapshot.layout_transition(store, previous, target) as protect,
      sidecar_transition(store, previous, action="rollback_project") as switch):
    def publish(saved):
        switch(saved)
        protect()
        (root / "pdf/original.pdf").unlink()
        (root / "render/before_p001.png").unlink()
        (root / "pdf/revised.pdf").write_bytes(b"second")
        (root / "render/after_p001.png").write_bytes(b"second")
    store.sync_sources(target, {target.files[0].id:b"Clouds"}, action="rollback_project",
                       expected_version=0, before_commit=publish)
    if sys.argv[2] == "before":
        os._exit(90)
    _publication.cleanup = lambda directory: os._exit(91)
"""


@pytest.mark.parametrize("moment", ["before", "after"])
def test_real_process_death_recovers_only_uncommitted_swaps(store, moment):
    result = subprocess.run([sys.executable, "-B", "-c", _CRASH, str(store.project_dir), moment], timeout=30)
    committed = moment == "after"
    assert result.returncode == 90 + committed
    assert _publication.pending(store.project_dir)
    reopened = ProjectStore(store.project_dir)
    head = reopened.load()
    assert head.project.version == len(reopened.history()) == int(committed)
    assert not _publication.pending(store.project_dir)
    root = store.project_dir / "artifacts"
    expected = {"render/after_p001.png": b"second", "pdf/revised.pdf": b"second"} if committed else {
        name: b"first" for name in ("analysis/latest.json", "v8/old.json", "render/before_p001.png", "pdf/original.pdf")
    }
    assert {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()} == expected
    assert ProjectStore(store.project_dir).load() == head


def test_locked_backup_cleanup_does_not_compensate_even_on_reopen(store, monkeypatch):
    root = store.project_dir / "artifacts"
    previous = store.load()
    target = previous.model_copy(deep=True)
    target.pdf_pages.clear()
    page = root / "render/before_p001.png"
    pdf = root / "pdf/original.pdf"

    def locked(*args, **kwargs):
        raise PermissionError(32, "Sharing violation")

    with monkeypatch.context() as patch:
        patch.setattr(_publication.shutil, "rmtree", locked)
        with snapshot.layout_transition(store, previous, target) as protect, store.atomic():
            protect()
            page.unlink()
            pdf.write_bytes(b"second")
            saved = store.save(target, action="attach_pdf", expected_version=0)
        assert _publication.pending(store.project_dir)
        assert ProjectStore(store.project_dir).load() == saved
        assert not page.exists() and pdf.read_bytes() == b"second"
    assert store.load() == saved
    assert not page.exists() and pdf.read_bytes() == b"second"
    assert not _publication.pending(store.project_dir)


def test_late_failed_undo_keeps_new_sidecar_edits_and_restores_untouched_siblings(store):
    previous = _reset(store)
    root = store.project_dir / "artifacts"
    for name in ("analysis/latest.json", "v8/old.json", "v8/other.json"):
        _write(root / name, b"second")
    with pytest.raises(OSError, match="abort"):
        with sidecar_transition(store, previous, action="undo") as switch:
            store.undo(expected_version=1, before_commit=switch)
            assert (root / "analysis/latest.json").read_bytes() == b"first"
            for name in ("analysis/latest.json", "v8/old.json", "v8/new.json"):
                _write(root / name, b"concurrent")
            raise OSError("abort")
    assert store.load() == previous
    assert (root / "v8/other.json").read_bytes() == b"second"
    for name in ("analysis/latest.json", "v8/old.json", "v8/new.json"):
        assert (root / name).read_bytes() == b"concurrent"


def test_nested_savepoint_compensates_just_its_own_publication(store):
    with store.atomic():
        current = _reset(store)
        root = store.project_dir / "artifacts"
        assert not (root / "analysis/latest.json").exists()
        with pytest.raises(RuntimeError, match="abort"):
            with sidecar_transition(store, current, action="undo") as switch:
                store.undo(expected_version=1, before_commit=switch)
                assert (root / "analysis/latest.json").is_file()
                raise RuntimeError("abort")
        assert store.load() == current
        assert not (root / "analysis/latest.json").exists()
    assert store.load() == current
    assert not _publication.pending(store.project_dir)


def test_interrupted_compensation_is_retried_from_durable_backups(store, monkeypatch):
    previous = store.load()
    page = store.project_dir / "artifacts/render/before_p001.png"
    recover = snapshot._rollback_layout

    def interrupted(*args):
        recover(*args)
        raise PermissionError(32, "sharing violation during rollback")

    with monkeypatch.context() as patch:
        patch.setattr(snapshot, "_rollback_layout", interrupted)
        with pytest.raises(PermissionError, match="sharing violation"):
            with snapshot.layout_transition(store, previous, previous) as protect, store.atomic():
                protect()
                page.write_bytes(b"uncommitted")
                store.save(previous, action="attach_pdf", expected_version=0)
                raise RuntimeError("late failure")
    assert _publication.pending(store.project_dir)
    assert ProjectStore(store.project_dir).load() == previous
    assert page.read_bytes() == b"first"
    assert not _publication.pending(store.project_dir)


def test_replaying_tree_merge_keeps_identical_sibling_and_concurrent_addition(store, monkeypatch):
    from paperstudio.storage import sidecars

    current = _reset(store)
    root = store.project_dir / "artifacts/v8"
    _write(root / "old.json", b"first")
    recover = sidecars._rollback_sidecars

    def interrupted(*args):
        recover(*args)
        raise PermissionError(32, "interrupted after tree merge")

    with monkeypatch.context() as patch:
        patch.setattr(sidecars, "_rollback_sidecars", interrupted)
        with pytest.raises(PermissionError, match="tree merge"):
            with sidecar_transition(store, current, action="undo") as switch:
                store.undo(expected_version=1, before_commit=switch)
                _write(root / "concurrent.json", b"external")
                raise RuntimeError("abort")
    assert ProjectStore(store.project_dir).load() == current
    assert (root / "old.json").read_bytes() == b"first"
    assert (root / "concurrent.json").read_bytes() == b"external"


def test_locked_backup_never_invalidates_the_next_commit(store, monkeypatch):
    previous = store.load()
    image = store.project_dir / "artifacts/render/before_p001.png"

    def locked(*args, **kwargs):
        raise PermissionError(32, "sharing violation")

    with monkeypatch.context() as patch:
        patch.setattr(_publication.shutil, "rmtree", locked)
        for version in (0, 1):
            with snapshot.layout_transition(store, previous, previous) as protect, store.atomic():
                protect()
                image.write_bytes(str(version).encode())
                previous = store.save(previous, action="attach_pdf", expected_version=version)
        assert len(_publication.pending(store.project_dir)) == 2
    assert ProjectStore(store.project_dir).load() == previous
    assert image.read_bytes() == b"1"
    assert not _publication.pending(store.project_dir)


def test_unique_case_variant_is_opaque_and_keeps_bytes_without_neighbor_drafts(tmp_path):
    source = tmp_path / "main.tex"
    raw = rb"See \input{Book/Section}."
    _write(source, raw)
    _write(tmp_path / "book/SECTION.TEX", b"\xff\x00\r\n")
    _write(tmp_path / "book/notes.tex", b"other project")
    main = _source("main.tex", raw)
    issue = {"status": "HOLD", "reason": "CASE_MISMATCH", "at": "Book/Section",
             "facts": {"unique_candidate": "book/SECTION.TEX"}}
    bundle = IngestResult(entrypoint=main.path, format="latex", files=[main], nodes=[],
                          objects={main.id: raw}, metadata={"tex_path_issues": [issue]})
    assert snapshot.complete_bundle(bundle, source, tmp_path / "project") == ["book"]
    assert [f.path for f in bundle.files] == ["main.tex", "book/SECTION.TEX"]
    assert bundle.files[1].read_only and bundle.objects[bundle.files[1].id] == b"\xff\x00\r\n"
    assert any("HOLD / CASE_MISMATCH" in w for w in bundle.warnings)


def test_ambiguous_parents_rejected_even_when_leaf_names_differ(store):
    state = store.load()
    state.files.extend([_source("Assets/one.bin", b"a"), _source("assets/two.bin", b"b")])
    with pytest.raises(ValueError, match="AMBIGUOUS_PATH"):
        snapshot.revised_snapshot(state, {f.id: b"" for f in state.files})


def test_changed_nonempty_legacy_cache_requires_verified_render(store, monkeypatch):
    state = store.load()
    digest = sha256(b"pdf").hexdigest()
    store._put_object(digest, b"pdf")
    state.companion_pdf_sha256 = digest
    image = store.project_dir / "artifacts/by-sha256" / digest / "before_p001.png"
    _write(image, b"corrupted")
    assert not snapshot.layout_page_valid(store, state, image, "before")

    def render(data, path, *, side):
        assert data == b"pdf" and side == "before"
        _write(path / image.name, b"verified")
        return state.pdf_pages

    monkeypatch.setattr(snapshot, "render_pdf_pages", render)
    snapshot.prewarm_layout(store, state)
    assert image.read_bytes() == b"verified"
    assert snapshot.layout_page_valid(store, state, image, "before")
    image.write_bytes(b"tampered")
    assert not snapshot.layout_page_valid(store, state, image, "before")
    snapshot.prewarm_layout(store, state)
    assert image.read_bytes() == b"verified"
