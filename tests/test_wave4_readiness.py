"""Offline readiness reflects the routes and files available to each running app."""

import pytest
from fastapi.testclient import TestClient

from paperstudio.server import app as server


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    static = tmp_path / "static"
    entry = static / "assets" / "entry.js"
    entry.parent.mkdir(parents=True)
    index = static / "index.html"
    index.write_bytes(b'<script type="module" src="/assets/entry.js?v=1"></script>')
    monkeypatch.setattr(server, "STATIC_DIR", static)
    return index, entry


def _ready(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    return health.json()["environment"]["offline_frontend_ready"]


def test_late_build_does_not_make_a_fallback_only_app_ready(tmp_path, bundle):
    index, entry = bundle
    with TestClient(server.create_app(workspace_root=tmp_path / "work")) as client:
        assert _ready(client) is False
        assert "Frontend bundle" in client.get("/").json()["note"]
        entry.write_bytes(b"export default 1")
        assert server._detect_environment()["offline_frontend_ready"] is True  # CLI sees the build.
        assert _ready(client) is False
        assert "Frontend bundle" in client.get("/").json()["note"]
        assert client.get("/assets/entry.js?v=1").status_code == 404

    with TestClient(server.create_app(workspace_root=tmp_path / "work")) as restarted:
        assert _ready(restarted) is True
        assert restarted.get("/").content == index.read_bytes()
        assert restarted.get("/assets/entry.js?v=1").content == entry.read_bytes()


@pytest.mark.parametrize("missing", ["index", "entry"])
def test_mounted_app_tracks_bundle_loss_and_recovery(tmp_path, bundle, missing):
    index, entry = bundle
    entry.write_bytes(b"export default 1")
    with TestClient(server.create_app(workspace_root=tmp_path / "work")) as client:
        assert _ready(client) is True
        assert client.get("/").content == index.read_bytes()
        assert client.get("/assets/entry.js").content == entry.read_bytes()

        lost = index if missing == "index" else entry
        original = lost.read_bytes()
        lost.unlink()
        assert _ready(client) is False
        for path in ("/", "/index.html", "/projects/recent"):
            assert "Frontend bundle" in client.get(path).json()["note"]
        assert client.get("/api/unknown").status_code == 404
        if missing == "entry":
            assert client.get("/assets/entry.js").status_code == 404

        lost.write_bytes(original)
        assert _ready(client) is True
        assert client.get("/").content == index.read_bytes()
        assert client.get("/assets/entry.js").content == entry.read_bytes()


def test_health_and_navigation_use_the_same_static_root_as_the_mount(tmp_path, bundle, monkeypatch):
    index, entry = bundle
    entry.write_bytes(b"export default 1")
    app = server.create_app(workspace_root=tmp_path / "work")
    monkeypatch.setattr(server, "STATIC_DIR", tmp_path / "different-build")
    with TestClient(app) as client:
        assert _ready(client) is True
        assert client.get("/").content == index.read_bytes()
        assert client.get("/projects/recent").content == index.read_bytes()
        assert client.get("/assets/entry.js").content == entry.read_bytes()
