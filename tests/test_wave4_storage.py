"""A racing Windows mkdir can leave a transient extended path in Path.resolve."""

import os
from pathlib import Path

import pytest

from paperstudio.storage import ProjectStore
from tests.test_wave3_storage import _create


@pytest.mark.skipif(os.name != "nt", reason="Windows extended drive path behavior")
def test_concurrent_parent_creation_does_not_leave_a_device_uri(tmp_path, monkeypatch):
    root = tmp_path / "missing" / "project"
    resolve = Path.resolve
    raced = False

    def resolve_during_mkdir(path, *args, **kwargs):
        nonlocal raced
        resolved = resolve(path, *args, **kwargs)
        if path == root and not raced:
            raced = True
            root.parent.mkdir()
            return Path("\\\\?\\" + str(resolved))
        return resolved

    monkeypatch.setattr(Path, "resolve", resolve_during_mkdir)
    store = ProjectStore(root)
    saved = _create(store)
    assert raced
    assert store.project_dir == root.resolve()
    assert ProjectStore(root).load() == saved
    assert store.read_object(saved.files[0].sha256) == b"draft"
