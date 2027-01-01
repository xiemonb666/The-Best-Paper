"""End-to-end v8 structural edits, release checks and blind trials."""

import json
from functools import partial
from hashlib import sha256
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from pydantic import BaseModel, ValidationError

from paperstudio.eval.blind_lab import BlindEvaluator, build_event_reader_probe, cleanup_blind_trial
from paperstudio.models import (
    AdjudicatedDossier, AlignmentEdge, BidirectionalClaimAudit, CandidateFingerprint, Claim,
    ClaimDisposition, CoverageManifest, DiscoveryBlueprint, EvidenceAtom, EvidenceSpan,
    ExpositionPlan, OutputBlock, PatchOp, Proposal, ReleaseCertificate, ScientificRelation,
    SectionPlan, TransferableOperator, WorkEditionRef,
)
from paperstudio.patch import apply_reverse
from paperstudio.providers import OpenAICompatProvider, ProviderGateway, Reply
from paperstudio.service import PaperStudioService
from paperstudio.v8.compiler import compile_exposition_plan
from paperstudio.v8.convergence import AXES, BranchCoordinator
from paperstudio.v8.fingerprint import compute_candidate_fingerprint, issue_release_certificate, verify_attestation
from paperstudio.v8.materialize import materialize_and_reingest
from tests._valid_pdf import make_valid_pdf


def project(tmp_path, text, name="main.tex"):
    path = tmp_path / name
    path.write_bytes(text.encode())
    svc = PaperStudioService()
    pid = svc.open_project(path, tmp_path / "project").id
    state = svc.get_state(pid)
    return svc, state, svc._originals(state)


def round_trip(*models):
    for model in models:
        assert type(model).model_validate_json(model.model_dump_json()) == model


def test_dossier_preserves_evidence_levels_and_edition():
    ref = WorkEditionRef(work_id="w", edition_id="e", edition_kind="conference", pdf_sha256="a" * 64,
                         venue="Sample", year=2025, page_count=3, source_url="https://example.org/p.pdf")
    span = EvidenceSpan(span_id="s", work_id="w", edition_id="e", pdf_sha256=ref.pdf_sha256,
                        page=2, bbox_pt=(20, 40, 170, 50), quote="Latency was 5 ms.")
    atom = EvidenceAtom(evidence_id="measurement", evidence_kind="result", source_anchors=[span],
                        exact_statement=span.quote, conditions=["warm cache"], metric="latency",
                        value_and_unit="5 ms", evidence_level="experimental_measurement")
    relation = ScientificRelation(source_id="measurement", target_id="speedup",
                                  relation_kind="DOES_NOT_ESTABLISH", justification_anchors=[span])
    operator = TransferableOperator(operator_id="op", name="Describe the control",
                                    forbidden_inferences=["speedup"], source_editions=[ref])
    dossier = AdjudicatedDossier(
        work={"work_id": "w"}, edition=ref, observed=[atom], transferable_operators=[operator],
        pass_a_model="reader", pass_b_model="reviewer",
    )
    round_trip(ref, span, atom, relation, operator, dossier)
    assert not dossier.scientifically_established and not dossier.hypothesized
    for model, invalid in [
        (ref, {"edition_kind": "unknown"}), (span, {"page": 0}), (span, {"bbox_pt": (0, 1, 2)}),
        (atom, {"evidence_level": "certain"}), (relation, {"relation_kind": "PROVES"}),
    ]:
        with pytest.raises(ValidationError):
            type(model).model_validate(model.model_dump() | invalid)


def test_coverage_and_discovery_do_not_overstate_results():
    manifest = CoverageManifest(items=[
        {"item_id": "figure", "kind": "figure", "status": "independently_checked"},
        {"item_id": "page", "kind": "page", "status": "resolved"},
        {"item_id": "notes", "kind": "file", "required": False, "status": "unresolved"},
    ])
    assert manifest.complete and manifest.missing_required_count == 0
    discovery = DiscoveryBlueprint(
        unresolved_question="Does noise explain the effect?", competing_explanations=["noise", "shift"],
        fixed_controls=["batch size"], falsifies_preferred_hypothesis_possible=True,
        figure_storyboard_panels=[{"title": "Ablation", "status": "PROPOSED_NOT_MEASURED"}],
    )
    round_trip(manifest, discovery)
    with pytest.raises(ValidationError):
        DiscoveryBlueprint(unresolved_question="Why?",
                           figure_storyboard_panels=[{"title": "Ablation", "status": "OBSERVED"}])


def certificate(fingerprint):
    return ReleaseCertificate(candidate_hash=fingerprint.candidate_hash, export_kind="verified",
                              guard_status="PASS", semantic_verified=True, claim_audit_certified=True,
                              blind_eval_run_id="panel-1")


def gate3_scores(revision, proposal_id):
    return {
        "candidate_hash": revision.fingerprint.candidate_hash,
        "project_revision_id": revision.project_revision_id,
        "by_proposal_id": {proposal_id: {"scientific_fidelity_pass": True}},
    }


def test_candidate_identity_canonicalizes_mappings_but_binds_all_seven_components():
    pdf = b"%PDF-1.7\x00"
    inputs = dict(source_manifest={"a": "old", "b": "other"}, patch_ops=["A", "B"],
                  anchors={"source": "s", "destination": "d"}, dependency_closure=["A", "B"],
                  materialized_files={"a": b"new", "b": b"other"}, build_config={"engine": "local"},
                  rendered_pdf=pdf)
    original = compute_candidate_fingerprint(**inputs)
    assert isinstance(original, CandidateFingerprint)
    canonical = dict(inputs)
    canonical.pop("rendered_pdf")
    canonical["rendered_pdf_sha256"] = sha256(pdf).hexdigest()
    canonical["source_manifest"] = {"b": "other", "a": "old"}
    assert compute_candidate_fingerprint(**canonical) == original
    cert = certificate(original)
    round_trip(original, cert)
    assert verify_attestation(cert, original)[0]
    tampered = original.model_copy(update={"rendered_pdf_hash": "0" * 64})
    assert not verify_attestation(cert, tampered)[0]
    with pytest.raises(ValueError, match="mismatch"):
        compute_candidate_fingerprint(**inputs, rendered_pdf_sha256="0" * 64)
    for key, value in [
        ("source_manifest", {"a": "altered", "b": "other"}),
        ("patch_ops", ["B", "A"]), ("patch_ops", ["A"]),
        ("anchors", {"source": "s", "destination": "elsewhere"}), ("dependency_closure", ["A"]),
        ("materialized_files", {"a": b"new\n", "b": b"other"}), ("build_config", {"engine": "other"}),
        ("rendered_pdf", pdf + b"x"), ("rendered_pdf", None),
    ]:
        changed = compute_candidate_fingerprint(**(inputs | {key: value}))
        ok, reason = verify_attestation(cert, changed)
        assert changed.candidate_hash != original.candidate_hash and not ok and reason, key
    for invalid in [
        {"export_kind": "draft"}, {"semantic_verified": False}, {"guard_status": "BLOCK"},
        {"claim_audit_certified": False}, {"invalidated_reason": "withdrawn"},
        {"gate3_fail_count": 1}, {"gate3_stale_count": 1},
    ]:
        assert not verify_attestation(cert.model_copy(update=invalid), original)[0], invalid


def test_dual_anchor_feasibility_and_branch_isolation():
    coordinator = BranchCoordinator(original={"edits": []}, epsilon=0.1, delta=0.05)
    coordinator.fork("unfinished")
    staged = {"edits": ["remove"]}
    coordinator.stage("unfinished", staged)
    staged["edits"].append("external")
    assert coordinator.branch("unfinished") == {"edits": ["remove"]}

    def improve(a, b):
        return dict.fromkeys(AXES, 0.2)

    def feasible(a, b):
        return True

    assert not coordinator.promote("unfinished", feasible=feasible, lcb=improve).accepted
    coordinator.fork("safe")
    coordinator.stage("safe", {"edits": ["first"]}, complete=True)
    assert coordinator.promote("safe", feasible=feasible, lcb=improve).accepted
    coordinator.rollback("unfinished")
    assert coordinator.best == {"edits": ["first"]} and coordinator.original == {"edits": []}
    coordinator.fork("drift")
    coordinator.stage("drift", {"edits": ["first", "second"]}, complete=True)
    for denied in ([], ["first"]):
        decision = coordinator.promote("drift", feasible=lambda a, b: a["edits"] != denied, lcb=improve)
        assert not decision.accepted and coordinator.best == {"edits": ["first"]}
    assert coordinator.select_original() == coordinator.original == coordinator.best


def test_noninferiority_strict_improvement_and_adaptive_stopping():
    assert tuple(AXES) == ("U", "T", "B", "R", "V", "L")
    coordinator = BranchCoordinator(original=0, epsilon=0.1, delta=0.05, saturation_limit=2)
    coordinator.fork("candidate")
    coordinator.stage("candidate", 1, complete=True)

    def attempt(values, closure=False):
        return coordinator.promote("candidate", feasible=lambda a, b: True, lcb=lambda a, b: values,
                                   verified_defect_closure=closure)

    def stop(defects=1, **kwargs):
        return coordinator.evaluate_stop(unresolved_critical_defects=defects, **kwargs)

    assert not stop().stop
    assert stop(0).stop and stop(author_input_required=True).stop and stop(negative_improvement=True).stop
    boundary = dict.fromkeys(AXES, 0.05)
    assert not attempt(boundary).accepted
    assert not attempt(boundary).accepted
    assert stop().stop and stop().reason == "saturation"
    assert not attempt(boundary | {"U": 0.6, "L": -0.1001}, closure=True).accepted
    assert not attempt({"U": 1.0}).accepted
    assert not attempt(boundary | {"V": float("nan")}).accepted
    assert attempt(boundary | {"L": -0.1}, closure=True).accepted


def test_stale_quality_evaluation_cannot_promote_a_replaced_candidate():
    coordinator = BranchCoordinator(original="v0")
    coordinator.fork("draft")
    coordinator.stage("draft", "evaluated", complete=True)

    def evaluate(anchor, candidate):
        coordinator.stage("draft", "unseen", complete=True)
        return dict.fromkeys(AXES, 1.0)

    decision = coordinator.promote("draft", feasible=lambda *_: True, lcb=evaluate)
    assert not decision.accepted and decision.reason == "stale_evaluation"
    assert coordinator.best == "v0" and coordinator.branch("draft") == "unseen"


class Judgment(BaseModel):
    score: int


def test_independent_judgments_neither_read_nor_poison_normal_cache(tmp_path, monkeypatch):
    generate = AsyncMock(side_effect=[Reply(json.dumps({"score": n})) for n in range(4)])
    monkeypatch.setattr(OpenAICompatProvider, "_generate", generate)
    gateway, provider = ProviderGateway(tmp_path), OpenAICompatProvider("judge")
    gateway.set_consent(provider, True)

    def score(**kwargs):
        return gateway.run(provider, task="rating", schema=Judgment, prompt="Compare X with Y", **kwargs).score

    assert score() == score() == 0
    assert score(bypass_cache=True) == 1
    assert score(evaluation_run_id="same") == 2
    assert score(evaluation_run_id="same") == 3
    assert score() == 0 and generate.await_count == 4


@pytest.mark.parametrize("task", ["isolated_per_edit_score_h1", "stage6_semantic_audit", "stage4c_diagnosis_peer_review"])
def test_independent_pipeline_reviews_automatically_record_fresh_runs(tmp_path, monkeypatch, task):
    generate = AsyncMock(side_effect=[Reply('{"score":1}'), Reply('{"score":2}')])
    monkeypatch.setattr(OpenAICompatProvider, "_generate", generate)
    gateway, provider = ProviderGateway(tmp_path), OpenAICompatProvider("judge")
    gateway.set_consent(provider, True)
    assert [gateway.run(provider, task=task, schema=Judgment, prompt="Review.").score for _ in range(2)] == [1, 2]
    first, second = gateway.runs()
    assert first.evaluation_run_id and second.evaluation_run_id and first.evaluation_run_id != second.evaluation_run_id


@pytest.mark.parametrize(("event", "visible"), [
    ("pre_reveal", {"context"}), ("post_reveal", {"context", "reveal"}),
    ("held_out_transfer", {"scenario"}), ("boundary_retention", set()),
    ("unaided_lunch_retelling", set()), ("counterfactual_discrimination", {"scenario"}),
])
@pytest.mark.parametrize(("provenance", "channel"), [
    ("human", "human_blind_study"), ("model_simulation", "model_simulation"),
])
def test_event_probe_exposes_only_authorized_material(tmp_path, event, visible, provenance, channel):
    materials = {"context": "CTX_PRIVATE", "reveal": "ANSWER_PRIVATE", "scenario": "TRANSFER_PRIVATE"}
    probe = build_event_reader_probe(event, provenance=provenance, out_dir=tmp_path, **materials)
    trial = Path(probe["trial_dir"])
    try:
        assert probe["provenance"] == provenance and probe["evidence_channel"] == channel
        assert probe["event"] == event and probe["evaluation_run_id"]
        assert trial.name == "trial_" + probe["trial_id"]
        assert list(trial.parent.iterdir()) == [trial] and not trial.is_relative_to(tmp_path)
        assert list(trial.iterdir()) == [trial / "probe.txt"]
        prompt = (trial / "probe.txt").read_text(encoding="utf-8")
        assert prompt.strip() == probe["prompt"].strip()
        assert {k for k, v in materials.items() if v in prompt} == visible
    finally:
        cleanup_blind_trial(trial)


def test_swapped_trials_have_distinct_physical_roots_and_pair_only_within_run(tmp_path, request):
    keys, rows = [], []
    for winners in [("X", "Y"), ("Y", "X")]:
        package = BlindEvaluator.bidirectional_package("Alpha.", "Beta.", tmp_path)
        forward, swapped = Path(package["forward_dir"]), Path(package["swapped_dir"])
        for trial in (forward, swapped):
            request.addfinalizer(partial(cleanup_blind_trial, trial))
        key_path = Path(package["key_path"])
        assert key_path.is_file() and forward.parent != swapped.parent
        for trial, expected in [(forward, "Alpha."), (swapped, "Beta.")]:
            assert list(trial.parent.iterdir()) == [trial]
            assert not key_path.is_relative_to(trial.parent) and not trial.is_relative_to(tmp_path)
            assert {p.name for p in trial.iterdir()} == {"Manuscript_X.tex", "Manuscript_Y.tex"}
            assert (trial / "Manuscript_X.tex").read_text(encoding="utf-8").strip() == expected
        key = json.loads(key_path.read_text(encoding="utf-8"))
        keys.append(key)
        assert key["trial_ids"] == {"forward": forward.name.removeprefix("trial_"),
                                    "swapped": swapped.name.removeprefix("trial_")}
        rows.extend(
            dict(model_family="family", role_id="reader", direction=direction, x_factual_pass=True,
                 y_factual_pass=True, overall_winner=winner, trial_id=key["trial_ids"][direction],
                 evaluation_run_id=key["evaluation_run_id"])
            for direction, winner in zip(("forward", "swapped"), winners)
        )
    assert keys[0]["evaluation_run_id"] != keys[1]["evaluation_run_id"]
    assert len({r["trial_id"] for r in rows}) == 4
    for i, key in enumerate(keys):
        mixed = [rows[j] for j in (0, 3, 2, 1)] + [rows[2 * i]]
        report = BlindEvaluator.score_bidirectional(key, mixed, require_registered_ids=True)
        assert report["total_blind_judgments"] == 2 and report["total_bidirectional_pairs"] == 1
        assert {j["trial_id"] for j in report["individual_judgments"]} == set(key["trial_ids"].values())
        assert report["bidirectional_counts"]["original_consistent_win"] == 1 - i
        assert report["bidirectional_counts"]["revised_consistent_win"] == i
        rejected = [row["reason"] for row in report["rejected_ballots"]]
        assert len(rejected) == 3 and sum("evaluation_run_id" in reason for reason in rejected) == 2
        assert rejected[-1].startswith("duplicate judgment")


def test_masked_probe_has_no_full_text_or_private_key_in_its_trial_root(tmp_path):
    nodes = [
        {"type": "abstract", "id": "intro", "text": "We study overlap."},
        {"type": "equation", "id": "answer", "text": "HIDDEN_EQUATION"},
    ]
    bundle = BlindEvaluator.probe("Study", nodes, target_node_id="answer", out_dir=tmp_path)
    trials = {name: Path(path) for name, path in bundle.trial_dirs.items()}
    try:
        assert trials.keys() == bundle.probes.keys()
        assert len({trial.parent for trial in trials.values()}) == len(trials)
        assert bundle.private_key["hidden_target_text"] == "HIDDEN_EQUATION"
        for name, trial in trials.items():
            assert trial.name.startswith("trial_") and not trial.is_relative_to(tmp_path)
            assert list(trial.parent.iterdir()) == [trial]
            assert list(trial.iterdir()) == [trial / name]
            content = (trial / name).read_text(encoding="utf-8")
            assert content == bundle.probes[name]
            if name == "P04_formula_mask.txt":
                assert "HIDDEN_EQUATION" not in content
            elif name == "P05_lunch_retell.txt":
                assert "HIDDEN_EQUATION" in content
    finally:
        for trial in trials.values():
            cleanup_blind_trial(trial)


def block(operation, *sources, **kwargs):
    return OutputBlock(operation=operation, source_atom_ids=[n.id for n in sources], **kwargs)


def authorize(operations, sources, destinations=()):
    return dict(allowed_operations=operations, source_atom_ids=[n.id for n in sources],
                destination_anchor_ids=[n.id for n in destinations])


def rejected(result, code):
    assert not result.success and not result.patch_set.ops and not result.alignment_edges
    assert any(e.code == code and e.message for e in result.errors), result.errors


def revised_text(result, edge):
    data = result.merged[edge.revised_file_id].decode()
    return data[edge.revised_char_start:edge.revised_char_end]


def test_gate_one_requires_separate_trusted_grants_for_source_operation_and_destination(tmp_path):
    _, state, originals = project(tmp_path, "Intro.\n\nMethods.\n\nAppendix B.")
    intro, methods, appendix = state.nodes
    move = block("MOVE_EXACT", appendix, destination_anchor=intro.anchor)
    plan = ExpositionPlan(blocks=[move])
    for scope, error in [
        (None, "unauthorized_operation"),
        (authorize(["REPHRASE"], [appendix], [intro]), "unauthorized_operation"),
        (authorize(["MOVE_EXACT"], [intro], [intro]), "unauthorized_source"),
        (authorize(["MOVE_EXACT"], [appendix], [methods]), "unauthorized_destination"),
    ]:
        result = compile_exposition_plan(state, originals, plan, approved_scope=scope)
        rejected(result, error)
        assert result.errors[0].block_id == move.block_id
    # Giving a plan-local name to a span outside the approved paragraph cannot authorize it.
    forged = ExpositionPlan(source_atoms={"intro": appendix.anchor}, blocks=[
        OutputBlock(operation="REPHRASE", source_atom_ids=["intro"], generated_prose="Gone.")])
    scope = authorize(["REPHRASE"], [intro])
    rejected(compile_exposition_plan(state, originals, forged, approved_scope=scope), "unauthorized_source")


@pytest.mark.parametrize("island", [
    r"\begin{align}a &= b\end{align}", r"Cost is $n^2$.", r"See \(x\).",
    r"\begin{theorem}Only here.\end{theorem}", r"See \label{a}.", r"See \ref{a}.",
    r"See \cite{a}.", r"\newcommand{\foo}{bar}", r"\begin{figure}foo\end{figure}",
    r"\begin{table}foo\end{table}", r"\begin{verbatim}foo\end{verbatim}", r"\iftrue Muted.\fi",
])
def test_protected_islands_reject_mutation_and_allow_adjacent_edit(tmp_path, island):
    _, state, originals = project(tmp_path, f"Before.\n\n{island}\n\nTail.")
    head, *protected, tail = state.nodes
    assert "".join(n.text for n in protected) == island
    scope = authorize(["REPHRASE"], state.nodes)
    edit = block("REPHRASE", head, generated_prose="Opening.")
    for span in protected:
        unsafe = ExpositionPlan(blocks=[edit, block("REPHRASE", span, generated_prose="Replaced.")])
        rejected(compile_exposition_plan(state, originals, unsafe, approved_scope=scope), "protected_island")
    safe = ExpositionPlan(blocks=[
        edit, *(block("RETAIN_PROTECTED_SOURCE", span) for span in protected), block("KEEP", tail),
    ])
    result = compile_exposition_plan(state, originals, safe, approved_scope=scope)
    assert result.success, result.errors
    assert result.merged[head.anchor.source_file_id] == f"Opening.\n\n{island}\n\nTail.".encode()
    assert [revised_text(result, e) for e in result.alignment_edges] == ["Opening.", *(n.text for n in protected), "Tail."]
    assert apply_reverse(result.merged, result.patch_set.reverse_ops) == originals


def test_atomic_rejection_for_overlap_and_macro_scope_crossing(tmp_path):
    _, state, originals = project(tmp_path, "Before.\n\n\\newcommand{\\name}{Ada}\n\nAfter.")
    head, _, tail = state.nodes
    scope = authorize(["MOVE_EXACT", "REPHRASE"], [head, tail], [head])
    move = block("MOVE_EXACT", tail, destination_anchor=head.anchor)
    edits = [block("REPHRASE", head, generated_prose=text) for text in ("A.", "B.")]
    for blocks, code in [([move], "macro_boundary"), (edits, "patch_conflict")]:
        plan = ExpositionPlan(blocks=blocks)
        rejected(compile_exposition_plan(state, originals, plan, approved_scope=scope), code)


def test_subspan_authorization_cannot_overwrite_inline_math_or_expand_to_whole_node(tmp_path):
    svc, state, originals = project(tmp_path, r"Observe $x+y$ here.")
    node, = state.nodes
    word, math = svc.make_anchors_batch(state.project.id, [(node.id, 0, 7), (node.id, 9, 12)])
    scope = {"allowed_operations": ["REPHRASE"], "source_anchors": [word]}
    edit = OutputBlock(operation="REPHRASE", source_atom_ids=["word"], generated_prose="Consider")
    plan = ExpositionPlan(source_atoms={"word": word, "math": math}, blocks=[edit])
    ok = compile_exposition_plan(state, originals, plan, approved_scope=scope)
    assert ok.success and ok.merged[word.source_file_id] == b"Consider $x+y$ here."
    edit.source_atom_ids = [node.id]
    rejected(compile_exposition_plan(state, originals, plan, approved_scope=scope), "unauthorized_source")
    edit.source_atom_ids = ["math"]
    broad = authorize(["REPHRASE"], [node])
    rejected(compile_exposition_plan(state, originals, plan, approved_scope=broad), "protected_island")


def test_shared_input_needs_every_occurrence_to_be_approved_and_editable(tmp_path):
    (tmp_path / "body.tex").write_bytes(b"Body.")
    _, state, originals = project(tmp_path, "\\input{body}\n\n\\input{body}")
    first, second = [n for n in state.nodes if n.text == "Body."]
    fid = first.anchor.source_file_id
    assert fid == second.anchor.source_file_id and first.anchor.occurrence_id != second.anchor.occurrence_id
    plan = ExpositionPlan(blocks=[block("REPHRASE", first, generated_prose="Body revised.")])
    scope = authorize(["REPHRASE"], [first, second])
    scope["occurrence_ids"] = [first.anchor.occurrence_id]
    rejected(compile_exposition_plan(state, originals, plan, approved_scope=scope), "shared_source")
    scope["occurrence_ids"].append(second.anchor.occurrence_id)
    partial = scope | {"source_atom_ids": [first.id]}
    rejected(compile_exposition_plan(state, originals, plan, approved_scope=partial), "shared_source")
    result = compile_exposition_plan(state, originals, plan, approved_scope=scope)
    assert result.success and result.merged[fid] == b"Body revised."
    assert len(result.patch_set.ops) == 1 and apply_reverse(result.merged, result.patch_set.reverse_ops) == originals


def test_one_protected_include_context_prevents_the_shared_edit(tmp_path):
    (tmp_path / "body.tex").write_bytes(b"Body.")
    _, state, originals = project(tmp_path, r"\input{body}" + "\n\n" + r"\begin{theorem}\input{body}\end{theorem}")
    first, second = [n for n in state.nodes if n.text == "Body."]
    assert not first.read_only and not second.read_only
    plan = ExpositionPlan(blocks=[block("REPHRASE", first, generated_prose="Changed.")])
    scope = authorize(["REPHRASE"], [first, second])
    scope["occurrence_ids"] = [first.anchor.occurrence_id, second.anchor.occurrence_id]
    rejected(compile_exposition_plan(state, originals, plan, approved_scope=scope), "protected_island")


def test_moving_a_consumer_before_its_required_context_rejects_the_whole_plan(tmp_path):
    _, state, originals = project(tmp_path, "Definition.\n\nAn example uses the definition.")
    definition, example = state.nodes
    move = block("MOVE_EXACT", example, destination_anchor=definition.anchor, required_context_ids=[definition.id])
    plan = ExpositionPlan(blocks=[block("KEEP", definition), move])
    scope = authorize(["MOVE_EXACT"], [example], [definition])
    rejected(compile_exposition_plan(state, originals, plan, approved_scope=scope), "missing_context")


def test_split_and_merge_keep_granular_provenance_at_shifted_coordinates(tmp_path):
    svc, state, originals = project(tmp_path, "Café. 中文。\r\n\r\nRed.\r\n\r\nBlue.", "paper.md")
    first, red, blue = state.nodes
    split = block("SPLIT_AT_SAFE_BOUNDARY", first, generated_prose="Café.\n\n中文。", claim_ids=["a", "b"])
    merge = block("MERGE_WITH_PROVENANCE", red, blue, evidence_ids=["m"])
    section = SectionPlan(blocks=[split, merge])
    plan = ExpositionPlan(sections=[section])
    round_trip(split, section, plan)
    scope = authorize([split.operation, merge.operation], state.nodes)
    result = compile_exposition_plan(state, originals, plan, approved_scope=scope)
    assert result.success, result.errors
    assert compile_exposition_plan(state, originals, plan, approved_scope=scope) == result
    a, b, merged = result.alignment_edges
    assert all(isinstance(e, AlignmentEdge) for e in (a, b, merged))
    round_trip(a, b, merged)
    assert [revised_text(result, e) for e in (a, b, merged)] == ["Café.", "中文。", "Red. Blue."]
    assert a.claim_ids == b.claim_ids == ["a", "b"] and merged.evidence_ids == ["m"]
    for edge in (a, b):
        source, = edge.source_anchors
        assert originals[source.source_file_id][source.byte_start:source.byte_end] == revised_text(result, edge).encode()
    assert merged.source_anchors == [red.anchor, blue.anchor]
    assert apply_reverse(result.merged, result.patch_set.reverse_ops) == originals
    pid = state.project.id
    svc.add_claims(pid, [Claim(id=key, text=node.text, anchors=[node.anchor])
                         for key, node in zip(("first", "red", "blue"), state.nodes)])
    svc.add_proposals(pid, [Proposal(id=plan.plan_id, status="accept", suggested_ops=result.patch_set.ops)])
    audit = materialize_and_reingest(svc, pid, expected_plan=result).claim_audit
    assert {row.claim_id: row.disposition for row in audit.original_claim_dispositions} == {
        "first": "SPLIT", "red": "MERGED", "blue": "MERGED",
    }
    assert audit.certified
    split.generated_prose = "Café.\n中文。"
    rejected(compile_exposition_plan(state, originals, plan, approved_scope=scope), "invalid_block")


@pytest.mark.parametrize("name", ["main.tex", "paper.md"])
def test_compiled_move_reingests_new_order_with_exact_revised_anchors_and_inverse(tmp_path, name):
    svc, state, originals = project(tmp_path, "Café.\r\n\r\nMiddle.\r\n\r\n总结。\r\n", name)
    pid = state.project.id
    first, middle, last = state.nodes
    move = block("MOVE_EXACT", last, destination_anchor=first.anchor, claim_ids=["closing"])
    plan = ExpositionPlan(blocks=[move, block("KEEP", first), block("KEEP", middle)])
    scope = authorize(["MOVE_EXACT"], [last], [first])
    compiled = compile_exposition_plan(state, originals, plan, approved_scope=scope)
    assert compiled.success, compiled.errors
    assert [revised_text(compiled, e) for e in compiled.alignment_edges] == ["总结。", "Café.", "Middle."]
    assert [op.op for op in compiled.patch_set.ops] == ["insert", "delete"]
    assert apply_reverse(compiled.merged, compiled.patch_set.reverse_ops) == originals
    svc.add_claims(pid, [Claim(id="closing", text=last.text, anchors=[last.anchor], verified=True)])
    persisted = svc.add_proposals(pid, [Proposal(id=plan.plan_id, status="accept", claim_ids=["closing"],
                                                 suggested_ops=compiled.patch_set.ops)])
    revision = materialize_and_reingest(svc, pid, expected_plan=compiled)
    assert revision.alignment_edges == compiled.alignment_edges
    assert not any(c.code == "plan_mismatch" for c in revision.validation.checks)
    assert revision.reverse_verified and revision.merged == compiled.merged
    assert apply_reverse(revision.merged, revision.reverse_ops) == originals
    assert [n.text for n in revision.nodes] == ["总结。", "Café.", "Middle."]
    for n in revision.nodes:
        a = n.anchor
        raw = revision.merged[a.source_file_id]
        assert raw[a.byte_start:a.byte_end] == n.text.encode() and a.source_sha256 == sha256(raw).hexdigest()
    moved, = revision.claim_audit.original_claim_dispositions
    assert moved.claim_id == "closing" and moved.disposition == "RELOCATED" and moved.revised_anchors
    assert svc.get_state(pid) == persisted
    assert (tmp_path / name).read_bytes() == originals[first.anchor.source_file_id]
    svc.decide_proposal(pid, plan.plan_id, "reject")
    missing = materialize_and_reingest(svc, pid, expected_plan=compiled)
    assert missing.merged == originals and missing.validation.status == "BLOCK"
    assert "plan_mismatch" in {c.code for c in missing.validation.checks}


def test_contextual_guard_checks_reordered_prerequisites(tmp_path):
    text = "Assume the noise is bounded.\n\nUnder the assumption above, the bound holds.\n\nAssume independence."
    svc, state, _ = project(tmp_path, text)
    pid = state.project.id
    _, dependent, other = state.nodes
    svc.add_proposals(pid, [Proposal(kind="move", move_position="after", status="accept", suggested_ops=[
        PatchOp(op="delete", anchor=dependent.anchor, target_anchor=other.anchor),
    ])])
    revision = svc.materialize_and_reingest(pid)
    assert [n.text for n in revision.nodes][-2:] == [other.text, dependent.text]
    assert revision.validation.status == "BLOCK"
    assert "contextual_relocation" in {c.code for c in revision.validation.checks if c.status == "BLOCK"}
    refused = svc.export_project(pid, tmp_path / "unsafe", export_kind="verified",
                                 release_certificate=certificate(revision.fingerprint))
    assert not refused.success and not (tmp_path / "unsafe").exists()


def test_expected_move_must_land_at_the_requested_destination(tmp_path):
    svc, state, _ = project(tmp_path, "Alpha.\n\nBeta.\n\nGamma.", "paper.md")
    pid = state.project.id
    first, second, last = state.nodes
    svc.add_proposals(pid, [Proposal(kind="move", status="accept", suggested_ops=[
        PatchOp(op="delete", anchor=last.anchor),
        PatchOp(op="insert", anchor=second.anchor, new_text=last.text + "\n\n"),
    ])])
    planned = ExpositionPlan(blocks=[block("MOVE_EXACT", last, destination_anchor=first.anchor)])
    revision = materialize_and_reingest(svc, pid, expected_plan=planned)
    assert [n.text for n in revision.nodes] == ["Alpha.", "Gamma.", "Beta."]
    assert "plan_mismatch" in {c.code for c in revision.validation.checks if c.status == "BLOCK"}
    planned.blocks[0].destination_anchor = second.anchor
    matching = materialize_and_reingest(svc, pid, expected_plan=planned)
    assert matching.validation.status != "BLOCK"


def test_preview_reparses_the_project_snapshot_not_modified_external_inputs(tmp_path):
    child = tmp_path / "section.tex"
    child.write_bytes(b"Initial text.")
    svc, state, originals = project(tmp_path, "Opening.\n\n\\input{section}\n\nClosing.")
    pid = state.project.id
    passage = next(n for n in state.nodes if n.text == "Initial text.")
    svc.add_proposals(pid, [Proposal(status="pending", suggested_ops=[
        PatchOp(op="replace", anchor=passage.anchor, new_text="First part.\n\nSecond part."),
    ])])
    child.write_bytes(b"External edit.")
    baseline = materialize_and_reingest(svc, pid)
    preview = materialize_and_reingest(svc, pid, mode="preview")
    assert baseline.merged == originals and baseline.fingerprint != preview.fingerprint
    assert [n.text for n in preview.nodes if n.type == "paragraph"] == [
        "Opening.", "First part.", "Second part.", "Closing.",
    ]
    assert apply_reverse(preview.merged, preview.reverse_ops) == originals
    assert child.read_bytes() == b"External edit."


def test_identical_rendered_bytes_do_not_hide_a_changed_accepted_subset(tmp_path):
    svc, state, originals = project(tmp_path, "Already correct.", "paper.md")
    pid, node = state.project.id, state.nodes[0]
    baseline = materialize_and_reingest(svc, pid)
    svc.add_proposals(pid, [Proposal(status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=node.anchor, new_text=node.text),
    ])])
    revision = materialize_and_reingest(svc, pid)
    assert revision.merged == originals == baseline.merged
    assert revision.fingerprint.materialized_files_hash == baseline.fingerprint.materialized_files_hash
    assert revision.fingerprint.patch_ops_hash != baseline.fingerprint.patch_ops_hash
    assert not verify_attestation(certificate(baseline.fingerprint), revision.fingerprint)[0]


def test_claim_audit_and_guard_flag_new_assertions_even_with_matching_certificate(tmp_path):
    svc, state, _ = project(tmp_path, "Opening.", "paper.md")
    pid = state.project.id
    svc.add_proposals(pid, [Proposal(status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=state.nodes[0].anchor, new_text="Our scheme improves accuracy."),
    ])])
    revision = svc.materialize_and_reingest(pid)
    audit = revision.claim_audit
    assert revision.validation.status == "WARN"
    assert any(c.details.get("semantic_status") == "HOLD" for c in revision.validation.checks)
    assert isinstance(audit, BidirectionalClaimAudit)
    assert not audit.certified and audit.unsupported_addition_count > 0
    assert any(row.disposition == "UNSUPPORTED_ADDITION" for row in audit.revised_assertion_support)
    unresolved = ClaimDisposition(claim_id="old", disposition="UNVERIFIABLE")
    untrusted = BidirectionalClaimAudit(original_claim_dispositions=[unresolved], certified=True)
    round_trip(audit, unresolved, untrusted)
    assert not untrusted.certified and untrusted.unresolved_count == 1
    output = tmp_path / "invalid"
    export = svc.export_project(pid, output, export_kind="verified", release_certificate=certificate(revision.fingerprint))
    assert not export.success and not output.exists()


def test_revised_pdf_bytes_are_bound_to_the_materialized_candidate(tmp_path, monkeypatch):
    svc, state, _ = project(tmp_path, "Original.")
    pid = state.project.id
    svc.add_proposals(pid, [Proposal(id="edit", status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=state.nodes[0].anchor, new_text="Edited."),
    ])])
    pdf = make_valid_pdf("First render")

    def compile_pdf(files, paths, entrypoint, dest, **kwargs):
        assert files[state.files[0].id] == b"Edited."
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(pdf)
        return "compiled", ""

    monkeypatch.setattr("paperstudio.v8.materialize.compile_latex_to_pdf", compile_pdf)
    first = materialize_and_reingest(svc, pid, compile_pdf=True)
    assert first.compiled_pdf_sha256 == first.fingerprint.rendered_pdf_hash == sha256(pdf).hexdigest()
    assessment = svc.assess_candidate(pid, compile_pdf=True, gate3_report=gate3_scores(first, "edit"))
    first_cert = issue_release_certificate(assessment, first)
    pdf = make_valid_pdf("Second render")
    second = materialize_and_reingest(svc, pid, compile_pdf=True)
    assert second.compiled_pdf_sha256 == sha256(pdf).hexdigest()
    assert verify_attestation(first_cert, second.fingerprint) == (False, "candidate_hash_mismatch")
    refused = svc.export_project(pid, tmp_path / "stale", compile_tex=True, export_kind="verified",
                                 release_certificate=first_cert, gate3_report=gate3_scores(first, "edit"))
    assert not refused.success and refused.validation.status == "BLOCK" and not (tmp_path / "stale").exists()
    assert any("missing_or_stale_reviewed_pdf" in c.message for c in refused.validation.checks)
    cert = svc.certify_release(pid, second.fingerprint.candidate_hash, compile_pdf=True,
                               gate3_report=gate3_scores(second, "edit"))
    released = svc.export_project(pid, tmp_path / "verified", compile_tex=True, export_kind="verified",
                                  release_certificate=cert)
    assert released.success and released.compiled_pdf_sha256 == second.compiled_pdf_sha256
    assert Path(released.compiled_pdf_path).read_bytes() == pdf


def test_verified_export_requires_current_clearance_and_fresh_gate_three(tmp_path):
    svc, state, originals = project(tmp_path, "First.\r\n\r\nSecond.", "paper.md")
    pid = state.project.id
    first, second = state.nodes
    svc.add_proposals(pid, [Proposal(id="swap", kind="move", status="accept", suggested_ops=[
        PatchOp(op="delete", anchor=second.anchor),
        PatchOp(op="insert", anchor=first.anchor, new_text=second.text + "\n\n"),
    ])])
    revision = svc.materialize_and_reingest(pid)
    assert revision.validation.status != "BLOCK" and revision.claim_audit.certified
    digest = revision.fingerprint.candidate_hash
    with pytest.raises(ValueError, match="gate3_unscored"):
        svc.certify_release(pid, digest)
    missing = svc.export_project(pid, tmp_path / "missing", export_kind="verified")
    assert not missing.success and missing.validation.status == "BLOCK" and not (tmp_path / "missing").exists()
    assert any("missing_release_certificate" in c.message for c in missing.validation.checks)
    auto = svc.export_project(pid, tmp_path / "auto", export_mode="private_audit")
    cert = svc.certify_release(pid, digest, gate3_report=gate3_scores(revision, "swap"))
    for name, supplied, row, reason in [
        ("legacy", certificate(revision.fingerprint), None, "project_revision_mismatch"),
        ("failed", cert, {"scientific_fidelity_pass": False}, "gate3_failed"),
        ("stale", cert, {"scientific_fidelity_pass": True, "stale": True}, "gate3_stale"),
        ("uncertified", cert.model_copy(update={"claim_audit_certified": False}), None, "claim_audit_uncertified"),
    ]:
        path = tmp_path / name
        report = {"candidate_hash": cert.candidate_hash, "by_proposal_id": {"swap": row}} if row else None
        result = svc.export_project(pid, path, export_kind="verified", release_certificate=supplied, gate3_report=report)
        assert not result.success and result.validation.status == "BLOCK" and not path.exists(), name
        assert any(reason in c.message for c in result.validation.checks), name
    for mode, result, expected in [
        ("auto", auto, "draft"),
        ("verified", svc.export_project(pid, tmp_path / "verified", export_mode="private_audit", export_kind="verified", release_certificate=cert),
         "verified"),
        ("draft", svc.export_project(pid, tmp_path / "draft", export_mode="private_audit", export_kind="draft", release_certificate=cert), "draft"),
        ("auto-certified", svc.export_project(pid, tmp_path / "auto-certified", export_mode="private_audit"), "verified"),
    ]:
        path = tmp_path / mode
        assert result.success and result.export_kind == expected and result.candidate_hash == cert.candidate_hash
        manifest = json.loads((path / "release_manifest.json").read_text(encoding="utf-8"))
        assert manifest["candidate_hash"] == cert.candidate_hash and manifest["export_kind"] == expected
        assert manifest["unverified_draft"] == (expected == "draft")
        assert (path / "UNVERIFIED_DRAFT_WARNING.txt").is_file() == (expected == "draft")
        assert (path / "paper.md").read_bytes() == revision.merged[first.anchor.source_file_id]
        assert svc.restore_export(path, tmp_path / f"restore-{mode}") == originals
    svc.decide_proposal(pid, "swap", "reject")
    stale = svc.export_project(pid, tmp_path / "changed", export_kind="verified", release_certificate=cert)
    assert not stale.success and not (tmp_path / "changed").exists()


def test_clean_supplied_gate_three_vote_cannot_hide_a_persisted_failure(tmp_path):
    svc, state, _ = project(tmp_path, "Opening.")
    pid = state.project.id
    svc.add_proposals(pid, [Proposal(id="edit", status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=state.nodes[0].anchor, new_text="Preface."),
    ])])
    revision = svc.materialize_and_reingest(pid)
    assert revision.validation.status == "PASS" and revision.claim_audit.certified
    path = Path(state.project.project_dir) / "artifacts" / "analysis" / "per_edit_scores.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"by_proposal_id": {"edit": {"scientific_fidelity_pass": False}}}), encoding="utf-8")
    report = {"by_proposal_id": {"edit": {"scientific_fidelity_pass": True}}}
    result = svc.export_project(pid, tmp_path / "refused", export_kind="verified",
                                release_certificate=certificate(revision.fingerprint), gate3_report=report)
    assert not result.success and not (tmp_path / "refused").exists()


def test_multiple_insertions_share_one_patch_but_retain_semantic_edges(tmp_path):
    _, state, originals = project(tmp_path, "Intro.\n\nResult.")
    intro, result = state.nodes
    preview = block("PREVIEW_EXISTING_RESULT", result, destination_anchor=intro.anchor,
                    generated_prose="Result.", evidence_ids=["e"])
    bridge = block("INSERT_VERIFIED_BRIDGE", destination_anchor=intro.anchor,
                   generated_prose="Here is the argument.", claim_ids=["c"], required_context_ids=[preview.block_id])
    plan = ExpositionPlan(blocks=[preview, bridge])
    scope = authorize([preview.operation, bridge.operation], [result], [intro])
    compiled = compile_exposition_plan(state, originals, plan, approved_scope=scope)
    assert compiled.success, compiled.errors
    assert len(compiled.patch_set.ops) == 1
    assert [revised_text(compiled, e) for e in compiled.alignment_edges] == ["Result.", "Here is the argument."]
    assert compiled.merged[intro.anchor.source_file_id] == b"Result.\n\nHere is the argument.\n\nIntro.\n\nResult."
    assert apply_reverse(compiled.merged, compiled.patch_set.reverse_ops) == originals
    bridge.claim_ids.clear()
    rejected(compile_exposition_plan(state, originals, plan, approved_scope=scope), "invalid_block")


def test_reopened_service_reuses_the_reviewed_pdf_and_never_mixes_it_into_a_new_draft(tmp_path, monkeypatch):
    svc, state, _ = project(tmp_path, "Opening.")
    pid, first = state.project.id, state.nodes[0]
    builds = []

    def compile_once(files, paths, entry, dest, **kwargs):
        builds.append(files[first.anchor.source_file_id])
        dest.write_bytes(make_valid_pdf(builds[-1].decode("utf-8", errors="ignore") + str(len(builds))))
        return "compiled", ""

    monkeypatch.setattr("paperstudio.v8.materialize.compile_latex_to_pdf", compile_once)
    reviewed = svc.materialize_and_reingest(pid, compile_pdf=True)
    cert = svc.certify_release(pid, reviewed.fingerprint.candidate_hash, compile_pdf=True)
    reopened = PaperStudioService()
    reopened.load_project(state.project.project_dir)
    output = reopened.export_project(pid, tmp_path / "reviewed", compile_tex=True,
                                     export_kind="verified", release_certificate=cert)
    assert output.success and builds == [b"Opening."]
    assert Path(output.compiled_pdf_path).read_bytes() == reviewed.compiled_pdf
    reopened.add_proposals(pid, [Proposal(status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=first.anchor, new_text="Changed."),
    ])])
    draft = reopened.export_project(pid, tmp_path / "draft", compile_tex=True, release_certificate=cert)
    assert draft.success and draft.export_kind == "draft"
    assert builds == [b"Opening.", b"Changed."]
    assert Path(draft.compiled_pdf_path).read_bytes() == make_valid_pdf("Changed.2")


def test_unseparated_whole_paragraph_relocation_fails_reingestion_guard(tmp_path):
    svc, state, _ = project(tmp_path, "Opening.\n\nTail.", "paper.md")
    first, last = state.nodes
    svc.add_proposals(state.project.id, [Proposal(kind="move", status="accept", suggested_ops=[
        PatchOp(op="delete", anchor=last.anchor, target_anchor=first.anchor),
    ])])
    revision = svc.materialize_and_reingest(state.project.id)
    assert [n.text for n in revision.nodes] == ["Tail.Opening."]
    assert any(c.code == "relocation_boundary" and c.status == "BLOCK" for c in revision.validation.checks)


def test_verbatim_preview_needs_a_retained_source_at_the_aligned_location(tmp_path):
    svc, state, originals = project(tmp_path, "Overview.\n\nCatalysts stabilize intermediates.", "paper.md")
    first, result = state.nodes
    for body, expected in [(result.text, True), ("Catalysts destabilize intermediates.", False)]:
        preview = block("PREVIEW_EXISTING_RESULT", result, destination_anchor=first.anchor,
                        generated_prose=body, evidence_ids=["measurement"])
        plan = ExpositionPlan(blocks=[preview])
        scope = authorize([preview.operation], [result], [first])
        compiled = compile_exposition_plan(state, originals, plan, approved_scope=scope)
        assert compiled.success
        svc.add_proposals(state.project.id, [Proposal(id=plan.plan_id, status="accept",
                                                      suggested_ops=compiled.ops)], replace=True)
        revision = svc.materialize_and_reingest(state.project.id, expected_plan=compiled)
        assert revision.claim_audit.certified is expected
        assert revision.claim_audit.unsupported_addition_count == int(not expected)


def test_cross_file_context_uses_expanded_order_and_plan_binds_release(tmp_path):
    (tmp_path / "later.tex").write_bytes(b"Definition.")
    svc, state, originals = project(tmp_path, "First.\n\n\\input{later}\n\nLast.")
    first, _, definition, last = state.nodes
    rewrite = block("REPHRASE", first, generated_prose="Preface.", required_context_ids=[definition.id])
    scope = authorize(["REPHRASE"], [first])
    plan = ExpositionPlan(blocks=[rewrite])
    result = compile_exposition_plan(state, originals, plan, approved_scope=scope)
    assert result.success
    svc.add_proposals(state.project.id, [Proposal(id=plan.plan_id, status="accept", suggested_ops=result.ops)])
    bad = svc.materialize_and_reingest(state.project.id, expected_plan=result)
    assert any(c.code == "contextual_relocation" and c.status == "BLOCK" for c in bad.validation.checks)
    rewrite.required_context_ids.clear()
    checked = compile_exposition_plan(state, originals, plan, approved_scope=scope)
    good = svc.materialize_and_reingest(state.project.id, expected_plan=checked)
    assert good.validation.status == "PASS" and good.claim_audit.certified
    assert bad.merged == good.merged and bad.fingerprint != good.fingerprint
    with pytest.raises(ValueError, match="contextual_relocation"):
        svc.certify_release(state.project.id, bad.fingerprint.candidate_hash, expected_plan=result,
                            gate3_report=gate3_scores(bad, plan.plan_id))
    cert = svc.certify_release(state.project.id, good.fingerprint.candidate_hash, expected_plan=checked,
                               gate3_report=gate3_scores(good, plan.plan_id))
    unbound = svc.export_project(state.project.id, tmp_path / "unbound", export_kind="verified",
                                  release_certificate=cert)
    assert not unbound.success and unbound.validation.status == "BLOCK" and not (tmp_path / "unbound").exists()
    released = svc.export_project(state.project.id, tmp_path / "released", export_kind="verified",
                                  release_certificate=cert, expected_plan=checked)
    assert released.success and released.candidate_hash == good.fingerprint.candidate_hash


def test_plan_comparison_rejects_changed_keep_and_missing_merge(tmp_path):
    svc, state, _ = project(tmp_path, "Alpha.\n\nBeta.\n\nGamma.", "paper.md")
    a, b, c = state.nodes
    svc.add_proposals(state.project.id, [Proposal(status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=a.anchor, new_text="Altered."),
    ])])
    for planned in [block("KEEP", a), block("MERGE_WITH_PROVENANCE", b, c),
                    block("REPHRASE", a, generated_prose="Alter")]:
        revision = svc.materialize_and_reingest(state.project.id, expected_plan=ExpositionPlan(blocks=[planned]))
        assert any(c.status == "BLOCK" and c.code == "plan_mismatch" for c in revision.validation.checks)


def test_certification_rejects_stale_or_cached_per_proposal_evidence(tmp_path):
    svc, state, _ = project(tmp_path, "Opening.")
    pid = state.project.id
    svc.add_proposals(pid, [Proposal(id="edit", status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=state.nodes[0].anchor, new_text="Preface."),
    ])])
    revision = svc.materialize_and_reingest(pid)
    for i, record in enumerate([
        {"candidate_hash": "f" * 64}, {"cached": True}, {"status": "cached"},
        {"scores_by_harness": {"peer": {"scientific_fidelity_pass": "false"}}},
    ]):
        report = {"by_proposal_id": {"edit": {"scientific_fidelity_pass": True, **record}}}
        output = tmp_path / f"failed-{i}"
        result = svc.export_project(pid, output, export_kind="verified",
                                    release_certificate=certificate(revision.fingerprint), gate3_report=report)
        assert not result.success and result.validation.status == "BLOCK" and not output.exists()
