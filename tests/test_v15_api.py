"""Exercise v15 routes against disposable manuscripts and the real local service."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from paperstudio.manuscript.binding import bind_tree
from paperstudio.models import Proposal
from paperstudio.server.app import create_app, render_review_markdown
from paperstudio.service import PaperStudioService


@pytest.fixture
def project(tmp_path):
    src = tmp_path / "study.md"
    src.write_bytes(b"The first observation is clear.\n\nThe second observation is stable.\n")
    svc = PaperStudioService()
    pid = svc.open_project(src, project_dir=tmp_path / "draft.paperproject", name="SyntheticLocalLabel").id
    with TestClient(create_app(svc, workspace_root=tmp_path / "work")) as client:
        yield client, svc, pid, f"/api/projects/{pid}"


def _add_pair(svc, pid, *, blocked=False):
    left, right = svc.get_state(pid).nodes
    return svc.add_proposals(pid, [
        Proposal(id="first", source_anchors=[left.anchor], actual_replacement_text="The first finding is clear."),
        Proposal(id="second", source_anchors=[right.anchor],
                 actual_replacement_text="The second observation is not stable." if blocked
                 else "The second finding is stable."),
    ])


def test_accept_group_and_rollback_are_versioned(project):
    client, svc, pid, base = project
    before = _add_pair(svc, pid)
    version = before.project.version
    ids = ["first", "second"]
    for route in ("/accept-group", "/rollback"):
        payload = {"expected_version": version + 1}
        if route == "/accept-group":
            payload["proposal_ids"] = ids
        result = client.post(base + route, json=payload)
        assert result.status_code == 409, result.text
        assert svc.get_state(pid).project_revision_id == before.project_revision_id
    accepted = client.post(base + "/accept-group", json={"proposal_ids": ids, "expected_version": version})
    assert accepted.status_code == 200, accepted.text
    saved = accepted.json()
    assert saved["project"]["version"] == version + 1
    assert [p["status"] for p in saved["proposals"]] == ["accept", "accept"]
    assert saved["signoffs_top"] == 0
    rolled = client.post(base + "/rollback", json={"expected_version": version + 1})
    assert rolled.status_code == 200, rolled.text
    restored = rolled.json()
    assert restored["project"]["version"] == version + 2
    assert restored["analysis_binding"] == before.analysis_binding
    assert restored["files"] == before.model_dump(mode="json")["files"]
    assert not any(p["status"] == "accept" for p in restored["proposals"])


def test_blocked_member_does_not_accept_its_sibling(project):
    client, svc, pid, base = project
    before = _add_pair(svc, pid, blocked=True)
    assert before.proposals[1].guard_status == "BLOCK"
    for ids in (["first", "second"], ["first", "missing"], ["first", "first"], [" "], []):
        result = client.post(base + "/accept-group", json={"proposal_ids": ids})
        assert result.status_code in {400, 404, 422}, result.text
        assert svc.get_state(pid) == before


def test_metrics_follow_selected_tree_and_state_rejects_unbound_audits(project):
    client, svc, pid, base = project
    st = _add_pair(svc, pid)
    assert client.get(base + "/metrics?mode=typo").status_code == 422
    identities = {}
    for mode in ("accepted", "preview"):
        response = client.get(base + "/metrics", params={"mode": mode})
        assert response.status_code == 200, response.text
        _, _, revision = svc.review_snapshot(pid, mode)
        expected = bind_tree({f.path: revision.merged[f.id] for f in st.files})
        assert response.json()["mode"] == mode
        assert response.json()["original"]["analysis_binding"] == st.analysis_binding
        identities[mode] = response.json()["revised"]["analysis_binding"]
        assert identities[mode] == expected
    assert identities["preview"] != identities["accepted"]
    latest = Path(st.project.project_dir) / "artifacts/analysis/latest.json"
    latest.parent.mkdir(parents=True, exist_ok=True)
    latest.write_text(json.dumps({"analysis_binding": identities["preview"], "narrative": {"secret": "obsolete"}}))
    result = client.get(base + "/state").json()
    assert result["analysis"] is None
    assert result["state"]["analysis_binding"] == identities["accepted"]
    assert {"analysis_binding", "ingest_metadata", "invalidation", "signoffs_top"} <= result["state"].keys()


@pytest.mark.parametrize("report", ["report.html", "review-brief.md"])
def test_download_only_marks_effective_changes_in_the_requested_selection(project, report):
    client, svc, pid, base = project
    _add_pair(svc, pid)
    selected = "The first finding is clear."
    url = f"{base}/{report}"
    for mode in ("preview", "accepted"):
        result = client.get(url, params={"mode": mode})
        assert result.status_code == 200, result.text[:120]
        assert (selected in result.text) == (mode == "preview")


def test_review_table_reports_current_values_and_explicitly_missing_measurements(project):
    _, svc, pid, _ = project
    st = svc.get_state(pid)
    revised = {
        "diagnosis_version": "revised", "user_value": 999, "revised_value": 6,
        "target_n": 7, "target_median": 10, "target_q25": 8, "target_q75": 12,
        "status": "above_band", "revised_status": "below_band",
    }
    audit = {
        "layout_version": "revised",
        "metric_comparisons": [
            dict(revised, label_zh="Count"),
            dict(revised, label_zh="Timing", revised_value=None, revised_status="missing"),
            dict(revised, label_zh="Scope", comparison_status="NONCOMPARABLE", action_zh="invalid advice"),
        ],
        "intro_slot_comparison": [
            {"label_zh": "Slot", "user_pct": 999, "user_words": 999,
             "revised_pct": 25, "revised_words": 90, "target_pct": 23},
        ],
    }
    text = render_review_markdown(st.model_dump(mode="json"), {}, {"best_paper_audit": audit}, {})
    assert "| Count | 6 | [8, 12] | 10 | 7 | 低于参照区间 |" in text
    assert "| Timing | — |" in text
    assert "Slot 本稿 25% (90词)" in text
    assert "口径不同" in text and "invalid advice" not in text and "999" not in text


def test_state_never_uses_a_flat_pdf_or_a_cached_audit_as_evidence(project, tmp_path, monkeypatch):
    client, svc, pid, base = project
    pdf = tmp_path / "companion.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=180)
    writer.write(pdf)
    st = svc.attach_pdf(pid, pdf)
    assets = Path(st.project.project_dir) / "artifacts"
    latest = assets / "analysis/latest.json"
    latest.parent.mkdir(parents=True, exist_ok=True)
    latest.write_text(json.dumps({"analysis_binding": st.analysis_binding,
                                  "project_id": pid, "project_revision_id": st.project_revision_id,
                                  "best_paper_audit": {"profile": {"pdf_sha256": "stale"}}}))
    # The disk alias is mutable. It must not change the evidence in the audit.
    (assets / "pdf/original.pdf").write_bytes(b"unrelated")
    result = client.get(base + "/state")
    assert result.status_code == 200, result.text
    body = result.json()
    audit = body["best_paper_audit"]
    assert body["pdf_digests"]["before"] == sha256(pdf.read_bytes()).hexdigest()
    assert audit["companion_pdf_alignment"]["causal_attribution"] is False
    assert audit["profile"]["pdf_sha256"] is None
    assert body["analysis"]["best_paper_audit"] == audit
    store = svc._store(pid)
    read_object = store.read_object

    def reject_pdf(digest):
        if digest == st.companion_pdf_sha256:
            raise ValueError("Invalid PDF digest")
        return read_object(digest)

    monkeypatch.setattr(store, "read_object", reject_pdf)
    assert client.get(base + "/state").status_code == 400
    assert client.get(base + "/review-bundle.zip").status_code == 400


def test_directory_open_uses_entrypoint_and_can_resume_from_the_project_directory(project, tmp_path):
    client, svc, *_ = project
    source = tmp_path / "bundle"
    source.mkdir()
    (source / "main.tex").write_bytes(b"\\documentclass{article}\n\\begin{document}A claim.\\end{document}")
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=180)
    writer.write(source / "main.pdf")
    opened = client.post("/api/projects/open", json={"path": str(source)})
    assert opened.status_code == 200, opened.text
    info = opened.json()["project"]
    digest = sha256((source / "main.pdf").read_bytes()).hexdigest()
    assert svc.get_state(info["id"]).companion_pdf_sha256 == digest
    resumed = client.post("/api/projects/open", json={"path": info["project_dir"]})
    assert resumed.status_code == 200 and resumed.json()["project"]["id"] == info["id"]


@pytest.mark.parametrize("route", ["report.html", "review-brief.md", "review-bundle.zip", "diagnosis-bundle.zip"])
def test_reports_default_to_anonymous_and_private_output_is_opt_in(project, route):
    client, svc, pid, base = project
    st = svc.get_state(pid)
    url = f"{base}/{route}"
    assert client.get(url + "?export_mode=public").status_code == 422
    for private in (False, True):
        params = {"export_mode": "private_audit"} if private else {}
        response = client.get(url, params=params)
        assert response.status_code == 200, response.text[:120]
        if route.endswith(".zip"):
            with ZipFile(BytesIO(response.content)) as archive:
                body = b"\n".join(archive.read(name) for name in archive.namelist())
                data = json.loads(archive.read("review_data.json" if route == "review-bundle.zip"
                                               else "01_APPROVAL_PLAN.json"))
                assert data["export_mode"] == ("private_audit" if private else "anonymous")
                assert data["signoffs_top"] == 0
        else:
            body = response.content
        body += response.headers.get("Content-Disposition", "").encode()
        assert (st.project.name.encode() in body) is private
        if not private:
            assert b"project_dir" not in body and b".paperproject" not in body


def test_export_does_not_replace_staged_html_with_a_private_report(project, tmp_path):
    client, svc, pid, base = project
    assert client.post(base + "/export", json={"export_mode": "typo"}).status_code == 422
    folder = tmp_path / "release"
    result = client.post(base + "/export", json={"output_dir": str(folder), "export_kind": "draft"})
    assert result.status_code == 200 and result.json()["success"], result.text
    report = folder / "paperstudio_report.html"
    assert not result.json().get("report_html_path")
    assert not report.exists()
    assert not (folder / "reverse.json").exists()
    assert not (folder / "changes.diff").exists()
    private = client.post(base + "/export", json={
        "output_dir": str(tmp_path / "audit"), "export_kind": "draft", "export_mode": "private_audit",
    })
    assert private.status_code == 200 and private.json()["success"], private.text
    assert Path(private.json()["report_html_path"]).is_file()


def test_binary_sync_uses_exact_upload_bytes_and_invalidates_old_binding(project, tmp_path):
    client, svc, *_ = project
    (tmp_path / "figure.png").write_bytes(b"\x89PNG\r\n\x1a\n\x80\x10")
    entry = tmp_path / "main.tex"
    entry.write_bytes(b"\\documentclass{article}\n\\begin{document}\n"
                      b"Measured stability.\\includegraphics{figure}\n\\end{document}")
    pid = svc.open_project(entry, project_dir=tmp_path / "binary.paperproject").id
    base = f"/api/projects/{pid}"
    st = svc.get_state(pid)
    raw = b"\x89PNG\r\n\x1a\n\xff\x00\x81"
    files = {"file": ("figure.png", raw, "image/png")}
    result = client.post(base + "/sync-source", files=files, data={"expected_version": st.project.version})
    assert result.status_code == 200, result.text
    synced = result.json()["state"]
    assert next(f["sha256"] for f in synced["files"] if f["path"] == "figure.png") == sha256(raw).hexdigest()
    assert synced["analysis_binding"] != st.analysis_binding
    assert client.post(base + "/sync-source", files=files, data={"expected_version": st.project.version}).status_code == 409
