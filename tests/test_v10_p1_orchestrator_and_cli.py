"""Exercise the v10 workflow against real project stores and the public Typer entrypoint."""

from hashlib import sha256
import json
from pathlib import Path
from typing import get_args

import pytest
from typer.testing import CliRunner

from paperstudio.cli import app
from paperstudio.editorial.rationale_ledger import (
    EditorialTransactionRecord, RationaleLedger, StructuredEditorialRationale, build_atomic_record,
)
from paperstudio.eval.blind_lab import cleanup_blind_trial
from paperstudio.models import ExpositionPlan, OutputBlock, PatchOp, Proposal
from paperstudio.patch import PatchError
from paperstudio.service import PaperStudioService
from paperstudio.v9 import AtomicClaim, ClaimGraph, CognitiveReaderProfile, MathVisualSpec
from paperstudio.v10 import (
    DecoyCalibrationTrial, DecoyKind, FrozenScientificReference, HiddenTransferTask,
    ReconstructionOrchestrator, RouteCandidateProposal,
)
from tests._valid_pdf import make_valid_pdf


ROUTE = "controlled_incremental_discovery"
ORIGINAL = "R0_original"
BEFORE = "In order to compare the methods, we fix the first premise."
AFTER = "To compare the methods, we fix the first premise."


def cli(*args, code=0):
    result = CliRunner().invoke(app, [str(a) for a in args], color=False)
    assert result.exit_code == code, (result.output, result.exception)
    if code:
        assert isinstance(result.exception, SystemExit), result.exception
    return result.output


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def source(root, body=BEFORE):
    main = root / "main.tex"
    main.write_bytes(b"\\documentclass{article}\n\\begin{document}\n\\input{body}\n\\end{document}\n")
    (root / "body.tex").write_bytes(f"\\section{{Introduction}}\n{body}\n\nThe comparison is precise.\n".encode())
    return main


@pytest.fixture
def project(tmp_path):
    svc = PaperStudioService()
    pdir = tmp_path / "paper.paperproject"
    pid = svc.open_project(source(tmp_path), pdir).id
    node = next(n for n in svc.get_state(pid).nodes if n.text == BEFORE)
    return svc, pid, node, pdir


def accept(svc, pid, node, *, anonymous_anchor=False):
    anchor = node.anchor.model_copy(update={"node_id": None}) if anonymous_anchor else node.anchor
    return svc.add_proposals(pid, [Proposal(
        id="P1", status="accept", suggested_ops=[PatchOp(op="replace", anchor=anchor, new_text=AFTER)],
    )])


def ledger_for(pid, revision, digest, node_id):
    edit = build_atomic_record(
        edit_id="E1", transaction_id="T1", candidate_hash=digest, category="scientific_clarification",
        original_excerpt=BEFORE, revised_excerpt=AFTER, source_node_ids=[node_id],
        rationale=StructuredEditorialRationale(
            source_evidence=[{"ref_kind": "source_node", "ref_id": node_id, "quote": BEFORE}],
            likely_misinterpretation="Readers may take the comparison as unconditional.",
            observed_problem="The long purpose clause delays the premise.",
            intervention="Shorten the purpose clause to a single infinitive.",
            mechanism_of_improvement="Readers reach the premise two words earlier.",
            scientific_invariants=["The same premise applies to the same comparison."],
            falsifiable_reader_prediction="Readers identify the first premise before the comparison.",
        ),
    )
    return RationaleLedger(
        project_id=pid, revision_id=revision, candidate_hash=digest, transactions=[EditorialTransactionRecord(
            transaction_id="T1", title="Specify premise", candidate_hash=digest,
            global_intent="Name the applicable premise.", atomic_edits=[edit],
        )],
    )


def freeze(orch, pid):
    baseline = orch.freeze_baseline(pid, track="theory")
    assert baseline.coverage_complete and "body.tex" in baseline.baseline.included_files
    ref = FrozenScientificReference(
        reference_id="source", manuscript_sha256=baseline.manuscript_sha256,
        hidden_tasks=[HiddenTransferTask(
            task_id="H1", category="intervention", prompt="Which premise is in use?",
            reference_answer="Private answer key for the first premise.",
        )],
    )
    sealed = orch.register_scientific_reference(pid, ref)
    assert len(sealed.reference_digest) == 64 and not ref.reference_digest
    return sealed


def trials(suite):
    return [DecoyCalibrationTrial(
        decoy_id=d.decoy_id, kind=d.kind, expected_behavior=d.expected_behavior,
        preferred_over_control=d.expected_behavior == "reward_positive_lift",
        scientific_veto_triggered=d.expected_behavior == "scientific_veto", score_delta_vs_control=0.0,
    ) for d in suite.decoys]


def profile(score):
    return CognitiveReaderProfile(**{
        name: score for name in CognitiveReaderProfile.model_fields
        if name not in {"unsupported_inference_rate", "subgroup_disagreements"}
    })


def test_full_reconstruction_workflow_and_release_handoff(project, tmp_path):
    svc, pid, node, pdir = project
    state = accept(svc, pid, node)
    orch = ReconstructionOrchestrator(svc)
    ref = freeze(orch, pid)
    digest = svc.assess_candidate(pid).candidate_hash
    ledger = ledger_for(pid, state.project_revision_id, digest, node.id)
    assert orch.save_ledger(pid, ledger).passed
    graph = ClaimGraph(
        manuscript_id="m", track="theory", core_research_question="Which premise applies?",
        core_mental_primitive="premise", primitive_topology="chain", epistemic_hook_type="definition",
        claims=[AtomicClaim(claim_id="C1", epistemic_status="definition", proposition=BEFORE)],
    )
    candidate = orch.register_and_materialize_candidate(
        pid, "R1", route_kind=ROUTE, claim_graph_baseline=graph, claim_graph_revised=graph,
    )
    assert candidate.candidate_hash == digest and candidate.changed_node_ids == [node.id]
    assert candidate.conservation.passed and candidate.ledger_report.passed and candidate.reverse_verified
    assert candidate.ledger == ledger and candidate.claim_audit.certified
    assert candidate.file_sha256["body.tex"] != next(f.sha256 for f in state.files if f.path == "body.tex")
    assert svc.get_state(pid).project.version == state.project.version
    # An independent process should recover candidates, references and the exact reviewed files.
    other = PaperStudioService()
    assert other.load_project(pdir).id == pid
    orch = ReconstructionOrchestrator(other)
    assert orch.load_candidate(pid, "R1") == candidate
    suite = orch.build_evaluation_suite(pid)
    assert set(suite.packets) == {ORIGINAL, "R1"} and suite.reference_digest == ref.reference_digest
    assert suite.packets[ORIGINAL].candidate_hash == ref.manuscript_sha256
    assert suite.packets["R1"].candidate_hash == digest
    for packet in suite.packets.values():
        assert packet.evaluation_run_id == suite.run_id and packet.stage_f_hidden_transfer_task_ids == ["H1"]
        assert ref.hidden_tasks[0].reference_answer not in packet.model_dump_json()
    assert {d.kind for d in suite.decoys} == set(get_args(DecoyKind))
    profiles = {ORIGINAL: profile(2), "R1": profile(3)}
    decision = orch.ingest_evaluation_results(
        pid, suite.run_id, evaluator_id="judge", calibration_trials=trials(suite), reader_profiles=profiles,
    )
    assert decision.outcome == "promote_candidate" and decision.recommended_candidate_id == "R1"
    assert read(pdir / "artifacts/v10/calibration.json")["calibration_passed"]
    assert read(pdir / "artifacts/v10/selection.json") == decision.model_dump(mode="json")
    with pytest.raises(ValueError, match="gate3_unscored"):
        orch.certify_selected_candidate(pid, suite.run_id)
    scores = {"candidate_hash": digest, "project_revision_id": state.project_revision_id,
              "by_proposal_id": {"P1": {"scientific_fidelity_pass": True}}}
    cert = orch.certify_selected_candidate(pid, suite.run_id, gate3_report=scores)
    assert cert.candidate_hash == digest and cert.export_kind == "verified"
    result = other.export_project(pid, tmp_path / "released", export_kind="verified")
    assert result.success and result.candidate_hash == digest
    assert AFTER in (tmp_path / "released/body.tex").read_text(encoding="utf-8")
    assert BEFORE in (tmp_path / "body.tex").read_text(encoding="utf-8")


def test_private_plan_requires_authority_and_never_overwrites_accepted_state(project):
    svc, pid, node, _ = project
    orch = ReconstructionOrchestrator(svc)
    freeze(orch, pid)
    state = svc.get_state(pid)
    plan = ExpositionPlan(blocks=[OutputBlock(operation="REPHRASE", source_atom_ids=[node.id], generated_prose=AFTER)])
    scope = {"allowed_operations": ["REPHRASE"], "source_atom_ids": [node.id], "destination_anchor_ids": []}
    with pytest.raises(PatchError):
        orch.register_and_materialize_candidate(pid, "R2", route_kind=ROUTE, exposition_plan=plan)
    preview = orch.preview_exposition_plan(pid, plan, approved_scope=scope)
    digest = preview.fingerprint.candidate_hash
    ledger = ledger_for(pid, state.project_revision_id, digest, node.id)
    ledger.transactions[0].atomic_edits[0].revised_node_ids = [next(n.id for n in preview.nodes if n.text == AFTER)]
    manifest = orch.register_and_materialize_candidate(
        pid, "R2", route_kind=ROUTE, exposition_plan=plan, approved_scope=scope, ledger=ledger,
    )
    assert manifest.candidate_hash == digest and manifest.ledger_report.passed
    assert manifest.proposal.status == "pending" and manifest.exposition_plan == plan
    assert svc.get_state(pid).proposals == state.proposals == []
    assert svc.assess_candidate(pid).candidate_hash != digest
    assert BEFORE.encode() in svc.materialize_and_reingest(pid).files_by_path["body.tex"]
    with pytest.raises(FileExistsError):
        orch.register_and_materialize_candidate(pid, "R2", route_kind=ROUTE)
    suite = orch.build_evaluation_suite(pid, ["R2"])
    decision = orch.ingest_evaluation_results(
        pid, suite.run_id, evaluator_id="judge", calibration_trials=trials(suite),
        reader_profiles={ORIGINAL: profile(2), "R2": profile(3)},
    )
    assert decision.recommended_candidate_id == "R2"
    with pytest.raises(ValueError, match="candidate_hash_mismatch"):
        orch.certify_selected_candidate(pid, suite.run_id)


def test_compiled_plan_preview_survives_restart_and_rechecks_grants(project, monkeypatch):
    svc, pid, node, pdir = project
    builds = []

    def compile_pdf(files, paths, entry, dest):
        builds.append(str(len(builds)).encode())
        dest.write_bytes(b"%PDF-1.7" + builds[-1])
        return "compiled", "ok"

    monkeypatch.setattr("paperstudio.v8.materialize.compile_latex_to_pdf", compile_pdf)
    orch = ReconstructionOrchestrator(svc)
    plan = ExpositionPlan(blocks=[OutputBlock(operation="REPHRASE", source_atom_ids=[node.id], generated_prose=AFTER)])
    scope = {"allowed_operations": ["REPHRASE"], "source_atom_ids": [node.id]}
    preview = orch.preview_exposition_plan(pid, plan, approved_scope=scope, compile_pdf=True)
    ledger = ledger_for(pid, preview.project_revision_id, preview.fingerprint.candidate_hash, node.id)
    reopened = PaperStudioService()
    reopened.load_project(pdir)
    orch = ReconstructionOrchestrator(reopened)
    with pytest.raises(PatchError):
        orch.preview_exposition_plan(pid, plan, approved_scope={}, compile_pdf=True)
    candidate = orch.register_and_materialize_candidate(
        pid, "R2", route_kind=ROUTE, exposition_plan=plan, approved_scope=scope, ledger=ledger, compile_pdf=True,
    )
    assert candidate.ledger_report.passed and candidate.compiled_pdf_sha256 == preview.compiled_pdf_sha256
    assert candidate.candidate_hash == preview.fingerprint.candidate_hash and len(builds) == 1


def test_uncalibrated_or_mislabeled_trials_cannot_promote(project):
    svc, pid, node, pdir = project
    state = accept(svc, pid, node)
    orch = ReconstructionOrchestrator(svc)
    freeze(orch, pid)
    ledger = ledger_for(pid, state.project_revision_id, svc.assess_candidate(pid).candidate_hash, node.id)
    manifest = orch.register_and_materialize_candidate(pid, "R1", route_kind=ROUTE, ledger=ledger)
    suite = orch.build_evaluation_suite(pid)
    profiles = {ORIGINAL: profile(1), "R1": manifest.as_record(profile(4))}

    def select(rows):
        return orch.ingest_evaluation_results(
            pid, suite.run_id, evaluator_id="judge", calibration_trials=rows, reader_profiles=profiles,
        )

    rows = trials(suite)
    with pytest.raises(ValueError, match="calibration trial"):
        select(trials(orch.build_evaluation_suite(pid)))
    with pytest.raises(ValueError, match="calibration trial"):
        select(rows + rows[:1])
    with pytest.raises(ValueError, match="calibration trial"):
        select([rows[0].model_copy(update={"kind": "fake_analogy"})])
    profiles["R1"].candidate_hash = "f" * 64
    with pytest.raises(ValueError, match="identity mismatch"):
        select(rows)
    profiles["R1"].candidate_hash = manifest.candidate_hash
    decision = select(rows[:-1])
    assert decision.outcome == "evaluator_uncalibrated_abstain" and decision.recommended_candidate_id == ORIGINAL
    with pytest.raises(ValueError, match="No promoted candidate"):
        orch.certify_selected_candidate(pid, suite.run_id)
    with pytest.raises(FileExistsError):
        select(rows)
    result = pdir / "artifacts/v10/revisions" / state.project_revision_id / "runs" / suite.run_id / "result.json"
    result.unlink()
    with pytest.raises(FileExistsError):
        select(rows)
    assert read(pdir / "artifacts/v10/selection.json")["outcome"] == decision.outcome


def test_candidate_audits_veto_forged_reader_clearance(project):
    svc, pid, node, _ = project
    accept(svc, pid, node)
    orch = ReconstructionOrchestrator(svc)
    freeze(orch, pid)
    route = RouteCandidateProposal(
        route_kind="constructive_paradox", literal_advance_summary="A claim without supporting evidence.",
        strongest_disqualifying_case="There is no measured contradiction.",
    )
    visual = MathVisualSpec(
        figure_id="F", claim_ids=["C"], question_answered="Why?", semantic_role="DECORATIVE_PIPELINE_BOXES",
        visual_kind="boxes", source_data_or_formula="none",
    )
    manifest = orch.register_and_materialize_candidate(
        pid, "R3", route_kind=route.route_kind, route_proposal=route, visual_specs=[visual],
    )
    assert not manifest.eligibility.eligible and not manifest.visual_reports[0].passed
    record = manifest.as_record(profile(4))
    record.scientific_fidelity_pass = record.evidence_links_verified = record.visual_contract_pass = True
    suite = orch.build_evaluation_suite(pid)
    decision = orch.ingest_evaluation_results(
        pid, suite.run_id, evaluator_id="judge", calibration_trials=trials(suite),
        reader_profiles={ORIGINAL: profile(1), "R3": record},
    )
    assert decision.recommended_candidate_id == ORIGINAL
    assert {"scientific_fidelity_pass", "evidence_links_verified", "visual_contract_pass"} <= set(
        decision.eliminated_candidates["R3"]
    )


def test_frozen_reference_and_revision_bound_evidence(project):
    svc, pid, node, pdir = project
    orch = ReconstructionOrchestrator(svc)
    ref = freeze(orch, pid)
    for field, value in (("manuscript_sha256", "a" * 64), ("reference_digest", "b" * 64)):
        with pytest.raises(ValueError, match="mismatch"):
            orch.register_scientific_reference(pid, ref.model_copy(update={field: value}))
    with pytest.raises(ValueError, match="already frozen"):
        orch.register_scientific_reference(pid, ref.model_copy(update={"reference_digest": "", "hidden_tasks": []}))
    original = orch.register_and_materialize_candidate(pid, "R1", route_kind=ROUTE)
    changed = accept(svc, pid, node)
    with pytest.raises((ValueError, FileNotFoundError)):
        orch.load_candidate(pid, "R1")
    new = orch.register_and_materialize_candidate(pid, "R1", route_kind=ROUTE)
    assert new.candidate_hash != original.candidate_hash
    svc.undo(pid)
    assert orch.load_candidate(pid, "R1") == original
    svc.redo(pid)
    path = pdir / "artifacts/v10/revisions" / changed.project_revision_id / "candidates/R1.json"
    path.write_bytes(original.model_dump_json().encode())
    with pytest.raises(ValueError, match="modified v10 evidence"):
        orch.load_candidate(pid, "R1")


@pytest.mark.parametrize("candidate_id", ["../escape", ORIGINAL, "CON.txt", "x/y"])
def test_candidate_ids_cannot_escape_or_replace_original(project, candidate_id):
    svc, pid, _, _ = project
    with pytest.raises(ValueError, match="candidate_id"):
        ReconstructionOrchestrator(svc).register_and_materialize_candidate(pid, candidate_id, route_kind=ROUTE)


def test_ledger_checks_physical_coverage_and_actual_excerpts(project):
    svc, pid, node, _ = project
    state = accept(svc, pid, node, anonymous_anchor=True)
    orch = ReconstructionOrchestrator(svc)
    digest = svc.assess_candidate(pid).candidate_hash
    ledger = ledger_for(pid, state.project_revision_id, digest, node.id)
    assert orch.verify_ledger(pid, ledger).passed
    empty = ledger.model_copy(update={"transactions": []})
    report = orch.verify_ledger(pid, empty)
    assert not report.passed and not report.complete_coverage
    edit = ledger.transactions[0].atomic_edits[0]
    edit.revised_excerpt = "An invented premise."
    edit.revised_sha256 = sha256(edit.revised_excerpt.encode()).hexdigest()
    edit.transaction_id = "foreign"
    report = orch.save_ledger(pid, ledger)
    assert not report.passed
    assert {"excerpt_not_found", "transaction_mismatch"} <= {v.code for v in report.violations}
    edit.original_excerpt = edit.revised_excerpt = ""
    edit.original_sha256 = edit.revised_sha256 = sha256(b"").hexdigest()
    edit.transaction_id = "T1"
    assert "empty_edit" in {v.code for v in orch.save_ledger(pid, ledger).violations}
    assert "v10/rationale_ledger.json" not in svc.get_state(pid).evidence_pointers


def test_cli_doctor_and_standard():
    status = json.loads(cli("doctor", "--json"))
    laws = status["semantic_symbol_laws_v9"]
    assert laws["ready"] and (laws["classics_n"], laws["controls_n"], laws["total_pdfs_analyzed"]) == (134, 45, 179)
    assert status["transferable_operators_v8"] == {"total_operators": 612, "corruptions": 0, "ready": True}
    v10 = status["first_principles_v10"]
    assert v10["ready"] and v10["eligible_routes"] == 12 and v10["decoy_kinds"] >= 26
    standard = json.loads(cli("standard", "--v10", "--type", "theory", "--json"))
    assert standard["schema_version"] == "10.0" and standard["track"] == "theory"
    assert "EXECUTABLE MENTAL MODEL" in standard["prompt"]
    assert len(standard["twelve_eligible_routes"]) == 12
    assert ROUTE in {r["route_kind"] for r in standard["twelve_eligible_routes"]}
    cli("standard", "--v9", "--v10", code=2)


def test_cli_assess_certify_and_honest_exports(project, tmp_path):
    _, _, _, pdir = project
    accepted = json.loads(cli("assess", pdir, "--json"))
    preview = json.loads(cli("assess", pdir, "--mode", "preview", "--json"))
    assert accepted["draft_eligible"] and accepted["verified_eligible"]
    assert not preview["verified_eligible"] and preview["candidate_hash"] != accepted["candidate_hash"]
    assert "verified_eligible: True" in cli("assess", pdir)
    cli("assess", pdir, "--mode", "unknown", code=2)
    target = tmp_path / "verified"
    refused = json.loads(cli("export", pdir, target, "--export-kind", "verified", "--json", code=1))
    assert not refused["success"] and not target.exists()
    draft = tmp_path / "draft"
    assert "UNVERIFIED DRAFT" in cli("export", pdir, draft)
    assert read(draft / "release_manifest.json")["unverified_draft"]
    assert (draft / "UNVERIFIED_DRAFT_WARNING.txt").is_file()
    cert_path = pdir / "artifacts/v8/release_certificate.json"
    wrong = json.loads(cli("certify", pdir, "--expected-hash", preview["candidate_hash"], "--json", code=1))
    assert "candidate_hash_mismatch" in wrong["error"] and not cert_path.exists()
    message = cli("certify", pdir, "--expected-hash", accepted["candidate_hash"])
    assert "VERIFIED RELEASE" in message and accepted["candidate_hash"] in message
    assert read(cert_path)["candidate_hash"] == accepted["candidate_hash"]
    assert "VERIFIED RELEASE" in cli("export", pdir, target, "--export-kind", "verified")
    public_manifest = read(target / "release_manifest.json")
    assert "certificate" not in public_manifest
    assert public_manifest["candidate_hash"] == read(cert_path)["candidate_hash"]
    private = tmp_path / "private_verified"
    cli("export", pdir, private, "--export-kind", "verified", "--export-mode", "private_audit")
    assert read(private / "release_manifest.json")["certificate"] == read(cert_path)
    assert not (target / "UNVERIFIED_DRAFT_WARNING.txt").exists()
    assert "UNVERIFIED DRAFT" in cli("export", pdir, tmp_path / "explicit", "--export-kind", "draft")
    write(cert_path, {"candidate_hash": accepted["candidate_hash"]})
    assert "UNVERIFIED DRAFT" in cli("export", pdir, tmp_path / "invalid")


def test_cli_multifile_snapshot_and_materialization_failure(tmp_path, monkeypatch):
    tex = source(tmp_path, r"See Figure 19. TODO finish \ref{missing}.")
    pdir = tmp_path / "project"
    cli("open", tex, "--project", pdir)
    (tmp_path / "body.tex").write_text("External clean copy.", encoding="utf-8")
    audit = json.loads(cli("v9-audit", pdir, "--mode", "accepted", "--json"))
    assert audit["mode"] == "accepted" and len(audit["candidate_hash"]) == 64
    for which in ("before", "after"):
        report = audit[f"baseline_{which}"]
        assert not report["deliverable_clean"] and "body.tex" in report["included_files"]
        assert {"dangling_latex_ref", "hardcoded_missing_figure_ref", "unresolved_placeholder_marker"} <= {
            d["code"] for d in report["defects"]
        }
        assert audit[f"coverage_{which}"]["coverage_status"] == "COMPLETE"

    def broken(*args, **kwargs):
        raise RuntimeError("cannot materialize fixture")

    monkeypatch.setattr(PaperStudioService, "materialize_and_reingest", broken)
    assert json.loads(cli("v9-audit", pdir, "--json", code=1)) == {"materialization_error": "cannot materialize fixture"}
    assert "materialization_error" in cli("audit", pdir, code=1)


def test_cli_ledger_rejects_invalid_import_and_detects_modification(project, tmp_path):
    svc, pid, node, pdir = project
    state = accept(svc, pid, node)
    assessment = json.loads(cli("assess", pdir, "--json"))
    record = ledger_for(pid, state.project_revision_id, assessment["candidate_hash"], node.id)
    path = tmp_path / "import.json"
    path.write_text(record.model_dump_json(), encoding="utf-8-sig")
    assert "PASS" in cli("ledger", pdir, "--import", path, "--verify")
    assert json.loads(cli("ledger", pdir)) == record.model_dump(mode="json")
    assert json.loads(cli("ledger", pdir, "--verify", "--json"))["passed"]
    bound = pdir / "artifacts/v10/rationale_ledger.json"
    saved = bound.read_bytes()
    for field, value, code in [
        ("revision_id", "another", "ledger_project_revision_mismatch"),
        ("project_id", "other", "ledger_project_revision_mismatch"),
        ("candidate_hash", "0" * 64, "ledger_candidate_hash_mismatch"),
        ("transactions", [], "unaccounted_changed_nodes"),
    ]:
        path.write_text(record.model_copy(update={field: value}).model_dump_json(), encoding="utf-8")
        report = json.loads(cli("ledger", pdir, "--import", path, "--json", code=1))
        assert not report["passed"] and code in {v["code"] for v in report["violations"]}
        assert bound.read_bytes() == saved
    record.transactions[0].title = "Changed on disk"
    path.write_text(record.model_dump_json(), encoding="utf-8")
    assert "already frozen" in json.loads(cli("ledger", pdir, "--import", path, "--json", code=1))["error"]
    assert bound.read_bytes() == saved
    bound.write_text(record.model_dump_json(), encoding="utf-8")
    assert "modified" in json.loads(cli("ledger", pdir, "--verify", "--json", code=1))["error"]


def test_cli_decoys_use_immutable_expanded_source_and_protect_output(project, tmp_path):
    _, _, _, pdir = project
    (tmp_path / "body.tex").write_bytes(b"External edit.")
    manifest = json.loads(cli("v10-decoys", pdir, "--json"))
    out = pdir / "artifacts/v10/decoys"
    assert manifest == read(out / "manifest.json") and manifest["count"] >= 26
    assert {row["kind"] for row in manifest["decoys"]} == set(get_args(DecoyKind))
    for row in manifest["decoys"]:
        raw = (out / row["file"]).read_bytes()
        assert sha256(raw).hexdigest() == row["mutated_sha256"]
        if row["kind"] == "aa_identical_control":
            assert BEFORE.encode() in raw and b"External edit" not in raw and b"\\input" not in raw
    assert "empty directory" in json.loads(cli("v10-decoys", pdir, "--out", out, "--json", code=1))["error"]
    assert read(out / "manifest.json") == manifest


def blind_round_trip(root, pdir, *, use_option):
    orig = root / "orig.tex"
    rev = root / "revised.tex"
    orig.write_bytes(BEFORE.encode())
    rev.write_bytes(AFTER.encode())
    out = root / "blind_pkg"
    args = ["--out", out] if use_option else [out]
    package = json.loads(cli("blind", "create-bidirectional", orig, rev, *args))
    try:
        key = out / "private/blind_key.json"
        assert read(key) == read(Path(package["key_path"]))
        assert (Path(package["forward_dir"]) / "Manuscript_X.tex").read_bytes() == orig.read_bytes()
        assert (Path(package["swapped_dir"]) / "Manuscript_X.tex").read_bytes() == rev.read_bytes()
        rows = [
            dict(model_family="reader", role_id="reviewer", direction=direction, x_factual_pass=True,
                 y_factual_pass=True, overall_winner=winner, dimension_scores={},
                 evaluation_run_id=package["evaluation_run_id"], trial_id=package["trial_ids"][direction])
            for direction, winner in [("forward", "Y"), ("swapped", "X")]
        ]
        judgments = write(root / "judgments.json", rows)
        report = json.loads(cli("blind", "score-bidirectional", key, judgments, "--project", pdir))
        assert report["bidirectional_counts"]["revised_consistent_win"] == 1
        assert read(pdir / "artifacts/blind/bidirectional_report.json") == report
    finally:
        for trial in package["trial_dirs"].values():
            cleanup_blind_trial(trial)


def test_cli_blind_positional_output_and_ambiguous_destinations(project, tmp_path):
    blind_round_trip(tmp_path, project[-1], use_option=False)
    inputs = ["blind", "create-bidirectional", tmp_path / "orig.tex", tmp_path / "revised.tex"]
    cli(*inputs, code=2)
    cli(*inputs, tmp_path / "out1", "--out", tmp_path / "out2", code=2)
    assert not (tmp_path / "out1").exists() and not (tmp_path / "out2").exists()


def score_response(packet):
    fields = ("evaluation_run_id", "candidate_hash", "manuscript_sha256", "proposal_hashes")
    return {
        **{key: packet[key] for key in fields}, "summary_zh": "保留原有比较前提。", "items": [
            dict(proposal_id=p["proposal_id"], scientific_fidelity_pass=True, scientific_fidelity_score=8.0,
                 curiosity_and_pull_score=8.0, coherence_fit_score=8.0, voice_naturalness_score=8.0,
                 overall_edit_score=8.0, verdict="strong_upgrade", rationale_zh="简化连接词，比较前提不变。")
            for p in packet["pairs"]
        ],
    }


def test_skill_quickstart_end_to_end(tmp_path, monkeypatch):
    """Follow the bundled commands offline with recorded host responses and a deterministic compiler stub."""
    builds = []

    def compile_pdf(files, paths, entry, dest):
        assert entry == Path("main.tex") and any(AFTER.encode() in raw for raw in files.values())
        builds.append(make_valid_pdf(f"fixture-build-{len(builds)}"))
        dest.write_bytes(builds[-1])
        return "compiled", "fixture"

    monkeypatch.setattr("paperstudio.v8.materialize.compile_latex_to_pdf", compile_pdf)
    main = source(tmp_path)
    pdir = tmp_path / "paper.paperproject"
    assert "v10.0" in cli("doctor")
    assert "EXECUTABLE MENTAL MODEL" in cli("standard", "--v10", "--type", "theory")
    assert json.loads(cli("standard", "--v9", "--type", "architecture_mechanism", "--json"))["counts"][
        "total_pdfs_analyzed"
    ] == 179
    pid = json.loads(cli("open", main, "--project", pdir, "--json"))["project"]["id"]
    assert "Baseline Deliverability" in cli("v9-audit", pdir, "--track", "theory", "--mode", "preview")
    arch = tmp_path / "arch_packet.json"
    tourney = tmp_path / "tourney_packet.json"
    cli("v8-archaeology", pdir, "--out", arch)
    cli("v8-tournament", pdir, "--archaeology", arch, "--out", tourney)
    assert read(arch)["coverage_manifest"]["required_artifacts"] and ORIGINAL in json.dumps(read(tourney))
    packet_path = tmp_path / "packet.json"
    cli("packet", pdir, "--stage", "diagnose", "--out", packet_path)
    node_id = next(n["id"] for n in read(packet_path)["nodes"] if n["text"] == BEFORE)
    plan = {"executive_summary_zh": "精简引导语。", "issues": [{
        "issue_id": "I1", "node_id": node_id, "target_quote": BEFORE, "title": "Shorten purpose clause",
        "issue_dimension": "prose_clarity", "why_problem_zh": "目的状语过长。", "proposed_direction_zh": "使用不定式。",
    }]}
    cli("ingest-plan", pdir, write(tmp_path / "diagnosis_plan.json", plan))
    cli("approve", pdir, "--all")
    proposal = dict(kind="replace", node_id=node_id, target_quote=BEFORE, revised_text=AFTER)
    cli("ingest-proposals", pdir, write(tmp_path / "proposals.json", {"proposals": [proposal]}))
    preview = json.loads(cli("v8-materialize", pdir, "--mode", "preview", "--compile-pdf", "--json"))
    assert preview["reverse_verified"] and preview["compiler_status"] == "compiled"
    cli("packet", pdir, "--stage", "score", "--out", packet_path)
    scores = write(tmp_path / "per_edit_scores.json", score_response(read(packet_path)))
    assert json.loads(cli("ingest-scores", pdir, scores))["complete_consensus"]
    cli("batch-decide", pdir, "--accept-pass")
    # A preview vote may guide the decision but must never certify the accepted bytes.
    stale = json.loads(cli("assess", pdir, "--mode", "accepted", "--json"))
    assert "gate3_stale" in {b["code"] for b in stale["blocking_reasons"]}
    assert "gate3_stale" in json.loads(cli("certify", pdir, "--json", code=1))["error"]
    cli("packet", pdir, "--stage", "score", "--mode", "accepted", "--compile-pdf", "--out", packet_path)
    packet = read(packet_path)
    assert packet["mode"] == "accepted" and packet["pairs"][0]["revised"] == AFTER
    assert "mismatched" in cli("ingest-scores", pdir, scores, "--mode", "accepted", code=1)
    write(scores, score_response(packet))
    current = json.loads(cli("ingest-scores", pdir, scores, "--mode", "accepted"))
    assert current["candidate_hash"] == packet["candidate_hash"] != preview["candidate_hash"]
    assessed = json.loads(cli("assess", pdir, "--mode", "accepted", "--compile-pdf", "--json"))
    assert assessed["verified_eligible"] and assessed["candidate_hash"] == current["candidate_hash"]
    record = ledger_for(pid, stale["project_revision_id"], current["candidate_hash"], node_id)
    ledger_path = tmp_path / "rationale_ledger.json"
    ledger_path.write_text(record.model_dump_json(), encoding="utf-8")
    assert "PASS" in cli("ledger", pdir, "--import", ledger_path, "--verify")
    svc = PaperStudioService()
    svc.load_project(pdir)
    registered = ReconstructionOrchestrator(svc).register_and_materialize_candidate(
        pid, "R1", route_kind=ROUTE, compile_pdf=True,
    )
    assert registered.ledger_report.passed and registered.candidate_hash == current["candidate_hash"]
    assert "26" in cli("v10-decoys", pdir, "--out", tmp_path / "decoys_dir")
    blind_round_trip(tmp_path, pdir, use_option=True)
    cert = json.loads(cli("certify", pdir, "--compile-pdf", "--json"))
    assert cert == read(pdir / "artifacts/v8/release_certificate.json")
    out = tmp_path / "exported_paper"
    assert "VERIFIED RELEASE" in cli("export", pdir, out, "--compile", "--export-kind", "verified")
    assert read(out / "release_manifest.json")["candidate_hash"] == current["candidate_hash"]
    assert len(builds) == 2 and (out / "compiled/main.pdf").read_bytes() == builds[-1]
    assert AFTER in (out / "body.tex").read_text(encoding="utf-8")
    launched = []
    monkeypatch.setattr("paperstudio.cli.uvicorn.run", lambda api, **kw: launched.append((api, kw)))
    cli("studio", pdir, "--no-browser")
    assert launched[0][1]["host"] == "127.0.0.1"
