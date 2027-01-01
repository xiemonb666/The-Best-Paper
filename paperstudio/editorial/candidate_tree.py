"""Persist alternatives before ranking. Only selected hints cross a wave boundary."""
from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from paperstudio.models import CandidatePreview, Dependency, ProjectState
from paperstudio.patch.export import _check_links
from paperstudio.storage import ProjectStore, _candidate_trees
from paperstudio.storage._candidate_trees import encode as _json, write_bytes as _write_bytes

BRANCHES = {"R0": "keep_original", "R1": "subtraction", "R2": "structural_rewrite"}


def _digest(value: Any) -> str:
    return hashlib.sha256(_json(value)).hexdigest()


def _source(state: ProjectState) -> str:
    return _digest(sorted((f.path, f.sha256) for f in state.files))


def _directory(state: ProjectState) -> Path:
    return _candidate_trees.directory(Path(state.project.project_dir).resolve())


def _tree(state, rows, stage):
    ordered = sorted(rows, key=lambda r: (r["wave"], r["family_id"], r["branch"], r["candidate_id"]))
    source = _source(state)
    return {
        "project_id": state.project.id, "version": state.project.version,
        "source_sha256": source, "stage": stage, "branches": dict(BRANCHES),
        "tree_id": _digest([state.project.id, state.project.version, source, stage,
                            [r["candidate_id"] for r in ordered]]),
        "status": "pending", "candidates": ordered,
    }


def _snapshot(state, tree):
    """Commit the unranked alternatives independently of the eventual decision."""
    root = _directory(state)
    _write_bytes(root / (tree["tree_id"] + ".before.json"), _json(tree))


def _publish(state, tree):
    """Attach a ranking inside its proposal transaction, before the outer COMMIT."""
    store = ProjectStore(state.project.project_dir)
    with store._transaction(write=True) as db:
        _candidate_trees.bind(db, state, tree)


def _rollback_tree(project: Path, stage: Path, record: dict) -> None:
    """Recover interrupted publications from projects predating SQLite trees."""
    for name, digest in record["aliases"].items():
        if not re.fullmatch(r"(?:latest|[0-9a-f]{64})\.json", name):
            raise ValueError("Invalid candidate tree recovery path")
        active = project / "artifacts" / "analysis" / "candidate_tree" / name
        _check_links(active)
        if digest is None:
            active.unlink(missing_ok=True)
            continue
        backup = stage / name
        _check_links(backup)
        data = backup.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("Candidate tree recovery backup digest mismatch")
        _write_bytes(active, data)


@dataclass
class ProposalBatch:
    """Hold a ranked tree in memory until every proposal has passed validation."""

    tree: dict | None = None

    def commit(self, service, state: ProjectState, proposals, dependencies=()) -> ProjectState:
        project_id = state.project.id
        store = service._store(project_id)
        with service._lock, store.atomic() as head:
            tree = self.tree
            if tree and tree["stage"] == "stitch":
                # A revival does not bump the manuscript version. Reconcile
                # acknowledged children while holding the proposal writer lock.
                current = _read(head, standalone=False)
                parents = {r["candidate_id"] for r in tree["candidates"] if r["status"] == "rejected"}
                known = {r["parent_candidate_id"] for r in tree["candidates"] if r["status"] == "pending"}
                parents.difference_update(known)
                extra = [r for r in current["candidates"] if r["status"] == "pending"
                         and r["parent_candidate_id"] in parents]
                tree = {**tree, "candidates": [*tree["candidates"], *extra]}
            saved = service.add_proposals(
                project_id, proposals, dependencies, replace=True, expected_version=state.project.version,
            )
            _publish(saved, tree or _diagnostic_tree(state, saved.proposals))
            return saved


def _view(state, tree):
    if tree is None:
        tree = {**_tree(state, [], ""), "status": "empty", "tree_id": ""}
    rows = tree["candidates"]
    tree["version"] = state.project.version
    tree["project_revision_id"] = state.project_revision_id
    if tree["source_sha256"] != _source(state):
        tree["status"] = "stale"
    revived = {r["parent_candidate_id"] for r in rows if r["status"] == "pending"}
    for row in rows:
        row["revive_as_pending_child"] = (
            tree["status"] == "selected" and row["status"] == "rejected"
            and row["candidate_id"] not in revived
        )
    tree["selected_candidate_ids"] = [r["candidate_id"] for r in rows if r["status"] == "selected"]
    tree["rejected_pool"] = [r for r in rows if r["status"] == "rejected"]
    return tree


def _read(state, *, standalone=True):
    head, tree = ProjectStore(state.project.project_dir).candidate_snapshot()
    if standalone and state._candidate_preview.payload:
        preview = json.loads(state._candidate_preview.payload)
        if preview["project_revision_id"] == state.project_revision_id and preview["version"] == state.project.version:
            tree = preview
    if (tree is None or head.project_revision_id != state.project_revision_id
            or head.project.version != state.project.version
            or [p.id for p in head.proposals] != [p.id for p in state.proposals]):
        return {**_tree(state, [], ""), "status": "empty", "tree_id": ""}
    if tree.get("project_id") != state.project.id or not re.fullmatch("[0-9a-f]{64}", tree.get("tree_id", "")):
        raise ValueError("Invalid candidate tree binding")
    return tree


def get_candidate_tree(state: ProjectState) -> dict:
    """Return the latest inspection view. Reading an unopened tree creates no files."""
    return _view(state, _read(state))


def current_tree(store: ProjectStore) -> dict:
    """Public readers see only a tree attached to the active proposal batch."""
    return _view(*store.candidate_snapshot())


def revive_as_pending_child(state: ProjectState, candidate_id: str) -> dict:
    """Request fresh review without installing a conflicting patch or reusing consent."""
    store = ProjectStore(state.project.project_dir)
    with store._transaction(write=True) as db:
        tree = _read(state, standalone=False)
        if tree["status"] != "selected" or tree["source_sha256"] != _source(state):
            raise ValueError("No current selected candidate tree")
        return _revive(db, state, tree, candidate_id)


def _revive(db, state, tree, candidate_id):
    rows = tree["candidates"]
    parent = next((r for r in rows if r["candidate_id"] == candidate_id), None)
    if not parent:
        raise KeyError(f"Unknown candidate: {candidate_id}")
    if parent["status"] != "rejected":
        raise ValueError("Only a rejected candidate can be revived")
    child = next((r for r in rows if r["parent_candidate_id"] == candidate_id and r["status"] == "pending"), None)
    if child is None:
        child = {
            **parent, "candidate_id": _digest([tree["tree_id"], "revive", candidate_id]),
            "parent_candidate_id": candidate_id, "status": "pending", "proposal_id": None,
            "author_decision": "pending", "approval_status": "proposed",
            "rejection_reason": "", "revive_as_pending_child": False,
        }
        rows.append(child)
        parent["revive_as_pending_child"] = False
        _candidate_trees.revive(db, state, tree)
    return {**_view(state, tree), "revived_candidate": child}


def _branch(kind, original, revised):
    if kind in {"keep", "scientific_gap"}:
        return "R0"
    if kind == "delete":
        return "R1"
    if kind == "replace" and revised and len(revised) < len(original):
        # Strict deletion only. Shorter paraphrases can change claims.
        tokens = iter(re.findall(r"\w+|[^\w\s]", original))
        if all(t in tokens for t in re.findall(r"\w+|[^\w\s]", revised)):
            return "R1"
    return "R2"


def _candidate(family, wave, data, *, origin="submitted"):
    original = data.get("target_quote", "")
    revised = data.get("revised_text", "")
    kind = data["kind"]
    branch = _branch(kind, original, revised)
    return {
        "candidate_id": _digest([family, wave, origin, data]), "parent_candidate_id": None,
        "family_id": family, "wave": wave, "branch": branch, "strategy": BRANCHES[branch],
        "kind": kind, "origin": origin, "title": data.get("title", ""),
        "id_hint": data.get("id_hint", ""), "node_id": data.get("node_id", ""),
        "target_quote": original, "revised_text": revised if branch != "R0" else original,
        "status": "pending", "rejection_reason": "", "revive_as_pending_child": False,
        "lost_insight": next((data[k] for k in (
            "reader_takeaway_after", "scientific_charm_hook", "what_changed_summary",
            "reader_misconception", "how_revised", "why_hard_to_read", "title", "target_quote",
        ) if data.get(k, "").strip()), BRANCHES[branch]),
        "depends_on_id_hints": sorted(set(data.get("depends_on_id_hints", []))),
        "proposal_id": None, "submission": data,
    }


def _complete_families(rows):
    """Expose all three routes. Never invent prose for an absent rewrite."""
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["family_id"]].append(row)
    for family, alternatives in grouped.items():
        first = min(alternatives, key=lambda r: (r["wave"], r["candidate_id"]))
        existing = {r["branch"] for r in alternatives}
        for branch, kind, title in (
            ("R0", "keep", "Keep the original wording"),
            ("R1", "delete", "Remove the targeted passage"),
            ("R2", "replace", "No structural rewrite submitted"),
        ):
            if branch in existing:
                continue
            baseline = _candidate(family, first["wave"], {
                "kind": kind, "node_id": first["node_id"], "target_quote": first["target_quote"],
                "title": title,
            }, origin="counterfactual")
            if (branch == "R2" or not first.get("grounded", True)
                    or (not first["target_quote"].strip() and branch == "R1")):
                baseline.update(status="unavailable", rejection_reason="No grounded alternative submitted")
            rows.append(baseline)


def _reject(row, reason):
    row.update(status="rejected", rejection_reason=reason, revive_as_pending_child=True)


def _finish_baselines(rows):
    winners = {r["family_id"] for r in rows if r["status"] == "selected"}
    for row in rows:
        if row["origin"] != "counterfactual" or row["status"] != "pending" or row["parent_candidate_id"]:
            continue
        if row["branch"] == "R0" and row["family_id"] not in winners:
            row["status"] = "selected"
        elif row["branch"] == "R0":
            _reject(row, "A submitted alternative was selected for review")
        else:
            _reject(row, "Deletion is a review-only counterfactual without a submitted rationale")


def _priority(entry):
    """Prefer the most severe issue, then fewer prerequisites and less invasive edits."""
    row, _, _ = entry
    data = row["submission"]
    return (
        {"high": 0, "medium": 1, "low": 2}.get(data.get("severity"), 3),
        len(row["depends_on_id_hints"]), row["branch"], row["id_hint"], row["candidate_id"],
    )


def _select_wave(entries, previous, occupied):
    """Resolve edges against the complete submitted namespace, never against winners."""
    from .pipeline import _SpanIndex

    local = defaultdict(set)
    bundles = defaultdict(list)
    required_by = defaultdict(set)
    conflicts = defaultdict(set)
    edges = []
    failed = {}
    for cid, (row, prop, spans) in entries.items():
        if row["id_hint"]:
            local[row["id_hint"]].add(cid)
        if bundle := row["submission"].get("bundle_id"):
            bundles[bundle].append(cid)
        if prop is None:
            failed[cid] = spans
    for members in bundles.values():
        for cid in members[1:]:
            required_by[members[0]].add(cid)
            required_by[cid].add(members[0])
    for hint, definitions in local.items():
        if len(definitions) > 1:
            # Filtering an ambiguous namespace down to the winning span would
            # make the same hint silently mean something else in later waves.
            for cid in definitions:
                failed.setdefault(cid, f"Ambiguous proposal id_hint: {hint}")
    for cid, (row, prop, _) in entries.items():
        if prop is None:
            continue
        data = row["submission"]
        kind = data["dependency_kind"]
        for hint in row["depends_on_id_hints"]:
            targets = local.get(hint) or previous.get(hint, set())
            if len(targets) != 1:
                failed[cid] = f"Unknown or ambiguous dependency: {hint}"
                continue
            target = next(iter(targets))
            if target == cid:
                failed[cid] = f"Self-dependency: {hint}"
                continue
            if kind == "conflicts_with":
                if target not in entries:
                    failed[cid] = f"Conflicts with a prior selection: {hint}"
                conflicts[cid].add(target)
                conflicts[target].add(cid)
            else:
                required_by[target].add(cid)
                if kind == "co_required" and target in entries:
                    # A later losing candidate cannot invalidate an earlier
                    # committed wave or other consumers of that wave's hint.
                    required_by[cid].add(target)
            edges.append((cid, target, hint))

    def propagate():
        queue = deque(sorted(failed))
        while queue:
            dropped = queue.popleft()
            for dependent in sorted(required_by[dropped]):
                if dependent not in failed:
                    failed[dependent] = "Incomplete dependency or atomic bundle"
                    queue.append(dependent)

    propagate()
    ranked = sorted(entries.values(), key=_priority)
    while True:
        winners = set()
        index = _SpanIndex()
        excluded = dict(failed)
        for row, _, spans in ranked:
            cid = row["candidate_id"]
            if cid in failed:
                continue
            if winners & conflicts[cid]:
                failed[cid] = "Conflicts with a selected candidate"
            elif any(occupied.overlaps(s) or index.overlaps(s) for s in spans):
                failed[cid] = "Overlapping edit with a higher-ranked candidate"
            else:
                winners.add(cid)
                for span in spans:
                    index.add(*span, cid)
        propagate()
        broken = winners.intersection(failed)
        if not broken:
            break
        # A former winner's prerequisite lost its own contest. Vacate the
        # winner's span and let any remaining independent alternative compete.
        failed = {**excluded, **{cid: failed[cid] for cid in broken}}
        propagate()
    for cid, (row, prop, spans) in entries.items():
        if cid in failed:
            _reject(row, failed[cid])
        else:
            row.update(status="selected", proposal_id=cid)
            prop.id = cid
            for span in spans:
                occupied.add(*span, cid)
            if row["id_hint"]:
                previous.setdefault(row["id_hint"], set()).add(cid)
    dependencies = []
    for source, target, hint in sorted(edges):
        if source not in winners or (target in entries and target not in winners):
            continue
        data = entries[source][0]["submission"]
        dependencies.append(Dependency(
            source_proposal_id=source, target_proposal_id=target, kind=data["dependency_kind"],
            term=data.get("dependency_term") or None, reason=f"{data['dependency_kind']}: {hint}",
        ))
    return dependencies


def _inventory(state, items, stage):
    from .pipeline import _locate_quote_in_node

    nodes = {n.id: n for n in state.nodes}
    submissions = {}
    source = _source(state)
    for wave, item in items:
        data = item.model_dump(mode="json", round_trip=True)
        data["depends_on_id_hints"] = sorted(set(item.depends_on_id_hints))
        node = nodes.get(item.node_id)
        span = _locate_quote_in_node(node, item.target_quote) if node else None
        family = _digest([source, stage, item.node_id, span, " ".join(item.target_quote.split())])
        row = _candidate(family, wave, data)
        row["grounded"] = bool(node and item.target_quote.strip() and (
            node.text[span[0]:span[1]].split() == item.target_quote.split()
        ))
        key = row["candidate_id"]
        if key in submissions:
            submissions[key][0]["copies"] += 1
        else:
            row["copies"] = 1
            submissions[key] = (row, item)
    rows = [r for r, _ in submissions.values()]
    _complete_families(rows)
    return rows, submissions


def build_proposals(
    pipeline, service, state, items, gate, warnings, ptype, domain, claims_by_node_ai,
    citation_findings=(), *, strict=False, prior_hints=None, occupied=(), batch=None, _prompt_wave=None,
):
    """Rank submitted alternatives and return only grounded proposals and their own edges."""
    from .pipeline import _SpanIndex

    stage = "stitch" if prior_hints is not None else "stage5"
    rows, submissions = _inventory(state, items, stage)
    prior_rows = []
    if stage == "stitch":
        prior = _read(state, standalone=batch is None)
        if prior["source_sha256"] == _source(state) and prior["status"] == "selected":
            prior_rows = prior["candidates"]
    tree = _tree(state, prior_rows + rows, stage)
    if rows and _prompt_wave is None:
        _snapshot(state, tree)

    ordered = [(r["wave"], item) for r, item in sorted(submissions.values(), key=lambda pair: (
        pair[0]["wave"], pair[0]["candidate_id"],
    ))]
    collected = {}
    # Use the same approval, freeze, source, and operation checks as the normal pipeline.
    pipeline._materialize_proposals(
        service, state, ordered, gate, [], ptype, domain, claims_by_node_ai,
        occupied=occupied, collect=collected,
    )
    waves = defaultdict(dict)
    for cid, (row, item) in sorted(submissions.items()):
        wave = row["wave"]
        prop, spans = collected.get((wave, id(item)), (None, "Failed source or approval checks"))
        waves[wave][cid] = (row, prop, spans)

    hints = {h: set(ids) for h, ids in (prior_hints or {}).items()}
    dependencies = []
    occupied_waves = _SpanIndex()
    proposals = []
    selected_items = []
    for wave, entries in sorted(waves.items()):
        dependencies.extend(_select_wave(entries, hints, occupied_waves))
        for row, prop, _ in sorted(entries.values(), key=_priority):
            if row["status"] == "selected":
                proposals.append(prop)
                if wave == _prompt_wave:
                    selected_items.append(submissions[row["candidate_id"]][1])
            else:
                warnings.append(f"{row['id_hint']}: {row['rejection_reason']}")

    if strict:
        # A skipped Gate 1 span and its dependants are expected filtering, not
        # malformed native input. Invalid anchors and dangling edges still fail closed.
        for row, _ in sorted(submissions.values(), key=lambda pair: pair[0]["candidate_id"]):
            reason = row["rejection_reason"]
            if reason and not reason.startswith((
                "Unapproved", "Incomplete dependency", "Overlapping edit", "Conflicts with",
            )):
                raise ValueError(f"{row['id_hint']}: {reason}")
    if _prompt_wave is not None:
        return selected_items
    if rows:
        superseded = {p.supersedes_proposal_id for p in proposals if p.supersedes_proposal_id}
        for row in prior_rows:
            if row["status"] == "selected" and row["proposal_id"] in superseded:
                _reject(row, "Superseded by a selected coherence edit")
        _finish_baselines(rows)
    if citation_findings:
        reviewed = defaultdict(list)
        for entries in waves.values():
            for row, prop, spans in entries.values():
                if row["status"] == "selected" and prop.issue_dimension == "citation_rigor":
                    for node, start, end in spans:
                        reviewed[node].append((start, end))
        findings = [f for f in citation_findings if not any(
            lo <= f["char_start"] and hi >= f["char_end"] for lo, hi in reviewed[f["node_id"]]
        )]
        gaps, _, _ = pipeline._materialize_proposals(
            service, state, [], gate, warnings, ptype, domain, claims_by_node_ai, findings,
        )
        proposals.extend(gaps)
    order = {n.id: i for i, n in enumerate(state.nodes)}
    proposals.sort(key=lambda p: (
        order[p.source_anchors[0].node_id], p.source_anchors[0].char_start, p.id,
    ))
    if batch is not None:
        batch.tree = tree if rows else None
    elif rows:
        # Standalone ranking has no proposal submission. Preserve its inspection API.
        preview = _json({**tree, "project_revision_id": state.project_revision_id, "status": "selected"})
        state._candidate_preview = CandidatePreview(preview)
        proposals = _candidate_trees.RankedProposals(proposals, preview)
    elif not prior_rows:
        record_diagnostics(state, proposals)
    return proposals, dependencies, hints


def prompt_candidates(pipeline, service, state, items, gate, ptype, domain, claims_by_node_ai, index):
    """Reconstruct the exact prefix decisions, without admitting future-wave prerequisites."""
    return build_proposals(
        pipeline, service, state, items, gate, [], ptype, domain, claims_by_node_ai, _prompt_wave=index,
    )


def _diagnostic_tree(state: ProjectState, proposals=()) -> dict:
    """Represent offline diagnostics as read-only choices, without synthesizing edits."""
    nodes = {n.id: n for n in state.nodes}
    rows = []
    source = _source(state)
    for prop in proposals:
        anchor = next(iter(prop.source_anchors), None)
        node = nodes.get(anchor.node_id) if anchor else None
        if not node:
            continue
        lo = anchor.char_start - node.anchor.char_start
        hi = anchor.char_end - node.anchor.char_start
        kind = prop.kind if prop.suggested_ops or prop.kind == "scientific_gap" else "keep"
        row = _candidate(_digest([source, node.id, lo, hi]), 0, {
            "kind": kind,
            "title": prop.title, "id_hint": prop.id, "node_id": node.id,
            "target_quote": node.text[lo:hi], "revised_text": prop.actual_replacement_text or "",
            "how_revised": prop.how_revised, "reader_takeaway_after": prop.reader_takeaway_after,
        }, origin="diagnostic")
        rows.append(row)
    if not rows:
        rows.append(_candidate(source, 0, {
            "kind": "keep", "title": "Keep the original manuscript", "target_quote": "",
        }, origin="diagnostic"))
    _complete_families(rows)
    tree = _tree(state, rows, "diagnostics")
    _snapshot(state, tree)
    for row in rows:
        if row["origin"] == "diagnostic":
            row.update(status="selected", proposal_id=row["id_hint"] or None)
    _finish_baselines(rows)
    return tree


def record_diagnostics(state: ProjectState, proposals=()) -> dict:
    tree = _diagnostic_tree(state, proposals)
    tree.update(status="selected", project_revision_id=state.project_revision_id)
    state._candidate_preview = CandidatePreview(_json(tree))
    return _view(state, tree)
