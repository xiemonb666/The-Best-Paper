"""Release-blocking regressions for v10 trust and structural transactions."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from paperstudio.eval import blind_lab
from paperstudio.guard import guard_change
from paperstudio.models import PatchOp, Proposal, ReleaseCertificate
from paperstudio.service import PaperStudioService, select_safe_pass_proposals
from paperstudio.v8 import issue_release_certificate, verify_attestation
from tests._valid_pdf import make_valid_pdf


# Blind study integrity (G1–G6)


def _blind_sources(tmp_path):
    left, right = tmp_path / "left", tmp_path / "right"
    for side in (left, right):
        side.mkdir()
        for name in ("P05_lunch_retell", "P06_delayed_recall_HUMAN_ONLY"):
            (side / f"{name}.txt").write_text(f"Material {side.name}", encoding="utf-8")
    return left, right


def _cleanup_blind(package):
    for path in package["trial_dirs"].values():
        blind_lab.cleanup_blind_trial(path)


def test_blind_g1_secure_default_and_explicit_seed(tmp_path, monkeypatch):
    left, right = _blind_sources(tmp_path)
    seeds = iter((2**110, 2**109))
    monkeypatch.setattr(blind_lab.secrets, "randbits", lambda _: next(seeds))
    mappings = []
    for i, seed in enumerate((None, None, 0, 0)):
        out = tmp_path / str(i)
        package = blind_lab.BlindEvaluator.pair(left, right, out, **({} if seed is None else {"seed": seed}))
        try:
            key = json.loads((out / "private/mapping.json").read_text(encoding="utf-8"))
            assert key["seed"] == package["seed"] == (2**110, 2**109, 0, 0)[i]
            mappings.append(key["mapping"])
        finally:
            _cleanup_blind(package)
    assert mappings[2] == mappings[3]


@pytest.fixture
def blind_panel(tmp_path):
    package = blind_lab.create_bidirectional_blind_package(
        "Original.", "Revised.", tmp_path, candidate_hash="a" * 64,
    )
    try:
        key = json.loads(Path(package["key_path"]).read_text(encoding="utf-8"))
        ballots = [
            {
                "model_family": "reader", "role_id": "ac", "direction": direction,
                "evaluation_run_id": key["evaluation_run_id"], "trial_id": key["trial_ids"][direction],
                "candidate_hash": key["candidate_hash"], "overall_winner": winner,
                "x_factual_pass": True, "y_factual_pass": True,
                "dimension_scores": {name: {winner: 8, other: 6} for name, _ in blind_lab.BLIND_DIMENSIONS},
            }
            for direction, winner, other in (("forward", "Y", "X"), ("swapped", "X", "Y"))
        ]
        yield key, ballots
    finally:
        _cleanup_blind(package)


@pytest.mark.parametrize("value", [None, "", "garbage"])
def test_blind_g2_missing_facts_are_indeterminate(blind_panel, value):
    key, ballots = blind_panel
    for row in ballots:
        row.pop("x_factual_pass")
        row.update(y_factual_pass=value, shared_preexisting_errata=["Reported typo"])
    report = blind_lab.score_bidirectional_blind_panel(key, ballots)
    assert report["validation_warnings"] and not report["factual_vetoes"]
    assert not report["dimension_summary"] and not report["shared_preexisting_errata"]
    assert all(r["delta_resolved_winner"] == "INDETERMINATE" for r in report["individual_judgments"])
    for track in ("delta_fidelity_counts", "bidirectional_counts"):
        assert report[track]["indeterminate"] == 1 and not report[track]["revised_consistent_win"]


@pytest.mark.parametrize("notes", [[], [" "], "typo", ["None"], ["Both misstate Table 1."]])
def test_blind_g2_inherited_defects_need_evidence(blind_panel, notes):
    key, ballots = blind_panel
    for row in ballots:
        row.update(x_factual_pass="false", y_factual_pass=False, shared_preexisting_errata=notes)
    report = blind_lab.score_bidirectional_blind_panel(key, ballots)
    assert report["bidirectional_counts"]["both_vetoed_neither"] == 1
    assert report["delta_fidelity_counts"]["revised_consistent_win"] == int(notes == ["Both misstate Table 1."])
    assert not report["dimension_summary"]


# Blind registration and dimension checks


@pytest.mark.parametrize("field", ["evaluation_run_id", "trial_id", "candidate_hash"])
@pytest.mark.parametrize("bad_value", [None, "unregistered"])
def test_blind_g3_bind_every_ballot_to_private_key(blind_panel, field, bad_value):
    key, ballots = blind_panel
    if bad_value is None:
        ballots[0].pop(field)
    else:
        ballots[0][field] = ballots[1][field] if field == "trial_id" else bad_value
    report = blind_lab.score_bidirectional_blind_panel(key, ballots)
    assert report["total_blind_judgments"] == 1 and len(report["rejected_ballots"]) == 1
    assert field in report["validation_warnings"][0]
    assert report["bidirectional_counts"]["incomplete_pair"] == 1
    assert not report["delta_fidelity_counts"]["revised_consistent_win"] and not report["dimension_summary"]


def test_blind_g3_no_unregistered_keys_cache_or_duplicates(blind_panel):
    key, ballots = blind_panel
    score = blind_lab.score_bidirectional_blind_panel
    assert len(score({"directions": key["directions"]}, ballots)["rejected_ballots"]) == 2
    report = score(key, [ballots[0], ballots[0], dict(ballots[1], cached=True)])
    assert len(report["rejected_ballots"]) == 2 and not report["dimension_summary"]
    key.pop("candidate_hash")
    for ballot in ballots:
        ballot.pop("candidate_hash")
    assert score(key, ballots)["bidirectional_counts"]["revised_consistent_win"] == 1


@pytest.mark.parametrize("defect", ["half", "missing", "veto", 0, 0.99, 11, True, "NaN", "Infinity"])
def test_blind_g4_lift_requires_complete_sound_pairs(blind_panel, defect):
    key, ballots = blind_panel
    score = blind_lab.score_bidirectional_blind_panel
    clean = score(key, ballots)
    assert len(clean["dimension_summary"]) == 7
    assert all(d["delta"] == 2 and d["n_pairs"] == 1 for d in clean["dimension_summary"])
    if defect == "half":
        ballots.pop()
    elif defect == "missing":
        ballots[0]["dimension_scores"].pop("scientific_fidelity")
    elif defect == "veto":
        ballots[1]["x_factual_pass"] = False
    else:
        ballots[0]["dimension_scores"]["curiosity_pull"] = {"X": defect, "Y": 10}
    assert not score(key, ballots)["dimension_summary"]


# Blind materials and delayed recall


def test_blind_g5_anonymize_comments_metadata_and_diagrams(tmp_path):
    assert blind_lab._clean_probe_text("Gain 12% over baseline. % note") == "Gain 12% over baseline."
    title = "Secret project REAL_V9"
    raw = (
        "% just an editorial note\n" + r"Gain 12\%." + " % Surgery\n"
        + r"\begin{tikzpicture}\node (a) {Start};\node (b) {End};\draw (a)--(b);\end{tikzpicture}"
    )
    bundle = blind_lab.BlindEvaluator.probe(title, [{"type": "paragraph", "text": raw}])
    assert all(title not in p and "Title:" not in p and "editorial" not in p and "Surgery" not in p
               for p in bundle.probes.values())
    full = bundle.probes["P05_lunch_retell.txt"]
    assert "TikZ" in full and "2 nodes" in full and "Start" in full and r"12\%" in full
    package = blind_lab.BlindEvaluator.bidirectional_package(raw, "Clean.", tmp_path)
    try:
        tex = (Path(package["forward_dir"]) / "Manuscript_X.tex").read_text(encoding="utf-8")
        assert "%" not in tex.replace(r"\%", "") and r"12\%" in tex
    finally:
        _cleanup_blind(package)


def test_blind_g5_block_before_staging_and_allow_explicit_override(tmp_path):
    for token in ("v8.0", "v9.0", "v10.0", "360°", "% Surgery", "REAL_V9", "DECOY_"):
        assert blind_lab.LEAKAGE_PATTERN.search(token)
    left, right = _blind_sources(tmp_path)
    out = tmp_path / "review"
    (left / "P05_lunch_retell.txt").write_text("DECOY_version", encoding="utf-8")
    with pytest.raises(ValueError, match="leakage"):
        blind_lab.BlindEvaluator.pair(left, right, out)
    with pytest.raises(ValueError, match="leakage"):
        blind_lab.BlindEvaluator.bidirectional_package("v10.0", "Clean.", out)
    with pytest.raises(ValueError, match="leakage"):
        blind_lab.BlindEvaluator.probe("Label", [{"type": "paragraph", "text": "REAL_V9"}], out_dir=out)
    assert not out.exists()
    package = blind_lab.BlindEvaluator.pair(left, right, out, allow_leakage=True)
    try:
        assert package["leakage_warnings"]
    finally:
        _cleanup_blind(package)


@pytest.mark.parametrize("problem", [
    "empty", "anonymous", "duplicate", "garbage", "23.99", "NaN", "Infinity", "no enrollment",
    "no P05", "mismatched session", "invalid P05", "out of order", "valid",
])
def test_blind_g6_require_linked_unique_human_recall(tmp_path, problem):
    left, right = _blind_sources(tmp_path)
    out = tmp_path / "review"
    package = blind_lab.BlindEvaluator.pair(left, right, out)
    _cleanup_blind(package)
    rid = {"empty": "", "anonymous": "Anonymous"}.get(problem, "R01")
    if problem != "no enrollment":
        (out / "private/enrollment.csv").write_text(f"reader_id,p05_session_id\n{rid},s1\n", encoding="utf-8")
    scores = out / "judge/scores.csv"
    headers = scores.read_text(encoding="utf-8").splitlines()[0].split(",")
    first = dict(item_id="P05_lunch_retell", reader_type="human", reader_id=rid, A_factual="pass",
                 B_factual="pass", choice="A", p05_session_id="s1")
    hours = problem if problem in ("garbage", "23.99", "NaN", "Infinity") else "24"
    recall = dict(first, item_id="P06_delayed_recall_HUMAN_ONLY", delay_hours=hours)
    if problem == "mismatched session":
        first["p05_session_id"] = "unregistered"
    if problem == "invalid P05":
        first["A_factual"] = "fail"
    rows = [] if problem == "no P05" else [first]
    rows.extend([recall] * (2 if problem == "duplicate" else 1))
    with scores.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=headers)
        writer.writeheader()
        writer.writerows(reversed(rows) if problem == "out of order" else rows)
    report = blind_lab.score_blind_study(out)
    assert bool(report["hard_rule_violations"]) == (problem != "valid")
    human = report["by_evidence_channel"].get("human", {})
    expected = int(problem not in ("no P05", "invalid P05")) + int(problem == "valid")
    assert human.get("left_wins", 0) + human.get("right_wins", 0) == expected


# Model and storage contracts


def test_v10_transaction_references_and_safe_assessment_defaults():
    from paperstudio.models import (
        AtomicEdit, CandidateAssessment, EditorialRationale, EditorialTransaction, OutputBlock,
    )

    move = AtomicEdit(kind="MOVE_SECTION_SUBTREE", rationale_id="r", destination_position="BEFORE_SECTION")
    rationale = EditorialRationale(rationale_id="r", how_revised="Move the entire subtree.")
    transaction = EditorialTransaction(project_revision_id="rev", edits=[move], rationales=[rationale])
    assert EditorialTransaction.model_validate_json(transaction.model_dump_json()) == transaction
    with pytest.raises(ValueError, match="rationale"):
        EditorialTransaction(project_revision_id="rev", edits=[move])
    with pytest.raises(ValueError, match="Duplicate"):
        EditorialTransaction(project_revision_id="rev", edits=[move, move], rationales=[rationale])
    assert OutputBlock(operation="MOVE_EXACT", position="after").destination_position is None
    assessment = CandidateAssessment()
    assert not assessment.draft_eligible and not assessment.verified_eligible
    assert assessment.evaluation_status == assessment.materialization_status == "MISSING"


def test_v10_legacy_history_migration_and_revision_bound_evidence(tmp_path):
    import sqlite3
    from contextlib import closing
    from hashlib import sha256

    from paperstudio.models import Project, ProjectState
    from paperstudio.storage import ProjectStore, VersionConflict

    store = ProjectStore(tmp_path)
    project = Project(name="Review", project_dir=str(tmp_path), entrypoint="paper.tex", format="latex")
    initial = store.create(ProjectState(project=project), {})
    legacy = store.save(initial, action="accept", proposal_id="old", expected_version=0)
    with closing(sqlite3.connect(store.db_path)) as db, db:
        # Preserve historical records and all append-only triggers in the old schema.
        for column in ("actor", "rationale", "candidate_hash", "proposal_ids"):
            db.execute(f"ALTER TABLE decision_events DROP COLUMN {column}")
        db.execute("DROP TABLE revision_evidence")
    store = ProjectStore(tmp_path)
    assert store.load() == legacy
    old_event, = store.history()
    assert old_event.actor == "author" and old_event.proposal_ids == []
    assert old_event.proposal_id == "old" and old_event.rationale == ""

    raw = b"immutable evidence"
    digest = sha256(raw).hexdigest()
    pointers = {"v8/release_certificate.json": digest}
    with pytest.raises(FileNotFoundError):
        store.bind_evidence(project_revision_id=legacy.project_revision_id, pointers=pointers, expected_version=1)
    store._put_object(digest, raw)
    with pytest.raises(ValueError, match="relative evidence"):
        store.bind_evidence(
            project_revision_id=legacy.project_revision_id, pointers={"../escape": digest}, expected_version=1,
        )
    bound = store.bind_evidence(
        project_revision_id=legacy.project_revision_id, pointers=pointers, expected_version=1,
    )
    assert bound == store.load() and bound.evidence_pointers == pointers
    assert bound.project.version == 1 and store.history() == [old_event]
    edited = store.save(
        bound, action="batch_accept", expected_version=1, proposal_ids=["p1", "p2"],
        actor="reviewer", rationale="保留结论", candidate_hash="c" * 64,
    )
    assert edited.project_revision_id != bound.project_revision_id and not edited.evidence_pointers
    old, new = ProjectStore(tmp_path).history()
    assert old == old_event and new.proposal_ids == ["p1", "p2"]
    assert (new.actor, new.rationale, new.candidate_hash) == ("reviewer", "保留结论", "c" * 64)
    assert (new.before_revision_id, new.after_revision_id) == (bound.project_revision_id, edited.project_revision_id)
    with pytest.raises(VersionConflict):
        store.bind_evidence(project_revision_id=bound.project_revision_id, pointers=pointers, expected_version=1)
    with pytest.raises(ValueError, match="different project revision"):
        store.bind_evidence(project_revision_id=bound.project_revision_id, pointers=pointers, expected_version=2)

    def fail_publication(state):
        assert state.evidence_pointers == pointers
        raise OSError("publication failed")

    with pytest.raises(OSError, match="publication failed"):
        store.bind_evidence(
            project_revision_id=edited.project_revision_id, pointers=pointers,
            expected_version=2, before_commit=fail_publication,
        )
    assert store.load() == edited
    restored = store.undo(expected_version=2)
    assert restored.project_revision_id == bound.project_revision_id and restored.evidence_pointers == pointers
    assert store.read_object(restored.evidence_pointers["v8/release_certificate.json"]) == raw
    redone = ProjectStore(tmp_path).redo(expected_version=3)
    assert redone.project_revision_id == edited.project_revision_id and not redone.evidence_pointers


# Structural transactions and release gates


def _structural_project(tmp_path, text, name="paper.md"):
    from paperstudio.service import PaperStudioService

    path = tmp_path / name
    path.write_bytes(text.encode("utf-8"))
    service = PaperStudioService()
    project_id = service.open_project(path, tmp_path / "project").id
    return service, service.get_state(project_id)


def _structural_move(service, state, source, target, operation, position):
    from paperstudio.models import ExpositionPlan, OutputBlock, Proposal
    from paperstudio.patch import apply_reverse
    from paperstudio.v8 import compile_exposition_plan, materialize_and_reingest

    plan = ExpositionPlan(blocks=[OutputBlock(
        operation=operation, source_atom_ids=[source.id], destination_anchor=target.anchor,
        destination_position=position,
    )])
    scope = dict(allowed_operations=[operation], source_atom_ids=[source.id], destination_anchor_ids=[target.id])
    originals = service._originals(state)
    compiled = compile_exposition_plan(state, originals, plan, approved_scope=scope)
    assert compiled.success, compiled.errors
    assert apply_reverse(compiled.merged, compiled.patch_set.reverse_ops) == originals
    service.add_proposals(state.project.id, [Proposal(
        id=plan.plan_id, kind="move", status="accept", suggested_ops=compiled.ops,
    )])
    revision = materialize_and_reingest(service, state.project.id, expected_plan=compiled)
    assert revision.reverse_verified and revision.merged == compiled.merged
    assert revision.validation.status != "BLOCK", revision.validation.checks
    assert revision.claim_audit.certified
    return revision


def test_structural_section_move_keeps_descendants_and_exact_numeric_and_math_bindings(tmp_path):
    service, state = _structural_project(tmp_path, r"""\begin{document}
\section{Introduction}
We test robustness.

\section{Conclusion}
The final gain was 5\%.

\subsection{Outlook}
Further tests are needed.

\section{Related Work}\label{sec:related}
Under convexity, some methods reach 12\%.

\begin{equation} a \le b \end{equation}
\subsection{Details}
Prior studies used 32 instances.
\end{document}
""", "main.tex")
    intro, conclusion, related = [n for n in state.nodes if n.metadata.get("level") == 2]
    revision = _structural_move(service, state, related, conclusion, "MOVE_SECTION_SUBTREE", "BEFORE_SECTION")
    headings = [n for n in revision.nodes if n.type == "section"]
    assert [n.title for n in headings] == [intro.title, related.title, "Details", conclusion.title, "Outlook"]
    assert headings[2].parent_id == headings[1].id and headings[4].parent_id == headings[3].id
    assert [n.text for n in revision.nodes if n.parent_id == headings[3].id] == [
        r"The final gain was 5\%.", r"\subsection{Outlook}",
    ]
    assert next(n for n in revision.nodes if n.type == "equation").parent_id == headings[1].id
    assert next(n for n in revision.nodes if "32 instances" in n.text).parent_id == headings[2].id
    assert next(n for n in revision.nodes if n.text.startswith("Further tests")).parent_id == headings[4].id
    assert len(revision.alignment_edges) == 5
    for edge in revision.alignment_edges:
        source, = edge.source_anchors
        assert edge.relation_type == "MOVE_SECTION_SUBTREE"
        assert revision.merged[edge.revised_file_id].decode()[edge.revised_char_start:edge.revised_char_end] == (
            next(n.text for n in state.nodes if n.id == source.node_id)
        )


@pytest.mark.parametrize(("position", "target", "expected"), [
    ("BEFORE_SECTION", "# B", ["# A", "Moved.", "# B", "First.", "Last.", "# C"]),
    ("AFTER_SECTION", "# B", ["# A", "# B", "First.", "Last.", "Moved.", "# C"]),
    ("FIRST_CHILD", "# B", ["# A", "# B", "Moved.", "First.", "Last.", "# C"]),
    ("LAST_CHILD", "# B", ["# A", "# B", "First.", "Last.", "Moved.", "# C"]),
    ("BEFORE_NODE", "Last.", ["# A", "# B", "First.", "Moved.", "Last.", "# C"]),
    ("AFTER_NODE", "First.", ["# A", "# B", "First.", "Moved.", "Last.", "# C"]),
])
def test_structural_block_resolves_exact_destination(tmp_path, position, target, expected):
    service, state = _structural_project(tmp_path, "# A\r\n\r\n# B\r\n\r\nFirst.\r\n\r\nLast.\r\n\r\n# C\r\n\r\nMoved.")
    nodes = {n.text: n for n in state.nodes}
    revision = _structural_move(service, state, nodes["Moved."], nodes[target], "MOVE_BLOCK", position)
    assert [n.text for n in revision.nodes] == expected
    assert b"\n" not in revision.files_by_path["paper.md"].replace(b"\r\n", b"")


@pytest.mark.parametrize("phrase", [
    "this premise", "that assumption", "the preceding bound", "above theorem", "such conditions",
])
def test_structural_context_distinguishes_edit_in_place_from_relocation(tmp_path, phrase):
    from paperstudio.models import PatchOp, Proposal

    service, state = _structural_project(
        tmp_path, f"The method achieved 12%.\n\nUnder {phrase}, the claim holds.\n\nAssume independent noise.",
    )
    first, consumer, other = state.nodes
    service.add_proposals(state.project.id, [Proposal(status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=first.anchor, new_text="The method reached 12%."),
    ])])
    revision = service.materialize_and_reingest(state.project.id)
    assert revision.validation.status == "PASS" and revision.claim_audit.certified
    adjudication, = revision.claim_audit.semantic_paraphrases
    assert adjudication.verification_status == "PROVED_BY_DETERMINISTIC_CHECK"
    assert adjudication.source_anchors == [first.anchor] and adjudication.revised_anchors == [revision.nodes[0].anchor]
    service.add_proposals(state.project.id, [Proposal(kind="move", status="accept", move_position="after",
        suggested_ops=[PatchOp(op="delete", anchor=consumer.anchor, target_anchor=other.anchor)],
    )])
    relocated = service.materialize_and_reingest(state.project.id)
    assert any(c.code == "contextual_relocation" and c.status == "BLOCK" for c in relocated.validation.checks)


@pytest.mark.parametrize(("replacement", "adjudicable"), [
    ("Under convexity, some models recorded 12%.", True),
    ("Under convexity, some models recorded 13%.", False),
    ("Under convexity, all models recorded 12%.", False),
    ("Some models recorded 12%.", False),
    ("Under convexity, some models recorded 12%. The method generalizes.", False),
])
def test_structural_adjudication_requires_exact_sites_and_conserved_assertions(tmp_path, replacement, adjudicable):
    from paperstudio.models import PatchOp, Proposal, SemanticParaphraseDisposition
    from paperstudio.v8 import audit_bidirectional_claims

    service, state = _structural_project(tmp_path, "Under convexity, some models achieved 12%.")
    source, = state.nodes
    service.add_proposals(state.project.id, [Proposal(status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=source.anchor, new_text=replacement),
    ])])
    revision = service.materialize_and_reingest(state.project.id)
    assert not revision.claim_audit.certified
    evidence = SemanticParaphraseDisposition(
        source_anchors=[source.anchor], revised_anchors=[revision.nodes[0].anchor], verified=True,
        verification_status="SUPPORTED_BY_INDEPENDENT_REVIEW", evidence_ids=["adjudication-1"],
    )
    for row in (evidence.model_copy(update={"verified": False}),
                evidence.model_copy(update={"verification_status": "STALE"}),
                evidence.model_copy(update={"revised_anchors": [source.anchor]})):
        assert not audit_bidirectional_claims(state, revision.nodes, semantic_paraphrases=[row]).certified
    audit = audit_bidirectional_claims(state, revision.nodes, semantic_paraphrases=[evidence])
    assert audit.certified is adjudicable
    assert audit.semantic_paraphrases == ([evidence] if adjudicable else [])


def test_structural_expansion_tracks_order_repeated_sources_missing_assets_and_cycles():
    from paperstudio.v8.materialize import expand_materialized_manuscript

    files = {
        "main.tex": r"A\input{sec/one}B\include{two}C\input{sec/one}D\includegraphics[width=2cm]{figure}"
                    "\n% " + r"\input{inactive}",
        "sec/one.tex": rb"1\input{nested}",
        "sec/nested.tex": b"N",
        "two.tex": "2",
        "figure.pdf": b"\xff",
    }
    view = expand_materialized_manuscript(files, "main.tex")
    assert view.coverage_status == "COMPLETE" and not view.missing_files and not view.missing_assets
    assert view.included_files == ["main.tex", "sec/one.tex", "sec/nested.tex", "two.tex"]
    assert "".join(view.text.split()).startswith("A1NB2C1ND")
    assert view.referenced_assets == ["figure.pdf"]
    files["two.tex"] = r"\input{missing.tex}\includegraphics{lost.jpg}\input{main}"
    partial = expand_materialized_manuscript(files, "main.tex")
    assert partial.coverage_status == "INCOMPLETE"
    assert partial.missing_files == ["missing.tex"] and partial.missing_assets == ["lost.jpg"]
    assert any("Cyclic include" in w for w in partial.warnings)


def test_structural_subtree_rejects_capture_and_restores_repeated_text_without_plan(tmp_path):
    from paperstudio.models import ExpositionPlan, OutputBlock
    from paperstudio.v8 import compile_exposition_plan

    service, state = _structural_project(
        tmp_path, "# A\n\nA fact holds.\n\n## Tests\n\nA fact holds.\n\n# B\n\nB is fixed.\n\n# C\n\nC is fixed.",
    )
    a, b, c = [n for n in state.nodes if n.metadata.get("level") == 1]
    op = "MOVE_SECTION_SUBTREE"
    scope = dict(allowed_operations=[op], source_atom_ids=[a.id], destination_anchor_ids=[b.id])
    invalid = ExpositionPlan(blocks=[OutputBlock(
        operation=op, source_atom_ids=[a.id], destination_anchor=b.id, position="AFTER_NODE",
    )])
    failed = compile_exposition_plan(state, service._originals(state), invalid, approved_scope=scope)
    assert not failed.success and not failed.ops and failed.errors[0].code == "relocation_boundary"
    revision = _structural_move(service, state, a, c, op, "AFTER_SECTION")
    rebuilt = service.materialize_and_reingest(state.project.id)
    assert rebuilt.merged == revision.merged and rebuilt.claim_audit.certified
    repeated = [n for n in rebuilt.nodes if n.text == "A fact holds."]
    assert len(repeated) == 2 and repeated[0].parent_id != repeated[1].parent_id
    rows = rebuilt.claim_audit.original_claim_dispositions
    assert len([r for r in rows if r.disposition == "RELOCATED"]) == 2


def test_structural_conditionals_do_not_expand_inactive_or_verbatim_inputs():
    from paperstudio.v8.materialize import expand_materialized_manuscript

    view = expand_materialized_manuscript({
        "main.tex": r"\iffalse hidden\input{a}\else\input{ok}\fi"
                    r"\iftrue\input{ok}\else\input{b}\fi"
                    r"\verb|\input{c}|\end{document}\input{tail}",
        "ok.tex": "active",
    }, "main.tex")
    assert view.coverage_status == "COMPLETE" and view.included_files == ["main.tex", "ok.tex"]
    assert view.text.count("active") == 2 and "hidden" not in view.text and "tail" not in view.text


# Guard, candidate assessment and publication


def _release_project(tmp_path, text="We achieved 12%.", name="paper.md"):
    src = tmp_path / name
    src.write_bytes(text.encode())
    svc = PaperStudioService()
    pid = svc.open_project(src, tmp_path / "p.paperproject").id
    return svc, pid, svc.get_state(pid).nodes


def _replace(pid, node, new, status="accept", **kw):
    return Proposal(id=pid, status=status, suggested_ops=[
        PatchOp(op="replace", anchor=node.anchor, new_text=new),
    ], **kw)


@pytest.mark.parametrize(("before", "after", "code"), [
    ("A converges [@k]. B diverges.", "A converges. B diverges [@k].", "citation_binding_drift"),
    (r"A converges \cite{k}. B diverges.", r"A converges. B diverges \cite{k}.", "citation_binding_drift"),
    ("Some models converge. All estimators vary.", "All models converge. Some estimators vary.", "quantifier"),
    ("Some models converge.", "All models converge.", "quantifier"),
    ("A does not converge. B varies.", "A converges. B does not vary.", "negation"),
    ("We achieved 12%.", "We achieved 13%.", "number_drift"),
])
def test_claim_binding_is_local(before, after, code):
    checks = guard_change(before, after, is_latex=r"\cite" in before).checks
    assert any(c.status == "BLOCK" and code in c.code for c in checks)


def test_reordering_complete_clauses_preserves_quantifiers():
    left, right = "Some models converge.", "All estimators vary."
    assert guard_change(f"{left} {right}", f"{right} {left}").status == "PASS"


@pytest.mark.parametrize("command", [
    "begin", "end", "section", "subsection", "paragraph", "label", "ref", "eqref", "cite",
    "citet", "citep", "textbf", "emph", "caption", "centering", "includegraphics", "item",
    "toprule", "midrule", "bottomrule",
])
def test_tex_control_sequences_are_not_variables(command):
    from paperstudio.guard._merged import _definition_checks

    text = f"\\{command}{{body}}\nLet \\{command} denote the environment."
    assert not _definition_checks(text, text, {f"\\{command}": text.index("Let")})
    assert _definition_checks("x then x", "x then x", {"x": 7})[0].code == "symbol_before_definition"


@pytest.mark.parametrize(("payload", "safe"), [
    ("Under convexity, some methods achieve 12% [@k].", True),
    ("Under convexity, some methods achieve 13% [@k].", False),
    ("Under convexity, all methods achieve 12% [@k].", False),
    ("Some methods achieve 12% [@k].", False),
    ("Under convexity, some methods do not achieve 12% [@k].", False),
    ("Under convexity, some methods achieve 12%. Other results vary [@k].", False),
])
def test_cross_section_transfer_only_cancels_conserved_claims(tmp_path, payload, safe):
    original = "Under convexity, some methods achieve 12% [@k]."
    svc, pid, (_, a, _, b) = _release_project(tmp_path, f"# A\n\nIntro. {original}\n\n# B\n\nContext.")
    proposal = Proposal(id="transfer", status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=a.anchor, new_text="Intro."),
        PatchOp(op="replace", anchor=b.anchor, new_text=f"Context. {payload}"),
    ])
    state = svc.add_proposals(pid, [proposal])
    assert (state.validation.status != "BLOCK") is safe, state.validation.checks


def test_merged_corruption_bound_to_its_owner_and_not_signable(tmp_path):
    svc, pid, (a, b) = _release_project(tmp_path, "Opening.\n\nClosing.", "main.tex")
    state = svc.add_proposals(pid, [_replace("ok", a, "Preface."), _replace("bad", b, r"See \ref{absent}.")])
    broken = next(c for c in state.validation.checks if c.code == "missing_reference")
    assert broken.status == "BLOCK" and broken.proposal_id == "bad" and broken.details["proposal_ids"] == ["bad"]
    with pytest.raises(ValueError):
        svc.acknowledge_proposal(pid, "bad", "Cannot waive missing references")


@pytest.mark.parametrize("mode", ["unapproved", "explicit", "verified_op", "include", "partial"])
def test_visual_exception_is_scoped_to_the_selected_drawing(tmp_path, mode):
    drawing = r"\begin{tikzpicture}\draw (0,0) -- (1,1);\end{tikzpicture}"
    (tmp_path / "body.tex").write_bytes(b"Body.")
    svc, pid, nodes = _release_project(tmp_path, drawing + "\n" + r"\input{body}", "main.tex")
    visual, include, _ = nodes
    target = include if mode == "include" else visual
    assert target.read_only
    new = drawing.replace(r"\draw", r"\draw[blue]")
    proposal = _replace("vis", target, new, kind="replace" if mode in {"unapproved", "verified_op"}
                        else "figure_upgrade", allow_read_only_replace=mode == "verified_op")
    if mode == "partial":
        proposal.suggested_ops[0].anchor = svc.make_anchor(pid, target.id, 0, 6)
    st = svc.add_proposals(pid, [proposal])
    if mode in {"explicit", "verified_op"}:
        assert st.validation.status != "BLOCK"
        assert svc.get_merged_view(pid)
        assert new.encode() in svc.materialize_and_reingest(pid).files_by_path["main.tex"]
        assert svc.get_state(pid).nodes[0].read_only
    else:
        assert any(c.code == "read_only" and c.status == "BLOCK" for c in st.validation.checks)


def _scores(assessment, pid="p"):
    return {"candidate_hash": assessment.candidate_hash, "project_revision_id": assessment.project_revision_id,
            "by_proposal_id": {pid: {"scientific_fidelity_pass": True, "verdict": "strong_upgrade"}}}


def test_batch_accept_pass_requires_every_vote_and_keeps_decision_provenance(tmp_path):
    svc, pid, nodes = _release_project(tmp_path, "First.\n\nSecond.\n\nThird.")
    state = svc.add_proposals(pid, [_replace(k, node, "Edited.", "pending") for k, node in zip("ABC", nodes)])
    assert not select_safe_pass_proposals(state, gate3_report=None)[0]
    assert not select_safe_pass_proposals(state, scores={})[0]
    assert not select_safe_pass_proposals(state, require_gate3=True)[0]
    for veto in ("revert_recommended", "fail", "stale"):
        decisions, skipped = select_safe_pass_proposals(
            state, scores={"A": True, "B": "pass"}, verdicts={"B": veto},
        )
        assert decisions == {"A": "accept"} and {s["proposal_id"] for s in skipped} == {"B", "C"}
    report = {"by_proposal_id": {
        "A": {"scientific_fidelity_pass": True},
        "B": {"scientific_fidelity_pass": True, "verdicts": {"h": "revert_recommended"}},
    }}
    decisions, _ = select_safe_pass_proposals(state, gate3_report=report)
    assert decisions == {"A": "accept"}
    report.update(required_harness_count=2, harness_count=1, missing_required_harnesses=1)
    assert not select_safe_pass_proposals(state, gate3_report=report)[0]
    report["by_proposal_id"]["A"]["scientific_fidelity_pass"] = "true"
    assert not select_safe_pass_proposals(state, scores=report["by_proposal_id"])[0]
    svc.batch_decide_proposals(pid, decisions, rationale="Checked against source", actor="reviewer")
    event = svc.history(pid)[-1]
    assert (event.actor, event.rationale, event.proposal_ids) == ("reviewer", "Checked against source", ["A"])
    assert [p.status for p in svc.get_state(pid).proposals] == ["accept", "pending", "pending"]


def test_cli_accept_pass_with_missing_and_vetoed_scores(tmp_path):
    from typer.testing import CliRunner
    from paperstudio.cli import app

    svc, pid, nodes = _release_project(tmp_path, "First.\n\nSecond.\n\nThird.")
    st = svc.add_proposals(pid, [_replace(k, node, "Edited.", "pending") for k, node in zip("ABC", nodes)])
    root = Path(st.project.project_dir)
    args = ["batch-decide", str(root), "--accept-pass"]
    cli = CliRunner()
    assert cli.invoke(app, args).exit_code == 0
    assert all(p.status == "pending" for p in svc.get_state(pid).proposals)
    from hashlib import sha256 as _sha256

    scores = root / "artifacts/analysis/per_edit_scores.json"
    scores.parent.mkdir(exist_ok=True, parents=True)
    m_sha = _sha256(json.dumps(sorted((f.path, f.sha256) for f in st.files), ensure_ascii=False).encode()).hexdigest()
    a_sha = _sha256(b"Edited.").hexdigest()
    scores.write_text(json.dumps({
        "manuscript_sha256": m_sha,
        "by_proposal_id": {
            "A": {
                "after_sha256": a_sha,
                "scientific_fidelity_pass_all": True,
                "scores_by_harness": {"judge1": {"scientific_fidelity_pass": True}},
            },
            "B": {
                "after_sha256": a_sha,
                "scientific_fidelity_pass_all": True,
                "scores_by_harness": {"judge1": {"scientific_fidelity_pass": True, "verdict": "revert_recommended"}},
            },
        },
    }), encoding="utf-8")
    assert cli.invoke(app, args).exit_code == 0
    assert [p.status for p in svc.get_state(pid).proposals] == ["accept", "pending", "pending"]


def test_delivery_assessment_certificate_and_undo_redo_share_one_revision(tmp_path):
    svc, pid, (node,) = _release_project(tmp_path)
    svc.add_proposals(pid, [_replace("p", node, "We reached 12%.")])
    a = svc.assess_candidate(pid)
    assert a.draft_eligible and not a.verified_eligible and a.claim_audit_certified
    assert [r.code for r in a.missing_evidence] == ["gate3_unscored"]
    with pytest.raises(ValueError, match="gate3_unscored"):
        svc.certify_release(pid)
    with pytest.raises(ValueError, match="candidate_not_verified_eligible"):
        issue_release_certificate(a, svc.materialize_and_reingest(pid))
    scores = _scores(a)
    with pytest.raises(ValueError, match="candidate_hash_mismatch"):
        svc.certify_release(pid, "a" * 64, gate3_report=scores)
    cert = svc.certify_release(pid, a.candidate_hash, gate3_report=scores)
    st = svc.get_state(pid)
    target = Path(st.project.project_dir) / "artifacts/v8/release_certificate.json"
    assert cert == ReleaseCertificate.model_validate_json(target.read_bytes())
    assert cert.project_revision_id == st.project_revision_id == a.project_revision_id
    assert cert.candidate_hash == a.candidate_hash and cert.evidence_digests["gate3"]
    assert set(st.evidence_pointers) == {"v8/release_certificate.json", "analysis/per_edit_scores.json"}
    revision = svc.materialize_and_reingest(pid)
    assert verify_attestation(cert, revision.fingerprint) == (True, "verified")
    for update in ({"evidence_digests": {}}, {"project_revision_id": "forged"}, {"mode": "preview"}):
        assert not verify_attestation(cert.model_copy(update=update), revision.fingerprint)[0]
    assert svc.export_preflight(pid, export_kind="verified")["can_export"]
    out = svc.export_project(pid, tmp_path / "verified", export_kind="verified")
    assert out.success and out.candidate_hash == a.candidate_hash and out.export_kind == "verified"
    svc.decide_proposal(pid, "p", "reject", rationale="Reconsider result")
    assert not target.exists() and not svc.get_state(pid).evidence_pointers
    assert not svc.export_project(pid, tmp_path / "old", release_certificate=cert, export_kind="verified").success
    restored = svc.undo(pid)
    assert restored.project_revision_id == st.project_revision_id and target.is_file()
    assert svc.export_preflight(pid, export_kind="verified")["can_export"]
    svc.redo(pid)
    assert not target.exists() and not svc.get_state(pid).evidence_pointers


def test_legacy_blind_ballots_cannot_bypass_strict_registration(blind_panel):
    key, ballots = blind_panel
    key.pop("candidate_hash")
    for row in ballots:
        for field in ("candidate_hash", "evaluation_run_id", "trial_id"):
            row.pop(field)
    score = blind_lab.BlindEvaluator.score_bidirectional
    legacy = score(key, ballots, require_registered_ids=False)
    assert legacy["registration_status"] == "UNVERIFIABLE" and legacy["validation_warnings"]
    assert legacy["evaluation_run_id"] is None
    strict = score(key, ballots, require_registered_ids=True)
    assert not strict["total_blind_judgments"] and len(strict["rejected_ballots"]) == 2
    ballots[0]["evaluation_run_id"] = "unregistered"
    for strictness in (None, True, False):
        rejected = score(key, ballots, require_registered_ids=strictness)
        assert len(rejected["rejected_ballots"]) == 2 and not rejected["total_blind_judgments"]


@pytest.mark.parametrize("kind", ["verified", "draft", "auto"])
@pytest.mark.parametrize("scenario", ["pass", "guard", "context", "baseline", "claim", "no_cert"])
def test_preflight_and_export_check_the_same_materialized_bytes(tmp_path, kind, scenario):
    text = "We achieved 12%.\n\nThis premise supports the result.\n\nClosing."
    if scenario == "baseline":
        text = r"Figure 19. TODO \ref{missing}"
    svc, pid, nodes = _release_project(tmp_path, text)
    if scenario in {"guard", "claim"}:
        revised = "We achieved 13%." if scenario == "guard" else "We achieved 12%. Our method generalizes."
        svc.add_proposals(pid, [_replace("p", nodes[0], revised)])
    elif scenario == "context":
        svc.add_proposals(pid, [Proposal(kind="move", status="accept", suggested_ops=[
            PatchOp(op="delete", anchor=nodes[-1].anchor, target_anchor=nodes[1].anchor),
        ])])
    elif scenario == "pass":
        svc.certify_release(pid)
    pre = svc.export_preflight(pid, export_kind=kind)
    assert svc.validate_project(pid).model_dump(mode="json") == pre["validation"]
    out = tmp_path / "out"
    result = svc.export_project(pid, out, export_kind=kind)
    expected = scenario == "pass" or (kind != "verified" and scenario not in {"guard", "context"})
    assert pre["can_export"] == result.success == out.is_dir() == expected
    assert pre["candidate_hash"] == result.candidate_hash
    if scenario == "no_cert":
        assert pre["verified_eligible"] and not pre["can_export_verified"]
        assert pre["release_failure"] == "missing_release_certificate"
    elif scenario == "baseline":
        assert not pre["baseline_clean"] and not pre["verified_eligible"]
    elif scenario == "context":
        assert pre["coherence_verdict"] == "BLOCK"
    if result.success:
        assert (out / "UNVERIFIED_DRAFT_WARNING.txt").exists() == (result.export_kind == "draft")


def test_multifile_assessment_cannot_ignore_inherited_defects_or_missing_assets(tmp_path):
    (tmp_path / "body.tex").write_bytes(rb"Figure 19. TODO \ref{bad}. \includegraphics{missing.pdf}")
    svc, pid, _ = _release_project(tmp_path, r"\input{body}", "main.tex")
    a = svc.assess_candidate(pid)
    assert a.materialization_status == "COMPLETE" and not a.baseline_clean and a.visual_status == "FAILED"
    codes = {r.code for r in a.blocking_reasons}
    assert {"incomplete_manuscript_coverage", "hardcoded_missing_figure_ref", "dangling_latex_ref"} <= codes
    assert not a.verified_eligible
    with pytest.raises(ValueError, match="release_refused"):
        svc.certify_release(pid)


def test_issuer_rejects_preview_wrong_revision_and_spliced_evidence(tmp_path):
    svc, pid, _ = _release_project(tmp_path)
    a = svc.assess_candidate(pid)
    revision = svc.materialize_and_reingest(pid)
    assert a.verified_eligible and not svc.assess_candidate(pid, "preview").verified_eligible
    for changes in ({"mode": "preview"}, {"project_revision_id": "wrong"}, {"candidate_hash": "0" * 64},
                    {"evidence_digests": {}}, {"baseline_clean": False}, {"claim_audit_certified": False}):
        with pytest.raises(ValueError):
            issue_release_certificate(a.model_copy(update=changes), revision)
    revision.merged[next(iter(revision.merged))] = b"Another revision."
    with pytest.raises(ValueError, match="evidence_mismatch"):
        issue_release_certificate(a, revision)


@pytest.mark.parametrize("failure", ["omitted", "stale", "cache", "judge", "negative", "unbound", "wrong_revision"])
def test_gate_three_must_be_complete_fresh_and_bound_at_issue_and_export(tmp_path, failure):
    svc, pid, (node,) = _release_project(tmp_path)
    svc.add_proposals(pid, [_replace("p", node, "We reached 12%.")])
    scores = _scores(svc.assess_candidate(pid))
    cert = svc.certify_release(pid, gate3_report=scores)
    malformed = json.loads(json.dumps(scores))
    row = malformed["by_proposal_id"]["p"]
    if failure == "omitted":
        malformed.update(omitted_proposal_ids=["p"])
    elif failure == "stale":
        malformed.update(candidate_hash="0" * 64)
    elif failure == "cache":
        row.update(cached=True)
    elif failure == "judge":
        row.update(scores_by_harness={"a": {"scientific_fidelity_pass": False}})
    elif failure == "negative":
        row.update(verdict="revert_recommended")
    elif failure == "unbound":
        del malformed["candidate_hash"]
    else:
        malformed.update(project_revision_id="old")
    path = tmp_path / "p.paperproject/artifacts/analysis/per_edit_scores.json"
    path.write_text(json.dumps(malformed), encoding="utf-8")
    assert not svc.assess_candidate(pid).verified_eligible
    with pytest.raises(ValueError, match="gate3"):
        svc.certify_release(pid)
    assert not svc.export_preflight(pid, export_kind="verified", gate3_report=scores)["can_export"]
    assert not svc.export_project(pid, tmp_path / "bad", export_kind="verified",
                                  release_certificate=cert, gate3_report=scores).success


def test_compiled_release_reuses_only_current_verified_bytes(tmp_path, monkeypatch):
    svc, pid, _ = _release_project(tmp_path, "Text.", "main.tex")
    calls = []

    def compile_pdf(files, paths, entry, dest):
        calls.append(entry)
        if len(calls) == 1:
            return "failed", "compile failure"
        dest.write_bytes(make_valid_pdf("reviewed"))
        return "compiled", "ok"

    monkeypatch.setattr("paperstudio.v8.materialize.compile_latex_to_pdf", compile_pdf)
    with pytest.raises(ValueError, match="rendering_unverified"):
        svc.certify_release(pid, compile_pdf=True)
    assert not (tmp_path / "p.paperproject/artifacts/v8/release_certificate.json").exists()
    cert = svc.certify_release(pid, compile_pdf=True)
    pre = svc.get_export_preflight(pid, export_kind="verified", compile_tex=True)
    assert pre["compilation_status"] == "COMPLETE" and pre["can_export"]
    out = svc.export_project(pid, tmp_path / "out", compile_tex=True, export_kind="verified")
    assert out.success and out.compiled_pdf_sha256 == cert.evidence_digests["rendered_pdf"]
    assert len(calls) == 2 and Path(out.compiled_pdf_path).read_bytes() == make_valid_pdf("reviewed")
    assert not svc.export_preflight(pid, export_kind="verified", compile_tex=False)["can_export"]


@pytest.mark.parametrize(("name", "original", "replacements", "code"), [
    ("paper.md", "A converges [@k].\n\nB diverges.", ("A converges.", "B diverges [@k]."),
     "citation_binding_drift"),
    ("main.tex", "First.\n\nSecond.", (r"First.\label{twice}", r"Second.\label{twice}"), "duplicate_label"),
])
def test_merged_joint_violation_cannot_be_waived_by_one_owner(tmp_path, name, original, replacements, code):
    svc, pid, nodes = _release_project(tmp_path, original, name)
    st = svc.add_proposals(pid, [_replace(k, node, text) for k, node, text in zip("AB", nodes, replacements)])
    finding = next(c for c in st.validation.checks if c.code == code)
    assert finding.status == "BLOCK" and finding.proposal_id is None
    assert finding.details["proposal_ids"] == ["A", "B"]
    for k in "AB":
        assert code in svc.get_signoff_preflight(pid, k)["hard_blockers"]


def test_gate_three_applies_to_actual_edits_despite_annotation_label(tmp_path):
    svc, pid, (node,) = _release_project(tmp_path)
    svc.add_proposals(pid, [_replace("fake", node, "We reached 12%.", kind="keep")])
    a = svc.assess_candidate(pid)
    assert not a.verified_eligible and a.missing_evidence[0].proposal_ids == ["fake"]


def test_changed_evidence_during_publication_aborts_verified_export(tmp_path, monkeypatch):
    from paperstudio import service

    svc, pid, (node,) = _release_project(tmp_path)
    svc.add_proposals(pid, [_replace("p", node, "We reached 12%.")])
    svc.certify_release(pid, gate3_report=_scores(svc.assess_candidate(pid)))
    export = service.export_files

    def change_votes(*args, **kwargs):
        output = export(*args, **kwargs)
        path = tmp_path / "p.paperproject/artifacts/analysis/per_edit_scores.json"
        path.write_bytes(b'{"gate3_fail_count": 1}')
        return output

    monkeypatch.setattr(service, "export_files", change_votes)
    out = svc.export_project(pid, tmp_path / "stale", export_kind="verified")
    assert not out.success and not (tmp_path / "stale").exists()
    assert any(c.code == "release_refused" and "release_evidence_changed" in c.message for c in out.validation.checks)


def test_compiled_assessment_pins_render_for_expected_hash(tmp_path, monkeypatch):
    svc, pid, _ = _release_project(tmp_path, "Reviewed.", "main.tex")
    calls = []

    def compile_pdf(files, paths, entry, dest):
        calls.append(entry)
        dest.write_bytes(b"%PDF-" + str(len(calls)).encode())
        return "compiled", "ok"

    monkeypatch.setattr("paperstudio.v8.materialize.compile_latex_to_pdf", compile_pdf)
    a = svc.assess_candidate(pid, compile_pdf=True)
    cert = svc.certify_release(pid, a.candidate_hash, compile_pdf=True)
    assert cert.candidate_hash == a.candidate_hash and len(calls) == 1


def test_compiled_transaction_needs_no_extra_move_label_or_terminal_punctuation(tmp_path):
    from paperstudio.models import ExpositionPlan, OutputBlock
    from paperstudio.v8 import compile_exposition_plan

    svc, pid, nodes = _release_project(
        tmp_path, "# Start\n\n# End\n\nEnd.\n\n# Moved\n\n## Claim\n\nSome models achieve 12%",
    )
    _, end, source = [n for n in nodes if n.metadata.get("level") == 1]
    state = svc.get_state(pid)
    block = OutputBlock(operation="MOVE_SECTION_SUBTREE", source_atom_ids=[source.id],
                        destination_anchor=end.id, position="BEFORE_SECTION")
    plan = ExpositionPlan(blocks=[block])
    compiled = compile_exposition_plan(state, svc._originals(state), plan, approved_scope={
        "allowed_operations": [block.operation], "source_atom_ids": [source.id], "destination_anchor_ids": [end.id],
    })
    assert compiled.success
    proposal = Proposal(id=plan.plan_id, status="accept", suggested_ops=compiled.ops)
    svc.add_proposals(pid, [proposal])
    a = svc.assess_candidate(pid, expected_plan=compiled)
    assert a.draft_eligible and a.guard_status == "PASS" and a.claim_audit_certified
    splice = next(op for op in proposal.suggested_ops if op.new_text)
    splice.new_text = splice.new_text.replace("12%", "99%")
    svc.add_proposals(pid, [proposal], replace=True)
    assert svc.validate_project(pid).status == "BLOCK"


def test_author_signed_tier45_rewrite_certifies_and_rejects_tampering(tmp_path):
    from paperstudio.models import SemanticParaphraseDisposition

    svc, pid, nodes = _release_project(tmp_path, r"We achieved 12\% accuracy on Dataset X." + "\n", "main.tex")
    node = next(n for n in nodes if "Dataset X" in n.text)
    revised_text = (
        r"We achieved 12\% accuracy on Dataset X." + "\n\n"
        "Appendix Table 2 further confirms a 0.056 pp gain under uniform priors.\n"
    )
    svc.add_proposals(pid, [_replace("p", node, revised_text)])
    # Unsigned addition MUST fail claim_audit certification!
    assert not svc.assess_candidate(pid).claim_audit_certified

    # Sign off as author with verified evidence AND cryptographically bound source/revised anchors
    svc.acknowledge_proposal(pid, "p", reason="Verified against Appendix Table 2.")
    rev_probe = svc.materialize_and_reingest(pid, mode="accepted", compile_pdf=False)
    st = svc.get_state(pid)
    rev_edited = [n.anchor for n in rev_probe.nodes if "Dataset X" in n.text or "Appendix Table 2" in n.text]
    st.proposals[0].semantic_paraphrases = [
        SemanticParaphraseDisposition(
            claim_id="C_APP_T2",
            source_anchors=[node.anchor],
            revised_anchors=rev_edited,
            verified=True,
            verification_status="AUTHOR_CONFIRMED",
            evidence_ids=["appendix_table_2"],
        )
    ]
    svc._store(pid).save(st, action="bind_paraphrases", expected_version=st.project.version)
    a = svc.assess_candidate(pid)
    assert a.claim_audit_certified and a.guard_status != "BLOCK"

    # Tampering 1 byte of the span hash MUST immediately invalidate certification!
    st2 = svc.get_state(pid)
    st2.proposals[0].semantic_paraphrases[0].revised_anchors[0].original_span_sha256 = "0" * 64
    svc._store(pid).save(st2, action="tamper_hash", expected_version=st2.project.version)
    assert not svc.assess_candidate(pid).claim_audit_certified

