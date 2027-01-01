"""Candidate routing and persistence at the real editorial/service boundary."""
import json
from itertools import permutations
from pathlib import Path
from types import SimpleNamespace

import pytest

from paperstudio.editorial import candidate_tree as tree
from paperstudio.editorial.pipeline import PaperAnalysisPipeline, _Approval, _NativeEdit
from paperstudio.service import PaperStudioService


@pytest.fixture
def paper(tmp_path):
    source = tmp_path / "source.md"
    source.write_text(
        "# Method\n\nThe first long sentence.\n\nThe second short sentence.\n\n"
        "The third independent sentence.\n\nThe fourth sentence.", encoding="utf-8",
    )
    service = PaperStudioService()
    project = service.open_project(source, project_dir=tmp_path / "paper")
    state = service.get_state(project.id)
    nodes = [n for n in state.nodes if n.type == "paragraph"]
    corpus = SimpleNamespace(retrieve=lambda query: SimpleNamespace(hits=[]))
    pipe = PaperAnalysisPipeline(corpus=corpus)
    gate = _Approval(state, None, None, [])

    def edit(n, hint, **options):
        return _NativeEdit.model_validate({
            "kind": "replace", "title": f"Review {hint}", "node_id": nodes[n].id,
            "target_quote": nodes[n].text, "revised_text": f"Clarified wording {hint}.",
            "id_hint": hint, "reader_takeaway_after": f"Takeaway for {hint}", **options,
        })

    def build(items, **kwargs):
        return pipe._build_proposals(
            service, state, items, gate, [], "general", "general", {}, **kwargs,
        )

    return SimpleNamespace(
        service=service, state=state, pipe=pipe, gate=gate, nodes=nodes, edit=edit, build=build,
        root=Path(project.project_dir) / "artifacts" / "analysis" / "candidate_tree",
    )


def test_permutation_invariant_before_snapshot_and_no_swallowed_edges(paper, monkeypatch):
    winner = paper.edit(0, "rewrite", severity="high")
    loser = paper.edit(0, "trim", revised_text="The first sentence.", depends_on_id_hints=["base"])
    base = paper.edit(1, "base")
    consumer = paper.edit(2, "consumer", depends_on_id_hints=["trim"])
    select = tree._select_wave

    def inspect_before(*args):
        before, = paper.root.glob("*.before.json")
        document = json.loads(before.read_text(encoding="utf-8"))
        family = [r for r in document["candidates"] if r["node_id"] == winner.node_id]
        assert {r["branch"] for r in family} == {"R0", "R1", "R2"}
        assert all(r["status"] == "pending" and r["proposal_id"] is None for r in family)
        return select(*args)

    monkeypatch.setattr(tree, "_select_wave", inspect_before)
    reference = None
    for perm in permutations([winner, loser, base]):
        proposals, edges, hints = paper.build([(1, item) for item in (*perm, consumer)])
        assert not edges and set(hints) == {"rewrite", "base"}
        assert [p.title for p in proposals] == ["Review rewrite", "Review base"]
        document = tree.get_candidate_tree(paper.state)
        assert reference is None or reference == document
        reference = document
    rejected = {r["id_hint"]: r for r in reference["rejected_pool"]}
    assert "Overlapping" in rejected["trim"]["rejection_reason"]
    assert rejected["trim"]["lost_insight"] == "Takeaway for trim"
    assert "dependency" in rejected["consumer"]["rejection_reason"]


def test_prompt_prefix_only_valid_selected_candidates_and_no_forward_dependencies(paper):
    submitted = [
        (1, paper.edit(0, "selected", severity="high")),
        (1, paper.edit(0, "rejected", revised_text="DO NOT DISCLOSE")),
        (1, paper.edit(1, "invalid", target_quote="not in the manuscript")),
        (1, paper.edit(2, "ahead", depends_on_id_hints=["future"])),
    ]
    prompt = tree.prompt_candidates(
        paper.pipe, paper.service, paper.state, submitted, paper.gate, "general", "general", {}, 1,
    )
    assert [it.id_hint for it in prompt] == ["selected"]
    submitted.extend([
        (2, paper.edit(1, "future", depends_on_id_hints=["selected"])),
        (2, paper.edit(3, "unsafe", depends_on_id_hints=["rejected"])),
    ])
    props, edges, hints = paper.build(reversed(submitted))
    assert set(hints) == {"selected", "future"} and len(edges) == 1
    assert (edges[0].source_proposal_id, edges[0].target_proposal_id) == (props[1].id, props[0].id)
    assert all("DO NOT DISCLOSE" not in p.model_dump_json() for p in props)


def test_bundle_scope_conflicts_and_ambiguous_hints_fail_closed(paper):
    paper.gate.submitted_by_wave[1] = {n.id for n in paper.nodes[:3]}
    items = [
        paper.edit(0, "root", severity="high"),
        paper.edit(1, "conflict", depends_on_id_hints=["root"], dependency_kind="conflicts_with"),
        paper.edit(2, "partner", bundle_id="joint"),
        paper.edit(3, "other", bundle_id="joint"),
    ]
    props, edges, hints = paper.build([(1, i) for i in items])
    assert len(props) == 1 and not edges and set(hints) == {"root"}
    items = [
        paper.edit(0, "same"), paper.edit(1, "same"),
        paper.edit(2, "ambiguous", depends_on_id_hints=["same"]),
    ]
    _, edges, hints = paper.build([(1, i) for i in items])
    assert not edges and "ambiguous" not in hints


def test_revival_survives_reopen_and_never_changes_review_or_manuscript(paper):
    pid = paper.state.project.id
    svc = paper.service
    assert svc.get_candidate_tree(pid)["status"] == "empty"
    props, edges, _ = paper.build([(1, paper.edit(0, "winner", severity="high")), (1, paper.edit(0, "other"))])
    saved = svc.add_proposals(pid, props, edges)
    view = svc.get_candidate_tree(pid)
    row = next(r for r in view["rejected_pool"] if r["id_hint"] == "other")
    cid = row["candidate_id"]
    assert row["revive_as_pending_child"]
    with pytest.raises(ValueError):
        svc.revive_candidate(pid, view["selected_candidate_ids"][0])
    result = svc.revive_candidate(pid, cid, expected_version=saved.project.version)
    child = result["revived_candidate"]
    assert child["status"] == child["author_decision"] == "pending"
    assert child["parent_candidate_id"] == cid and child["proposal_id"] is None
    assert svc.revive_candidate(pid, cid)["revived_candidate"] == child
    svc.close_project(pid)
    svc.load_project(saved.project.project_dir)
    assert child in svc.get_candidate_tree(pid)["candidates"]
    assert svc.get_state(pid).proposals == saved.proposals
    assert svc.get_state(pid).project.version == saved.project.version
    stale = saved.model_copy(deep=True)
    stale.files[0].sha256 = "0" * 64
    assert tree.get_candidate_tree(stale)["status"] == "stale"
    with pytest.raises(ValueError):
        tree.revive_as_pending_child(stale, cid)


def test_stitch_appends_history_and_preserves_rejected_pool(paper):
    _, _, hints = paper.build([(1, paper.edit(0, "one")), (1, paper.edit(0, "two"))])
    initial = tree.get_candidate_tree(paper.state)
    old = next(iter(next(iter(hints.values()))))
    span = (paper.nodes[0].id, 0, len(paper.nodes[0].text))
    paper.gate.repair_spans = {old: span}
    repair = paper.edit(0, "fix", supersedes_proposal_id=old)
    props, _, _ = paper.build([(0, repair)], prior_hints={}, occupied=[span])
    latest = tree.get_candidate_tree(paper.state)
    assert {row["candidate_id"] for row in initial["candidates"]} <= {
        row["candidate_id"] for row in latest["candidates"]
    }
    assert any(r["proposal_id"] == old for r in latest["rejected_pool"])
    assert props[0].id in latest["selected_candidate_ids"]


def test_native_invalid_input_does_not_replace_latest_and_offline_is_honest(paper):
    initial = tree.record_diagnostics(paper.state)
    assert initial["selected_candidate_ids"] and not initial["rejected_pool"]
    assert {r["branch"] for r in initial["candidates"] if r["status"] == "unavailable"} == {"R1", "R2"}
    invalid = paper.edit(1, "bad", depends_on_id_hints=["unknown"])
    with pytest.raises(ValueError, match="Unknown or ambiguous dependency"):
        paper.build([(1, invalid)], strict=True)
    assert tree.get_candidate_tree(paper.state) == initial


def test_broken_winner_vacates_its_span_for_an_independent_fallback(paper):
    primary = paper.edit(0, "primary", severity="high", depends_on_id_hints=["lost"])
    fallback = paper.edit(0, "fallback", severity="low")
    lost = paper.edit(1, "lost", severity="low")
    stronger = paper.edit(1, "stronger", severity="high")
    props, edges, hints = paper.build([(1, p) for p in (lost, primary, stronger, fallback)])
    assert set(hints) == {"fallback", "stronger"}
    assert [p.title for p in props] == ["Review fallback", "Review stronger"]
    assert not edges


def test_ambiguous_hints_are_never_rebound_in_the_next_wave(paper):
    _, edges, hints = paper.build([
        (1, paper.edit(0, "ambiguous", severity="high")),
        (1, paper.edit(0, "ambiguous", severity="low", revised_text="Discarded.")),
        (2, paper.edit(2, "consumer", depends_on_id_hints=["ambiguous"])),
    ])
    assert not hints and not edges
    view = tree.get_candidate_tree(paper.state)
    assert all(r["origin"] != "submitted" for r in view["candidates"] if r["status"] == "selected")


def test_unknown_original_never_enters_the_selected_routes(paper):
    paper.build([(1, paper.edit(0, "bogus", target_quote="Not in the text."))])
    view = tree.get_candidate_tree(paper.state)
    assert not view["selected_candidate_ids"]
    assert any("Cannot locate" in r["rejection_reason"] for r in view["rejected_pool"])


def test_lost_co_requirement_cannot_invalidate_an_earlier_waves_term(paper):
    props, edges, hints = paper.build([
        (1, paper.edit(0, "term")),
        (2, paper.edit(1, "chosen", severity="high")),
        (2, paper.edit(1, "lost", dependency_kind="co_required", depends_on_id_hints=["term"])),
        (2, paper.edit(2, "valid", depends_on_id_hints=["term"])),
    ])
    assert set(hints) == {"chosen", "term", "valid"}
    assert [(e.source_proposal_id, e.target_proposal_id) for e in edges] == [(props[2].id, props[0].id)]
