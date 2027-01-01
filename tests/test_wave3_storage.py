"""Creation must stabilize missing parents without following redirected ones."""

import os
from hashlib import sha256
from pathlib import Path

import pytest

from paperstudio.models import Project, ProjectState, SourceFile
from paperstudio.storage import ProjectStore


def _create(store):
    data = b"draft"
    source = SourceFile(path="main.md", sha256=sha256(data).hexdigest(), size_bytes=len(data))
    project = Project(name="Draft", project_dir=str(store.project_dir), entrypoint=source.path, format="markdown")
    return store.create(ProjectState(project=project, files=[source]), {source.id: data})


def test_creation_resolves_object_only_after_parent_exists(tmp_path, monkeypatch):
    store = ProjectStore(tmp_path / "fresh" / "paper")
    resolve = Path.resolve

    def resolve_during_creation(path, *args, **kwargs):
        # Simulate the noncanonical result Windows can return while another
        # creator is building the missing parent chain.
        if path.parent == store.objects and not path.parent.is_dir():
            return tmp_path / "transient" / path.name
        return resolve(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", resolve_during_creation)
    state = _create(store)
    assert store.read_object(state.files[0].sha256) == b"draft"


@pytest.mark.parametrize("existing_child", [False, True])
def test_creation_rejects_redirected_object_directory(tmp_path, existing_child):
    store = ProjectStore(tmp_path / "paper")
    store.project_dir.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    if existing_child:
        (outside / "sha256").mkdir()
    link = store.objects.parent
    if os.name == "nt":
        # A real junction needs no Windows symlink privilege.
        import _winapi

        _winapi.CreateJunction(str(outside), str(link))
    else:
        link.symlink_to(outside, target_is_directory=True)

    with pytest.raises(ValueError, match="linked path|Object path"):
        _create(store)
    assert not store.db_path.exists()
    assert list(outside.rglob("*")) == ([outside / "sha256"] if existing_child else [])
