"""v8.0 unit & integration tests for editorial uncapping, composable operators,
work/edition provenance, anonymized operator retrieval, and LLM-led v8_engine."""

from __future__ import annotations

import json
from pathlib import Path

from paperstudio.corpus.benchmarks import (
    COMPOSABLE_REASONING_OPERATORS,
    SCIENTIFIC_CRAFT_CODEX,
    format_composable_operators_prompt,
)
from paperstudio.corpus.dossiers import (
    load_work_editions,
    verify_edition_binding,
)
from paperstudio.editorial.pipeline import _resolve_elevation_intensity
from paperstudio.editorial.v8_engine import (
    build_coverage_manifest,
    build_discovery_workbench_artifact,
    build_v8_archaeology_packet,
    build_v8_tournament_packet,
    rank_tournament_routes_constrained,
)
from paperstudio.models import Anchor, Project, ProjectState, SourceFile, StructuralNode


def _mk_state(tmp_path: Path) -> ProjectState:
    proj = Project(
        id="p-v8",
        name="V8 Test Study",
        entrypoint="main.tex",
        project_dir=str(tmp_path),
        format="latex",
    )
    f = SourceFile(id="f1", path="main.tex", sha256="a" * 64, size_bytes=256)
    nodes = []
    for idx, (nt, txt, lbl) in enumerate([
        ("abstract", "We show that residual depth improves optimization.", ""),
        ("section", r"\section{Introduction}", "sec:intro"),
        ("paragraph", "Standard networks degrade at depth 56.", ""),
        ("figure", r"\begin{figure}\caption{Training vs test error.}\label{fig:1}\end{figure}", "fig:1"),
        ("section", r"\section{Method}", "sec:method"),
        ("theorem", r"\begin{theorem} Identity shortcuts preserve expressivity. \end{theorem}", "thm:1"),
    ], 1):
        anc = Anchor(
            source_file_id="f1", source_sha256="a" * 64,
            byte_start=0, byte_end=len(txt.encode()), char_start=0, char_end=len(txt),
            utf16_start=0, utf16_end=len(txt), line_start=idx, line_end=idx,
            occurrence_id="occ1", node_id=f"n{idx}", original_span_sha256="b" * 64,
        )
        nodes.append(StructuralNode(id=f"n{idx}", type=nt, text=txt, label=lbl or None, anchor=anc))
    return ProjectState(project=proj, files=[f], nodes=nodes)


def test_primary_source_codex_truth_and_10_composable_operators():
    l3 = next(x for x in SCIENTIFIC_CRAFT_CODEX if x["id"] == "L03_elimination_ladder")
    # Must NEVER claim ResNet "eliminates" vanishing gradients or "唯一残余解释"!
    assert "eliminates vanishing gradients" not in l3["rule_en"].lower()
    assert "unlikely" in l3["rule_en"].lower()
    assert "逼出唯一剩下的" not in l3["rule_zh"]
    assert "并未宣称唯一锁定" in l3["rule_zh"]

    l4 = next(x for x in SCIENTIFIC_CRAFT_CODEX if x["id"] == "L04_conceptual_compression_exact_reduction")
    assert "§3.2.1" in l4["rule_en"] and "§4" in l4["rule_en"]

    assert len(COMPOSABLE_REASONING_OPERATORS) == 10
    prompt = format_composable_operators_prompt()
    assert "OP01_constructive_baseline" in prompt
    assert "OP10_direct_explanation" in prompt


def test_quantile_rules_never_auto_trigger_architectural_lift():
    # Even when BOTH intro_total_words and intro_share_pct exceed Q75 (like C02 Swin Transformer!),
    # auto mode must NOT override LLM judgment into architectural_lift!
    fake_audit = {
        "metric_comparisons": [
            {"key": "intro_total_words", "status": "above_band"},
            {"key": "intro_share_pct", "status": "above_band"},
            {"key": "fig1_page", "status": "above_band"},
            {"key": "max_visual_drought_pages", "status": "above_band"},
        ]
    }
    mode, rationale = _resolve_elevation_intensity("auto", fake_audit, {"repetition_pairs": 5}, plan=None)
    assert mode == "surgical_polish"
    assert "advisory" in rationale.lower()

    # Explicit author/plan authorization still activates architectural_lift authoritatively
    mode_exp, _ = _resolve_elevation_intensity("architectural_lift", fake_audit, {}, plan=None)
    assert mode_exp == "architectural_lift"
    mode_plan, _ = _resolve_elevation_intensity("auto", fake_audit, {}, plan={"elevation_intensity": "architectural_lift"})
    assert mode_plan == "architectural_lift"


def test_work_editions_registry_separates_m01_resnet_editions_and_new_classics():
    reg = load_work_editions()
    works = reg.get("works") or {}
    assert len(works) >= 130, f"Expected >=130 works including 2025-2026 & Nature AI4S, got {len(works)}"
    m01 = works.get("M01")
    assert m01 is not None
    assert len(m01["editions"]) >= 2, "M01 ResNet must track both CVF conference and arXiv v1 editions separately!"
    good_sha = m01["editions"][0]["pdf_sha256"]
    ok, _ = verify_edition_binding("M01", good_sha)
    assert ok is True
    bad_ok, msg = verify_edition_binding("M01", "deadbeef" * 8)
    assert bad_ok is False and "mismatch" in msg.lower()


def test_v8_engine_archaeology_tournament_constrained_ranking_and_discovery(tmp_path: Path):
    st = _mk_state(tmp_path)
    cov = build_coverage_manifest(st)
    assert cov["required_artifacts"] >= 3
    assert cov["complete"] is False  # nothing inspected yet!

    arch = build_v8_archaeology_packet(st)
    assert arch["stage"] == "v8_stage1_archaeology"
    assert "Identity shortcuts preserve expressivity" in arch["manuscript_markdown"]
    assert "§1" in arch["manuscript_markdown"]

    tourn = build_v8_tournament_packet(st, {"core_scientific_question": "Why does depth hurt training error?"})
    assert len(tourn["required_routes"]) == 4
    assert len(tourn["composable_reasoning_operators"]) == 10

    # Constrained optimization MUST eliminate high-scoring unsafe route and allow Original to win!
    ranked = rank_tournament_routes_constrained([
        {
            "route_id": "R2_flashy_unsafe",
            "label": "Flashy Overclaim",
            "feasible": False,
            "infeasibility_reasons": ["quantifier_drift"],
            "scores": {"understanding": 9.9, "transfer": 9.9, "curiosity_pull": 10.0, "lunch_retelling": 9.8, "boundary_retention": 1.0, "author_voice": 8.0, "visual_clarity": 9.0},
        },
        {
            "route_id": "R0_original",
            "label": "Original Order",
            "is_original": True,
            "feasible": True,
            "scores": {"understanding": 8.5, "transfer": 8.2, "boundary_retention": 9.0, "lunch_retelling": 7.8, "curiosity_pull": 7.5, "author_voice": 9.5, "visual_clarity": 8.0},
        },
        {
            "route_id": "R1_weak_rewrite",
            "label": "Weak Polish",
            "feasible": True,
            "scores": {"understanding": 7.2, "transfer": 7.0, "boundary_retention": 8.0, "lunch_retelling": 7.0, "curiosity_pull": 7.0, "author_voice": 7.0, "visual_clarity": 7.5},
        },
    ])
    assert ranked["recommended_route_id"] == "R0_original"
    assert len(ranked["eliminated_routes"]) == 1
    assert ranked["eliminated_routes"][0]["route_id"] == "R2_flashy_unsafe"

    disc = build_discovery_workbench_artifact(
        "V8 Study",
        [
            {
                "unresolved_question": "Does gain come from routing or extra width?",
                "competing_explanations": ["Routing mechanism", "Extra capacity"],
                "minimal_discriminating_intervention": "Compare against capacity-matched dense control.",
                "fixed_controls": ["Same FLOPs", "Same seed"],
                "figure_storyboard_panels": [{"panel_label": "Panel A", "purpose": "Capacity-matched training loss"}],
                "falsifies_preferred_hypothesis_possible": True,
            }
        ],
    )
    assert disc["artifact_kind"] == "isolated_author_discovery_workbench"
    assert disc["blueprints"][0]["figure_storyboard_panels"][0]["data_status"] == "PROPOSED_NOT_MEASURED"
    assert json.dumps(disc)


def test_v8_134_classic_dossiers_and_anonymized_operators_loaded():
    from paperstudio.corpus.dossiers import load_deep_craft_dossiers, retrieve_anonymized_operators
    from paperstudio.corpus.store import ExemplarCorpus

    dossiers_list = load_deep_craft_dossiers()
    assert len(dossiers_list) == 134
    assert sum(1 for d in dossiers_list if d.get("adjudication_status") == "dual_model_independent_adjudicated") == 134
    assert sum(1 for d in dossiers_list if (d.get("quote_verification") or {}).get("pass_a_quote_verified")) == 134
    assert sum(1 for d in dossiers_list if (d.get("quote_verification") or {}).get("pass_b_counter_quote_verified")) == 134

    ops = retrieve_anonymized_operators(paper_type="theory", limit=10)
    assert len(ops) >= 1
    for op in ops:
        # Must NEVER expose source work IDs or famous paper names to drafting LLMs
        assert "source_works" not in op
        assert "source_editions" not in op

    corp = ExemplarCorpus()
    stats = corp.stats()
    assert stats["total"] >= 194
    assert stats["by_status"].get("dual_verified", 0) >= 134


def test_v8_fastapi_and_cli_materialize_tournament_and_export_kind(tmp_path: Path):
    from fastapi.testclient import TestClient
    from typer.testing import CliRunner

    from paperstudio.cli import app as cli_app
    from paperstudio.server.app import create_app
    from paperstudio.service import PaperStudioService

    tex = tmp_path / "main.tex"
    tex.write_text(
        "\\documentclass{article}\n\\begin{document}\n"
        "\\section{Introduction}\\label{sec:intro}\n"
        "Deeper models suffer optimization degradation on training data.\n"
        "\\end{document}\n",
        encoding="utf-8",
    )
    pdir = tmp_path / "demo.paperproject"
    svc = PaperStudioService()
    proj = svc.open_project(tex, project_dir=pdir)

    # Seed v8 tournament & isolated discovery workbench sidecars
    v8_dir = pdir / "artifacts" / "v8"
    v8_dir.mkdir(parents=True, exist_ok=True)
    (v8_dir / "tournament.json").write_text(
        json.dumps({
            "recommended_route_id": "R0_original",
            "selected_route_id": None,
            "routes": [
                {"route_id": "R0_original", "label": "Original", "is_original": True, "feasible": True, "constrained_score": 8.5},
                {"route_id": "R2_bad", "label": "Overclaim", "feasible": False, "infeasibility_reasons": ["quantifier_drift"]},
            ],
        }),
        encoding="utf-8",
    )
    (v8_dir / "discovery_workbench.json").write_text(
        json.dumps(build_discovery_workbench_artifact("Demo", [])),
        encoding="utf-8",
    )

    client = TestClient(create_app(service=svc, initial_project_dirs=[pdir]))
    r_state = client.get(f"/api/projects/{proj.id}/state")
    assert r_state.status_code == 200
    body = r_state.json()
    assert body["v8_tournament"]["recommended_route_id"] == "R0_original"
    assert body["v8_discovery_workbench"]["artifact_kind"] == "isolated_author_discovery_workbench"

    # Infeasible route MUST be rejected (400); feasible R0_original MUST succeed (200)
    r_bad = client.post(f"/api/projects/{proj.id}/v8/tournament/select", json={"route_id": "R2_bad"})
    assert r_bad.status_code == 400
    r_ok = client.post(f"/api/projects/{proj.id}/v8/tournament/select", json={"route_id": "R0_original"})
    assert r_ok.status_code == 200
    assert r_ok.json()["v8_tournament"]["selected_route_id"] == "R0_original"

    # Materialize endpoint works cleanly
    r_mat = client.post(f"/api/projects/{proj.id}/v8/materialize", json={"mode": "preview"})
    assert r_mat.status_code == 200
    assert len(r_mat.json()["candidate_hash"]) == 64

    # Verified export without certificate MUST fail closed; draft export MUST succeed with UNVERIFIED_DRAFT_WARNING.txt
    r_ver = client.post(f"/api/projects/{proj.id}/export", json={"export_kind": "verified"})
    assert r_ver.status_code == 200 and r_ver.json()["success"] is False
    r_draft = client.post(f"/api/projects/{proj.id}/export", json={"export_kind": "draft"})
    assert r_draft.status_code == 200 and r_draft.json()["success"] is True
    assert r_draft.json()["export_kind"] == "draft"
    assert (Path(r_draft.json()["output_dir"]) / "UNVERIFIED_DRAFT_WARNING.txt").is_file()

    # CLI smoke test for v8-archaeology, v8-tournament, v8-materialize
    runner = CliRunner()
    out_arch = tmp_path / "arch.json"
    res_a = runner.invoke(cli_app, ["v8-archaeology", str(pdir), "--out", str(out_arch)])
    assert res_a.exit_code == 0 and out_arch.is_file()
    out_t = tmp_path / "tourn.json"
    res_t = runner.invoke(cli_app, ["v8-tournament", str(pdir), "--archaeology", str(out_arch), "--out", str(out_t)])
    assert res_t.exit_code == 0 and out_t.is_file()
    res_m = runner.invoke(cli_app, ["v8-materialize", str(pdir), "--mode", "preview", "--json"])
    assert res_m.exit_code == 0 and len(json.loads(res_m.stdout)["candidate_hash"]) == 64


def test_jhep_command_abstract_before_begin_document_is_editable_abstract(tmp_path: Path):
    from paperstudio.ingest.latex import ingest_latex

    tex = tmp_path / "jhep.tex"
    tex.write_text(
        "\\documentclass{article}\n"
        "\\abstract{We uncover a two-level synchronization gap inside Diffusion Transformers.}\n"
        "\\begin{document}\n"
        "\\section{Introduction}\nHello.\n"
        "\\end{document}\n",
        encoding="utf-8",
    )
    res = ingest_latex(tex)
    abs_nodes = [n for n in res.nodes if n.type == "abstract"]
    assert len(abs_nodes) == 1
    assert abs_nodes[0].read_only is False
    assert "two-level synchronization gap" in abs_nodes[0].text
