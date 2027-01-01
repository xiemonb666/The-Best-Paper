"""Tests for Paper Studio v10.0 Server Trust Endpoints, Multi-File /v9-audit, No Fake Badges & SKILL Parity."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from paperstudio.editorial.rationale_ledger import (
    EditorialTransactionRecord,
    RationaleLedger,
    StructuredEditorialRationale,
    build_atomic_record,
)
from paperstudio.server.app import create_app
from paperstudio.service import PaperStudioService


def test_server_never_fabricates_verified_release_certificate_when_missing(tmp_path: Path):
    """P0.1/P0.7: Server MUST return v8_release_certificate=None without persisted certificate, NEVER fake green!"""
    tex = tmp_path / "main.tex"
    tex.write_text(
        "\\documentclass{article}\n\\begin{document}\n\\section{Intro}\nA clean baseline sentence.\n\\end{document}\n",
        encoding="utf-8",
    )
    pdir = tmp_path / "proj.paperproject"
    svc = PaperStudioService()
    proj = svc.open_project(tex, project_dir=pdir)
    # Write a failing per_edit_scores.json using real 'edits' key (v9 fake-green bug read missing 'items'!)
    art = pdir / "artifacts" / "analysis"
    art.mkdir(parents=True, exist_ok=True)
    (art / "per_edit_scores.json").write_text(
        json.dumps({"edits": [{"proposal_id": "P1", "scientific_fidelity_pass_all": False}]}),
        encoding="utf-8",
    )
    client = TestClient(create_app(service=svc, initial_project_dirs=[pdir]))
    resp = client.get(f"/api/projects/{proj.id}/state")
    assert resp.status_code == 200
    body = resp.json()
    assert body["v8_release_certificate"] is None
    assert body["v10_assessment"] is not None
    assert body["v10_assessment"]["mode"] == "accepted"

    # Now certify via /v10/certify -> real certificate persisted & returned on next /state call!
    cert_resp = client.post(f"/api/projects/{proj.id}/v10/certify", json={})
    assert cert_resp.status_code == 200
    cert_data = cert_resp.json()
    assert cert_data["export_kind"] == "verified"
    assert len(cert_data["candidate_hash"]) == 64

    resp2 = client.get(f"/api/projects/{proj.id}/state")
    assert resp2.json()["v8_release_certificate"]["candidate_hash"] == cert_data["candidate_hash"]


def test_server_multifile_v9_audit_catches_included_defects_and_rejects_materialization_failure(tmp_path: Path):
    """P0.3: /v9-audit MUST inspect \\input{body} files and MUST NOT swallow materialization exceptions."""
    (tmp_path / "body.tex").write_text(
        "\\section{Introduction}\nSee Figure 19. TODO finish \\ref{missing_lbl}.\n",
        encoding="utf-8",
    )
    main = tmp_path / "main.tex"
    main.write_text(
        "\\documentclass{article}\n\\begin{document}\n\\input{body}\n\\end{document}\n",
        encoding="utf-8",
    )
    pdir = tmp_path / "multi.paperproject"
    svc = PaperStudioService()
    proj = svc.open_project(main, project_dir=pdir)
    client = TestClient(create_app(service=svc, initial_project_dirs=[pdir]))

    res = client.get(f"/api/projects/{proj.id}/v9-audit?track=theory&mode=preview")
    assert res.status_code == 200
    payload = res.json()
    assert payload["baseline_before"]["deliverable_clean"] is False
    assert payload["baseline_after"]["deliverable_clean"] is False
    assert "body.tex" in payload["baseline_after"]["included_files"]
    codes = {d["code"] for d in payload["baseline_after"]["defects"]}
    assert {"dangling_latex_ref", "hardcoded_missing_figure_ref", "unresolved_placeholder_marker"} <= codes

    # Materialization failure MUST return 422 instead of silently returning orig_tex!
    with patch.object(svc, "materialize_and_reingest", side_effect=RuntimeError("boom_mat")):
        fail_res = client.get(f"/api/projects/{proj.id}/v9-audit?track=theory&mode=preview")
    assert fail_res.status_code == 422
    assert "boom_mat" in fail_res.text


def test_server_v10_ledger_standard_and_tournament_admissible_routes(tmp_path: Path):
    """P1: /v10/ledger, /v10/standard, and /v8/tournament/select with admissible_routes schema."""
    tex = tmp_path / "main.tex"
    tex.write_text("\\documentclass{article}\n\\begin{document}\n\\section{Intro}\nHello.\n\\end{document}\n", encoding="utf-8")
    pdir = tmp_path / "v10api.paperproject"
    svc = PaperStudioService()
    proj = svc.open_project(tex, project_dir=pdir)

    # Tournament file using admissible_routes / eliminated_routes schema (not just flat 'routes')
    v8_dir = pdir / "artifacts" / "v8"
    v8_dir.mkdir(parents=True, exist_ok=True)
    (v8_dir / "tournament.json").write_text(
        json.dumps({
            "recommended_route_id": "R0_original",
            "admissible_routes": [{"route_id": "R0_original", "label": "Original", "feasible": True}],
            "eliminated_routes": [{"route_id": "R_bad", "label": "Bad", "feasible": "false"}],
        }),
        encoding="utf-8",
    )

    client = TestClient(create_app(service=svc, initial_project_dirs=[pdir]))

    # Select route from admissible_routes succeeds; string "false" feasible fails with 400!
    assert client.post(f"/api/projects/{proj.id}/v8/tournament/select", json={"route_id": "R0_original"}).status_code == 200
    assert client.post(f"/api/projects/{proj.id}/v8/tournament/select", json={"route_id": "R_bad"}).status_code == 400

    # /api/v10/standard returns 12 eligible routes + v10 constitution
    std_res = client.get("/api/v10/standard?track=theory")
    assert std_res.status_code == 200
    std_json = std_res.json()
    assert std_json["schema_version"] == "10.0"
    assert len(std_json["twelve_eligible_routes"]) == 12
    assert "EXECUTABLE MENTAL MODEL" in std_json["prompt_constitution_en"]

    # Round-trip a genuine edited candidate. Fabricated hashes are rejected.
    from paperstudio.models import PatchOp, Proposal

    node = next(n for n in svc.get_state(proj.id).nodes if n.text == "Hello.")
    replacement = "The next equation counts the occupied slots."
    current = svc.add_proposals(proj.id, [Proposal(
        id="motivation", status="accept",
        suggested_ops=[PatchOp(op="replace", anchor=node.anchor, new_text=replacement)],
    )])
    chash = svc.assess_candidate(proj.id).candidate_hash
    ed = build_atomic_record(
        edit_id="ED-1",
        transaction_id="TX-1",
        candidate_hash=chash,
        category="formula_motivation",
        source_node_ids=[node.id],
        original_excerpt=node.text,
        revised_excerpt=replacement,
        rationale=StructuredEditorialRationale(
            source_evidence=[{"ref_kind": "source_node", "ref_id": node.id, "quote": node.text}],
            likely_misinterpretation="Readers may confuse the number of slots with the number of observations.",
            observed_problem="Formula appeared without prior mathematical motivation.",
            intervention="State the charging requirement before the equation.",
            mechanism_of_improvement="Lets readers derive the exponent before formal statement.",
            scientific_invariants=["Preserve exact domain bounds."],
            falsifiable_reader_prediction="Cold readers predict D >= J at d=0.",
        ),
    )
    ledger = RationaleLedger(
        project_id=proj.id,
        revision_id=current.project_revision_id,
        candidate_hash=chash,
        transactions=[
            EditorialTransactionRecord(
                transaction_id="TX-1",
                title="Motivate formula",
                candidate_hash=chash,
                global_intent="Connect puzzle to exponent.",
                atomic_edits=[ed],
            )
        ],
    )
    put_res = client.put(f"/api/projects/{proj.id}/v10/ledger", json=ledger.model_dump(mode="json"))
    assert put_res.status_code == 200
    assert put_res.json()["verification"]["passed"] is True
    get_res = client.get(f"/api/projects/{proj.id}/v10/ledger")
    assert get_res.status_code == 200 and get_res.json()["exists"] is True


def test_root_and_packaged_wheel_skill_md_are_identical_v10():
    """Close wheel-packaging drift: root skill/ and paperstudio/resources/skill/ MUST be byte-identical!"""
    repo = Path(__file__).resolve().parents[1]
    root_skill = (repo / "skill" / "paper-studio" / "SKILL.md").read_text(encoding="utf-8")
    pkg_skill = (repo / "paperstudio" / "resources" / "skill" / "paper-studio" / "SKILL.md").read_text(encoding="utf-8")
    assert root_skill == pkg_skill
    assert any(v in root_skill for v in ("Paper Studio v15.0", "Paper Studio v14.0", "Paper Studio v11.0"))
    assert "paperstudio assess" in root_skill
    assert "paperstudio certify" in root_skill
    assert "paperstudio v11-audit" in root_skill
