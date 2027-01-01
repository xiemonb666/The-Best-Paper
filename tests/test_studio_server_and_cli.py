"""End-to-end API, CLI, persistence, and offline SPA tests for Paper Studio."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from paperstudio.cli import app as cli_app
from paperstudio.server.app import create_app


SAMPLE_TEX = r"""\documentclass{article}
\begin{document}
\section{Introduction}
We present a novel comprehensive framework for gradient analysis. We do not claim universal convergence.

\begin{equation}
\label{eq:var}
\mathrm{Var}(\bar{G}) = \frac{\sigma^2}{2m}\left(1 + \frac{k}{m}\right).
\end{equation}

See Equation~\eqref{eq:var} for the exact variance under $k$ shared indices.
\end{document}
"""


def test_studio_fastapi_full_lifecycle_and_reload(tmp_path: Path):
    tex_file = tmp_path / "main.tex"
    tex_file.write_text(SAMPLE_TEX, encoding="utf-8")
    ws_root = tmp_path / "workspaces"

    app = create_app(workspace_root=ws_root)
    client = TestClient(app)

    # 1. Health & offline bundled SPA index.html
    h = client.get("/api/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"
    spa = client.get("/")
    assert spa.status_code == 200

    # 2. Upload .tex directly via browser multipart endpoint
    with tex_file.open("rb") as f:
        up = client.post("/api/projects/upload", files={"file": ("main.tex", f, "text/plain")})
    assert up.status_code == 200, up.text
    pid = up.json()["project"]["id"]
    project_dir = up.json()["project"]["project_dir"]

    # 3. Run offline deterministic analysis
    an = client.post(f"/api/projects/{pid}/analyze", json={"provider": "offline", "model": "offline"})
    assert an.status_code == 200, an.text
    assert an.json()["proposals_count"] >= 2

    # 4. Fetch state + merged sweep-line segments
    st = client.get(f"/api/projects/{pid}/state").json()
    proposals = st["state"]["proposals"]
    assert len(proposals) >= 2
    p0 = proposals[0]
    p1 = proposals[1]

    mv = client.get(f"/api/projects/{pid}/merged?mode=preview").json()
    assert len(mv["blocks"]) >= 3

    # 5. Verify Scientific Guard catches negation polarity flip on p0 ("We do not claim"),
    #    test explicit Author Scientific Sign-Off (/acknowledge) + automatic invalidation on re-edit,
    #    then reject p0, custom-edit p1 ("novel"), undo, and redo!
    assert client.post(f"/api/projects/{pid}/proposals/{p0['id']}/edit", json={"new_text": "We analyze gradient variance explicitly."}).status_code == 200
    blocked_exp = client.post(f"/api/projects/{pid}/export", json={"output_dir": str(tmp_path / "blocked_exp"), "compile_tex": False}).json()
    assert blocked_exp["success"] is False
    assert any(c["code"] == "negation_drift" for c in blocked_exp["validation"]["checks"])

    # Explicit author sign-off downgrades heuristic scientific block to WARN with audit trail
    ack = client.post(
        f"/api/projects/{pid}/proposals/{p0['id']}/acknowledge",
        json={"reason": "作者已核实该处仅删除姿态性免责语，核心假设已在定理中保留"},
    )
    assert ack.status_code == 200, ack.text
    p0_acked = next(p for p in ack.json()["state"]["proposals"] if p["id"] == p0["id"])
    assert p0_acked["guard_status"] == "WARN"
    assert p0_acked["author_signoff"] is not None

    # Re-editing p0 MUST immediately invalidate the prior sign-off (zero stale trust!)
    assert client.post(f"/api/projects/{pid}/proposals/{p0['id']}/edit", json={"new_text": "We establish universal convergence."}).status_code == 200
    st_after_reedit = client.get(f"/api/projects/{pid}/state").json()
    p0_re = next(p for p in st_after_reedit["state"]["proposals"] if p["id"] == p0["id"])
    assert p0_re["guard_status"] == "BLOCK"
    assert p0_re["author_signoff"] is None

    # Reject polarity-breaking p0 and apply a clean, faithful custom edit on p1 ("novel")
    assert client.post(f"/api/projects/{pid}/proposals/{p0['id']}/decide", json={"decision": "reject"}).status_code == 200
    ed = client.post(f"/api/projects/{pid}/proposals/{p1['id']}/edit", json={"new_text": "structured"})
    assert ed.status_code == 200, ed.text

    u = client.post(f"/api/projects/{pid}/undo")
    assert u.status_code == 200
    r = client.post(f"/api/projects/{pid}/redo")
    assert r.status_code == 200

    # 6. Simulate closing server & reopening fresh app from persisted SQLite!
    app2 = create_app(workspace_root=ws_root)
    client2 = TestClient(app2)
    st2 = client2.get(f"/api/projects/{pid}/state").json()
    p0_reloaded = next(p for p in st2["state"]["proposals"] if p["id"] == p0["id"])
    p1_reloaded = next(p for p in st2["state"]["proposals"] if p["id"] == p1["id"])
    assert p0_reloaded["status"] == "reject"
    assert p1_reloaded["status"] == "custom"

    # 7. Export lossless project + standalone HTML report
    exp_dir = tmp_path / "exported_paper"
    exp = client2.post(f"/api/projects/{pid}/export", json={"output_dir": str(exp_dir), "compile_tex": False, "export_mode": "private_audit"})
    assert exp.status_code == 200, exp.text
    exp_data = exp.json()
    assert exp_data["success"] is True
    assert (exp_dir / "main.tex").is_file()
    assert (exp_dir / "paperstudio_report.html").is_file()
    assert "\\eqref{eq:var}" in (exp_dir / "main.tex").read_text(encoding="utf-8")

    # 8. Corpus search, synthesis, citations, ChatGPT review brief/ZIP bundle & blind probe via API
    assert isinstance(st2.get("latex_macros"), dict)
    cs = client2.get("/api/corpus/search?tag=proxy_vs_real_metric").json()
    assert len(cs["hits"]) >= 1
    syn = client2.get("/api/corpus/synthesis")
    assert syn.status_code == 200
    assert "dimensions" in syn.json() or len(syn.json()) > 0
    cit_res = client2.get(f"/api/projects/{pid}/citations")
    assert cit_res.status_code == 200
    assert "entries" in cit_res.json()
    md_res = client2.get(f"/api/projects/{pid}/review-brief.md")
    assert md_res.status_code == 200
    assert "Paper Studio" in md_res.text and "ChatGPT" in md_res.text
    zip_res = client2.get(f"/api/projects/{pid}/review-bundle.zip?export_mode=private_audit")
    assert zip_res.status_code == 200
    import io
    import zipfile as _zf
    with _zf.ZipFile(io.BytesIO(zip_res.content)) as zf:
        names = set(zf.namelist())
        assert "REVIEW_FOR_CHATGPT_AND_PEERS.md" in names
        assert "review_report.html" in names
        assert "changes.diff" in names
        assert "review_data.json" in names
    pr = client2.post(f"/api/projects/{pid}/probe", json={}).json()
    assert "P04_formula_mask.txt" in pr["probes"]
    assert Path(project_dir).is_dir()


def test_cli_doctor_open_analyze_export(tmp_path: Path):
    runner = CliRunner()
    md = tmp_path / "paper.md"
    md.write_text("# Test Paper\n\nWe present a novel framework. We do not claim optimality.\n", encoding="utf-8")
    pdir = tmp_path / "paper.paperproject"
    out_dir = tmp_path / "out_export"

    r_doc = runner.invoke(cli_app, ["doctor", "--json"])
    assert r_doc.exit_code == 0, r_doc.output
    assert "corpus" in r_doc.output

    r_open = runner.invoke(cli_app, ["open", str(md), "--project", str(pdir), "--json"])
    assert r_open.exit_code == 0, r_open.output

    r_an = runner.invoke(cli_app, ["analyze", str(pdir), "--provider", "offline", "--json"])
    assert r_an.exit_code == 0, r_an.output

    r_val = runner.invoke(cli_app, ["validate", str(pdir), "--json"])
    assert r_val.exit_code == 0, r_val.output

    r_exp = runner.invoke(cli_app, ["export", str(pdir), str(out_dir), "--export-mode", "private_audit", "--json"])
    assert r_exp.exit_code == 0, r_exp.output
    assert (out_dir / "paper.md").is_file()
    assert (out_dir / "paperstudio_report.html").is_file()

    # Verify --query option works on corpus search (clean-room audit catch)
    r_q = runner.invoke(cli_app, ["corpus", "search", "--query", "Succinct", "--json"])
    assert r_q.exit_code == 0, r_q.output
    assert "L01" in r_q.output

    # Verify blocked export exits non-zero (clean-room audit catch)
    from paperstudio.service import PaperStudioService

    svc = PaperStudioService()
    proj = svc.load_project(pdir)
    st = svc.get_state(proj.id)
    neg_prop = next(p for p in st.proposals if p.suggested_ops and "do not claim" in p.suggested_ops[0].new_text.lower())
    r_ed = runner.invoke(cli_app, ["edit", str(pdir), neg_prop.id, "--text", "We prove universal optimality."])
    assert r_ed.exit_code == 0, r_ed.output
    assert "整稿守卫: BLOCK" in r_ed.output
    r_blk = runner.invoke(cli_app, ["export", str(pdir), str(tmp_path / "blocked_out"), "--json"])
    assert r_blk.exit_code != 0
