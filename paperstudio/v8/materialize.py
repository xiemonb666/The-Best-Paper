"""Materialize one decision snapshot and audit the actual revised reading order."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from hashlib import sha256
from itertools import accumulate
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

from paperstudio.guard import guard_change
from paperstudio.ingest import SourceMap, ingest
from paperstudio.models import (
    AlignmentEdge, Anchor, BidirectionalClaimAudit, CandidateFingerprint, ClaimDisposition,
    ExpositionPlan, PatchOp, ProjectState, StructuralNode, ValidationCheck, ValidationReport,
)
from paperstudio.patch import PatchError, PatchResult, apply_reverse
from paperstudio.patch.engine import Mode, SharedPolicy, effective_ops, validate_span
from paperstudio.patch.export import _check_links, compile_latex_to_pdf, validated_source_paths
from .fingerprint import compute_candidate_fingerprint

if TYPE_CHECKING:
    from paperstudio.service import PaperStudioService
    from .compiler import CompiledPlanResult


@dataclass
class MaterializedRevision:
    nodes: list[StructuralNode]
    merged: dict[str, bytes]
    reverse_ops: list[PatchOp]
    reverse_verified: bool
    fingerprint: CandidateFingerprint
    validation: ValidationReport
    claim_audit: BidirectionalClaimAudit
    alignment_edges: list[AlignmentEdge]
    warnings: list[str]
    compiler_status: str = "not_requested"
    compiler_log: str = ""
    compiled_pdf: bytes | None = None

    @property
    def compiled_pdf_sha256(self) -> str | None:
        return self.fingerprint.rendered_pdf_hash


def _fingerprint(state: ProjectState, patch: PatchResult, mode: Mode, policy: SharedPolicy,
                 compile_pdf: bool, pdf: bytes | None, plan: ExpositionPlan | None,
                 edges: list[AlignmentEdge]) -> CandidateFingerprint:
    from paperstudio.service import _closure, _requirements

    # Preserve proposal order even when two different subsets emit identical bytes.
    selected = [p for p in state.proposals if p.id in patch.selected_ids]
    required = _requirements(state)
    closure = {p.id: sorted(_closure(required, p.id)) for p in selected}
    relevant = {pid for group in closure.values() for pid in group}
    dependencies = [edge for edge in state.dependencies if edge.source_proposal_id in relevant
                    or edge.target_proposal_id in relevant]
    operations = [(p.id, p.status, p.kind, p.claim_ids, effective_ops(p)) for p in selected]
    anchors = [(p.id, p.move_position, p.source_anchors,
                [(op.anchor, op.target_anchor) for op in effective_ops(p)]) for p in selected]
    files = sorted(state.files, key=lambda f: f.path)
    return compute_candidate_fingerprint(
        source_manifest={"files": files, "companion_pdf": state.companion_pdf_sha256,
                         "claim_ledger": state.claims},
        patch_ops=operations, anchors={"proposals": anchors, "alignment": edges},
        dependency_closure={"required": closure, "edges": dependencies, "plan": plan},
        materialized_files={f.path: patch.merged[f.id] for f in files},
        build_config={"format": state.project.format, "entrypoint": state.project.entrypoint,
                      "compile_pdf": compile_pdf, "mode": mode, "shared_policy": policy},
        rendered_pdf=pdf,
    )


def _render_record(state: ProjectState, mode: Mode, policy: SharedPolicy) -> Path:
    path = Path(state.project.project_dir) / "artifacts" / "v8" / f"{mode}-{policy}.json"
    _check_links(path)
    return path


def _record_render(service, state, mode, policy, revision):
    """Bind the latest evaluated output to immutable bytes across service restarts."""
    store = service._store(state.project.id)
    if revision.compiled_pdf is not None:
        store._put_object(revision.compiled_pdf_sha256, revision.compiled_pdf)
    record = _render_record(state, mode, policy)
    record.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=record.parent) as temp:
        staged = Path(temp) / "fingerprint.json"
        staged.write_text(revision.fingerprint.model_dump_json(), encoding="utf-8")
        with service._lock:
            service._current(state.project.id, state.project.version)
            staged.replace(record)


def _reviewed_pdf(service, state, policy, candidate_hash: str) -> bytes | None:
    """A later evaluation supersedes the old rendering, even for the same TeX."""
    record = _render_record(state, "accepted", policy)
    if not record.is_file():
        return None
    latest = CandidateFingerprint.model_validate_json(record.read_bytes())
    if latest.candidate_hash != candidate_hash or not latest.rendered_pdf_hash:
        return None
    data = service._store(state.project.id).read_object(latest.rendered_pdf_hash)
    if sha256(data).hexdigest() != latest.rendered_pdf_hash:
        raise ValueError("Stored rendering does not match the reviewed PDF")
    return data


def _reparse(state: ProjectState, patch: PatchResult, root: Path, paths: dict[str, Path]):
    for fid, relative in paths.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(patch.merged[fid])
    entry = Path(state.project.entrypoint)
    if entry not in paths.values():
        raise PatchError("invalid_entrypoint", str(entry))
    fresh = ingest(root / entry)
    # Rebind physical files by validated path and occurrence ordinal. Node IDs
    # and parent links stay in the new tree.
    original = {f.path: f for f in state.files}
    ids, occurrences = {}, {}
    for f in fresh.files:
        old = original.get(f.path)
        if old is None or fresh.objects[f.id] != patch.merged[old.id]:
            raise PatchError("reingest_mismatch", f.path)
        ids[f.id] = old.id
        for i, occurrence in enumerate(f.occurrence_ids):
            occurrences[occurrence] = (old.occurrence_ids[i] if i < len(old.occurrence_ids)
                                       else f"{old.id}:{i + 1}")
    for node in fresh.nodes:
        a = node.anchor
        a.source_file_id = ids[a.source_file_id]
        a.occurrence_id = occurrences.get(a.occurrence_id, a.occurrence_id)
    return fresh.nodes, fresh.warnings


def _norm(text: str) -> str:
    return " ".join(text.split())


def _intersects(a: Anchor, b: Anchor) -> bool:
    return (a.source_file_id == b.source_file_id and a.char_start < b.char_end
            and b.char_start < a.char_end
            and (not a.occurrence_id or not b.occurrence_id or a.occurrence_id == b.occurrence_id))


class _Lineage:
    """Join original and fresh nodes through physical patches, never a global text search."""

    def __init__(self, state: ProjectState, revised: list[StructuralNode],
                 patch: PatchResult | None, edges: Iterable[AlignmentEdge]):
        self.targets: dict[str, list[StructuralNode]] = defaultdict(list)
        self.sources: dict[str, list[StructuralNode]] = defaultdict(list)
        self.moved: set[str] = set()
        by_file = defaultdict(list)
        by_id = {n.id: n for n in state.nodes}
        for n in revised:
            by_file[n.anchor.source_file_id].append(n)
        starts, ends = {}, {}
        for fid, nodes in by_file.items():
            nodes.sort(key=lambda n: n.anchor.char_start)
            starts[fid] = [n.anchor.char_start for n in nodes]
            ends[fid] = list(accumulate((n.anchor.char_end for n in nodes), max))

        def link(source, fid, lo, hi, occurrence="", moved=False):
            if lo >= hi or fid not in by_file:
                return
            for n in by_file[fid][bisect_right(ends[fid], lo):bisect_left(starts[fid], hi)]:
                if n.anchor.char_end <= lo or (occurrence and n.anchor.occurrence_id != occurrence):
                    continue
                if n not in self.targets[source.id]:
                    self.targets[source.id].append(n)
                    self.sources[n.id].append(source)
                if moved:
                    self.moved.add(source.id)

        edits = patch.edits if patch else {}
        edges = list(edges)
        mapped_moves = {a.node_id for e in edges if e.relation_type == "MOVE_EXACT"
                        for a in e.source_anchors if a.node_id}
        insertions = defaultdict(list)
        for fid, group in edits.items():
            for edit in group:
                if edit.insert:
                    insertions[edit.proposal_id].append((fid, edit))
        for old in state.nodes:
            a = old.anchor
            fid = a.source_file_id
            cursor, delta = a.char_start, 0
            for edit in edits.get(fid, ()):
                if edit.end <= a.char_start:
                    delta = edit.out_end - edit.end
                    continue
                if edit.start >= a.char_end:
                    break
                link(old, fid, cursor + delta, edit.start + delta, a.occurrence_id)
                if edit.text:
                    link(old, fid, edit.out_start, edit.out_end, a.occurrence_id)
                elif edit.start <= a.char_start and a.char_end <= edit.end and old.id not in mapped_moves:
                    for dest, ins in insertions[edit.proposal_id]:
                        pos = ins.text.find(old.text)
                        if pos >= 0:
                            lo = ins.out_start + pos
                            link(old, dest, lo, lo + len(old.text), ins.anchor.occurrence_id, True)
                cursor = max(cursor, edit.end)
                delta = edit.out_end - edit.end
            link(old, fid, cursor + delta, a.char_end + delta, a.occurrence_id)
        for edge in edges:
            if edge.relation_type in {"PREVIEW_EXISTING_RESULT", "INSERT_VERIFIED_BRIDGE"}:
                # An additional occurrence does not consume the original claim.
                continue
            for anchor in edge.source_anchors:
                owner = by_id.get(anchor.node_id)
                owners = [owner] if owner else state.nodes
                for old in owners:
                    if _intersects(old.anchor, anchor):
                        occurrence = (old.anchor.occurrence_id
                                      if old.anchor.source_file_id == edge.revised_file_id else "")
                        link(old, edge.revised_file_id, edge.revised_char_start, edge.revised_char_end,
                             occurrence, moved=edge.relation_type == "MOVE_EXACT")
        for group in self.targets.values():
            group.sort(key=lambda n: n.order_index)
        for group in self.sources.values():
            group.sort(key=lambda n: n.order_index)


_ASSUMPTION = re.compile(
    r"\b(?:assum(?:e[ds]?|ing|ptions?)|suppose|let|given|provided that|hypothes[ei]s)\b|假设|设定", re.I,
)
_ANAPHORA = re.compile(
    r"\b(?:(?:this|these|those|that|the (?:above|preceding|previous|last)) "
    r"(?:assumptions?|conditions?|hypothes[ei]s|results?|bounds?|definitions?|lemmas?|theorems?)"
    r"|(?:assumptions?|conditions?|hypothes[ei]s|results?|bounds?|definitions?|lemmas?|theorems?) "
    r"(?:above|just stated)|as (?:shown|defined|assumed) above)\b|上述(?:假设|条件|结果)|在此假设下", re.I,
)
_SIGNPOST = re.compile(
    r"(?:(?:we|I) (?:now |next )?(?:begin|start|continue|end|conclude|finish|proceed)(?: here)?"
    r"|(?:an?|the) [a-z-]+|(?:first|next|finally|in summary|in conclusion))[.!:]?", re.I,
)
_SCIENCE = re.compile(
    r"\d|\\(?:cite\w*|ref|eqref)\b|\[@|\$|\b(?:all|every|always|never|only|some|none|no|not|"
    r"is|are|was|were|can|cannot|must|may|will|has|have|does|yields?|achieve\w*|"
    r"prov(?:e[ds]?|ing)|demonstrate\w*|show\w*|outperform\w*|improv\w*|reduc\w*|"
    r"increas\w*|decreas\w*|caus\w*|enabl\w*|converg\w*|guarantee\w*|significant\w*|"
    r"faster|slower|higher|lower|better|worse|optimal|holds?|requires?|sufficient|necessary)\b"
    r"|证明|显著|收敛|优于|导致|增加|降低|提高", re.I,
)


def _context_checks(state, revised, lineage):
    """Track what a backward reference actually points to, including unchanged consumers."""
    def referents(nodes):
        previous = assumption = None
        refs = {}
        for node in nodes:
            if node.type in {"other", "comment", "code"}:
                continue
            match = _ANAPHORA.search(node.text)
            if match:
                is_assumption = re.search("assum|condition|hypothes|假设|条件", match[0], re.I)
                refs[node.id] = (assumption or previous) if is_assumption else previous
            elif node.type == "assumption" or _ASSUMPTION.search(node.text):
                assumption = node
            previous = node
        return refs

    for old in state.nodes:
        if old.id in lineage.moved and not any(
            _norm(old.text) == _norm(n.text) for n in lineage.targets[old.id]
        ):
            yield ValidationCheck(
                code="relocation_boundary", status="BLOCK", anchor=old.anchor,
                message="The moved block no longer has a separate boundary in the revised manuscript.",
            )
    old_refs, new_refs = referents(state.nodes), referents(revised)
    for node in revised:
        if node.id not in new_refs:
            continue
        actual = new_refs[node.id]
        sources = [s for s in lineage.sources[node.id] if s.id in old_refs]
        for source in sources or [None]:
            expected = old_refs.get(source.id) if source else None
            if expected and actual and actual in lineage.targets[expected.id] and (
                _norm(expected.text) == _norm(actual.text)
            ):
                continue
            if source and not expected and not actual and source.id not in lineage.moved:
                continue
            yield ValidationCheck(
                code="contextual_relocation", status="BLOCK", anchor=node.anchor,
                message="The revised reading order changed or detached a referenced prerequisite.",
                details={"previous": expected.id if expected else None,
                         "current": actual.id if actual else None},
            )


def _scientific(node: StructuralNode) -> bool:
    # Unknown prose can make assertions without numbers or familiar predicates.
    # Keep multiword statements open for review even outside the term lexicon.
    prose = node.type in {"paragraph", "abstract", "list"} and not _SIGNPOST.fullmatch(_norm(node.text))
    return (node.type in {"theorem", "lemma", "corollary", "proposition", "equation",
                          "assumption", "definition", "proof", "table", "figure"}
            or (prose and (len(node.text.split()) > 1 or re.search(r"[一-鿿]{3,}", node.text) is not None))
            or bool(_SCIENCE.search(node.text) or _ASSUMPTION.search(node.text)))


def _joined(nodes):
    return _norm(" ".join(n.text for n in nodes))


def _equivalent(source, revised, latex):
    """Conservative surface proof. The absence of a guard finding is insufficient."""
    if not source or not revised:
        return False
    if source == revised:
        return True
    # Only whitespace and sentence-terminal punctuation may change without
    # independent evidence. Preserve case, sign, subscript and token order.
    return (source.rstrip(".。") == revised.rstrip(".。")
            and guard_change(source, revised, is_latex=latex).status == "PASS")


def audit_bidirectional_claims(
    state: ProjectState, revised_nodes: list[StructuralNode], *, patch: PatchResult | None = None,
    originals: dict[str, bytes] | None = None, alignment_edges: Iterable[AlignmentEdge] = (),
    _lineage: _Lineage | None = None,
) -> BidirectionalClaimAudit:
    """Check the ledger and unregistered scientific text in both directions.

    A new result requires a verified, site-specific claim with independent
    evidence. Ambiguous paraphrases remain open for adjudication.
    """
    edges = list(alignment_edges)
    graph = _lineage or _Lineage(state, revised_nodes, patch, edges)
    latex = state.project.format == "latex"
    before, after = [], []
    accounted, corrections = set(), {}
    by_id = {n.id: n for n in state.nodes}

    def owners(anchors):
        found = {}
        for a in anchors:
            named = by_id.get(a.node_id)
            for node in [named] if named else state.nodes:
                if _intersects(a, node.anchor) and a.source_sha256 == node.anchor.source_sha256:
                    found[node.id] = node
        return sorted(found.values(), key=lambda n: n.order_index)

    def evidence_text(a):
        if originals is not None and a.source_file_id in originals:
            raw = originals[a.source_file_id][a.byte_start:a.byte_end]
            return _norm(raw.decode("utf-8", errors="replace"))
        return _joined(owners([a]))

    def supported_copy(node):
        """An inserted preview must cite a retained, exact source at its actual output location."""
        a, text = node.anchor, _norm(node.text)
        candidates = []
        claim_ids = set()
        for edge in edges:
            if (edge.revised_file_id == a.source_file_id and edge.revised_char_start == a.char_start
                    and edge.revised_char_end == a.char_end):
                if edge.relation_type == "PREVIEW_EXISTING_RESULT":
                    candidates.extend(edge.source_anchors)
                claim_ids.update(edge.claim_ids)
        if patch:
            contributing = {e.proposal_id for e in patch.edits.get(a.source_file_id, ())
                            if e.insert and e.out_start <= a.char_start and e.out_end >= a.char_end}
            for p in state.proposals:
                if p.id in contributing:
                    claim_ids.update(p.claim_ids)
        for c in state.claims:
            if c.id in claim_ids and c.verified and c.evidence_source != "model" and _norm(c.text) == text:
                candidates.extend(c.anchors)
                candidates.extend(r.evidence_anchor for r in c.relations if r.evidence_anchor)
        return [s for s in candidates if evidence_text(s) == text and any(
            copy.id != node.id and _norm(copy.text) == text
            for original in owners([s]) for copy in graph.targets[original.id]
        )]

    def disposition(old, new):
        if not new:
            return "UNVERIFIABLE"
        source, revised = _joined(old), _joined(new)
        if not _equivalent(source, revised, latex):
            if len(new) == 1 and source and source in revised and (
                _joined(graph.sources[new[0].id]) == revised
            ):
                return "MERGED"
            return "UNVERIFIABLE"
        if any(n.id in graph.moved for n in old):
            return "RELOCATED"
        if len(new) > len(old):
            return "SPLIT"
        if len(new) < len(old):
            return "MERGED"
        return "PRESERVED_EXACT" if [n.text for n in old] == [n.text for n in new] else "PRESERVED_EQUIVALENT"

    for claim in state.claims:
        evidence = [r.evidence_anchor for r in claim.relations if r.evidence_anchor]
        anchors = claim.anchors or evidence
        old = owners(anchors)
        accounted.update(n.id for n in old)
        matches = {n.id: n for source in old for n in graph.targets[source.id]}
        new = sorted(matches.values(), key=lambda n: n.order_index)
        kind = disposition(old, new)
        statement = _norm(claim.text)
        if claim.verified and claim.evidence_source != "model" and statement and old:
            if statement not in _joined(old):
                # A known erratum is unresolved even if the original bytes survived.
                supported = any(
                    statement == evidence_text(a) and not any(_intersects(a, b) for b in claim.anchors)
                    and any(statement in _joined(graph.targets[n.id]) for n in owners([a]))
                    for a in evidence
                )
                if supported and statement == _joined(new):
                    kind = "EVIDENCE_CORRECTED"
                    for n in new:
                        corrections[n.id] = (claim.id, evidence)
                else:
                    kind = "CONTRADICTION_UNRESOLVED"
        before.append(ClaimDisposition(
            claim_id=claim.id, disposition=kind, source_anchors=anchors,
            revised_anchors=[n.anchor for n in new],
        ))

    # Include lost scientific paragraphs even if the ledger was only partial.
    for old in state.nodes:
        if old.id in accounted or not _scientific(old) or old.metadata.get("pdf_role") == "comparison":
            continue
        new = graph.targets[old.id]
        if len(new) == 1 and old.text == new[0].text and old.id not in graph.moved:
            continue
        before.append(ClaimDisposition(
            claim_id=f"source:{old.id}", disposition=disposition([old], new),
            source_anchors=[old.anchor], revised_anchors=[n.anchor for n in new],
        ))

    for node in revised_nodes:
        old = graph.sources[node.id]
        if len(old) == 1 and old[0].text == node.text and old[0].id not in graph.moved:
            continue
        if not _scientific(node) and not any(n.id in accounted for n in old):
            continue
        key = f"revised:{node.order_index}"
        anchors = [n.anchor for n in old]
        kind = disposition(old, [node])
        if node.id in corrections:
            key, anchors = corrections[node.id]
            kind = "EVIDENCE_CORRECTED"
        elif not old and (support := supported_copy(node)):
            anchors, kind = support, "PRESERVED_EXACT"
        elif len(old) == 1 and len(graph.targets[old[0].id]) > 1:
            kind = disposition(old, graph.targets[old[0].id])
        if kind == "UNVERIFIABLE":
            kind = "UNSUPPORTED_ADDITION"
        after.append(ClaimDisposition(
            claim_id=key, disposition=kind, source_anchors=anchors, revised_anchors=[node.anchor],
        ))
    return BidirectionalClaimAudit(
        original_claim_dispositions=before, revised_assertion_support=after, certified=True,
    )


def _plan_checks(plan: ExpositionPlan, edges, state, revised, graph, patch, originals):
    """Resolve prerequisites in expanded order, including cross-file inputs."""
    locations = defaultdict(list)
    by_node = {n.id: n.anchor for n in state.nodes}
    maps = {}

    def source_text(a):
        if a.source_file_id not in maps:
            maps[a.source_file_id] = SourceMap(originals[a.source_file_id])
        source = maps[a.source_file_id]
        validate_span(source, a)
        return source.text[a.char_start:a.char_end]

    def untouched(a):
        return not any(e.start < a.char_end and e.end > a.char_start
                       for e in patch.edits.get(a.source_file_id, ()))

    def replaced(a, body):
        if body is None:
            return False
        if body == source_text(a):
            return untouched(a)
        return any(e.start == a.char_start and e.end == a.char_end
                   and e.text.replace("\r\n", "\n") == body.replace("\r\n", "\n")
                   for e in patch.edits.get(a.source_file_id, ()))

    if any(k in by_node and a != by_node[k] for k, a in plan.source_atoms.items()):
        yield ValidationCheck(code="plan_mismatch", status="BLOCK", message="Ambiguous source aliases.")
        return
    atoms = {**by_node, **plan.source_atoms}
    for key, a in atoms.items():
        owners = [a.node_id] if a.node_id in by_node else [
            n.id for n in state.nodes if _intersects(a, n.anchor)
        ]
        locations[key] = [n.order_index for uid in owners for n in graph.targets[uid]]
    blocks = [*plan.blocks, *(b for s in plan.sections for b in s.blocks)]
    for edge in edges:
        bid = edge.edge_id.removeprefix(plan.plan_id + ":").rsplit(":", 1)[0]
        locations[bid].extend(
            n.order_index for n in revised if n.anchor.source_file_id == edge.revised_file_id
            and n.anchor.char_start < edge.revised_char_end and edge.revised_char_start < n.anchor.char_end
        )
    for block in blocks:
        destination = block.destination_anchor
        if isinstance(destination, str):
            destination = atoms.get(destination)
        sources = [atoms.get(key) for key in block.source_atom_ids]
        if any(a is None for a in sources) or (not sources and block.operation != "INSERT_VERIFIED_BRIDGE"):
            yield ValidationCheck(code="plan_mismatch", status="BLOCK",
                                  message=f"Unknown source in output block {block.block_id}.")
            continue
        try:
            texts = [source_text(a) for a in sources]
            if destination:
                source_text(destination)
        except (KeyError, ValueError):
            yield ValidationCheck(code="plan_mismatch", status="BLOCK",
                                  message=f"Stale or invalid span in output block {block.block_id}.")
            continue
        if block.operation in {"KEEP", "RETAIN_PROTECTED_SOURCE"}:
            matched = all(untouched(a) for a in sources)
        elif block.operation == "MOVE_EXACT":
            matched = all(replaced(a, "") for a in sources)
        elif block.operation == "MERGE_WITH_PROVENANCE":
            body = block.generated_prose if block.generated_prose is not None else " ".join(texts)
            matched = (len(sources) > 1 and replaced(sources[0], body)
                       and all(replaced(a, "") for a in sources[1:]))
        elif block.operation in {"REPHRASE", "SPLIT_AT_SAFE_BOUNDARY"}:
            matched = len(sources) == 1 and replaced(sources[0], block.generated_prose)
        else:
            matched = True
        if not matched:
            yield ValidationCheck(code="plan_mismatch", status="BLOCK",
                                  message=f"Source operations for {block.block_id} differ from the plan.")
            continue
        insertion = None
        if destination or block.operation in {"MOVE_EXACT", "INSERT_VERIFIED_BRIDGE", "PREVIEW_EXISTING_RESULT"}:
            # Compare the actual insertion point in immutable coordinates. Relative
            # order alone cannot distinguish two earlier destinations in one section.
            if destination:
                point = destination.char_start if block.position == "before" else destination.char_end
                body = block.generated_prose or ""
                if block.operation == "MOVE_EXACT":
                    body = "\n\n".join(texts)
                for edit in patch.edits.get(destination.source_file_id, ()):
                    if edit.insert and edit.start == point and body:
                        # Coalesced insertions can include other blocks at the
                        # same point. Match complete paragraphs within the splice.
                        parts = [p.strip() for p in edit.text.replace("\r\n", "\n").split("\n\n")]
                        expected = [p.strip() for p in body.replace("\r\n", "\n").split("\n\n")]
                        if any(parts[i:i + len(expected)] == expected for i in range(len(parts))):
                            insertion = edit
                            break
            if insertion is None:
                yield ValidationCheck(code="plan_mismatch", status="BLOCK",
                                      message=f"Output block {block.block_id} missed its destination.")
                continue
        if not locations[block.block_id]:
            candidates = [i for key in block.source_atom_ids for i in locations[key]]
            if block.generated_prose and insertion is not None:
                candidates = [n.order_index for n in revised
                              if n.anchor.source_file_id == destination.source_file_id
                              and n.anchor.char_start < insertion.out_end and insertion.out_start < n.anchor.char_end
                              and _norm(n.text) in _norm(block.generated_prose)]
            locations[block.block_id] = candidates
        positions = locations[block.block_id]
        if not positions:
            yield ValidationCheck(code="plan_mismatch", status="BLOCK",
                                  message=f"Output block {block.block_id} was not materialized.")
            continue
        if block.operation == "MOVE_EXACT" and any(key not in graph.moved for key in block.source_atom_ids
                                                    if key in by_node):
            yield ValidationCheck(code="plan_mismatch", status="BLOCK",
                                  message=f"Expected relocation {block.block_id} is absent.")
        for key in block.required_context_ids:
            if not locations[key] or max(locations[key]) >= min(positions):
                yield ValidationCheck(code="contextual_relocation", status="BLOCK",
                                      message=f"{key} must precede {block.block_id} in the revised manuscript.")


def _materialize_snapshot(
    state: ProjectState, originals: dict[str, bytes], patch: PatchResult, validation: ValidationReport,
    *, mode: Mode, shared_policy: SharedPolicy, compile_pdf: bool,
    expected_plan: ExpositionPlan | CompiledPlanResult | None = None,
    reviewed_pdf: bytes | None = None,
) -> MaterializedRevision:
    from paperstudio.service import _combine

    if apply_reverse(patch.merged, patch.reverse_ops) != originals:
        raise PatchError("reverse_failed", "Revised sources do not restore the original snapshot")
    paths = validated_source_paths((f.id, f.path) for f in state.files)
    checks = []
    status, log, pdf = "not_requested", "", None
    with TemporaryDirectory() as temp:
        root = Path(temp)
        revised, warnings = _reparse(state, patch, root / "source", paths)
        if compile_pdf:
            if state.project.format != "latex":
                status = "not_applicable"
            elif reviewed_pdf is not None:
                status, log, pdf = "compiled", "Verified the reviewed PDF from the project store.", reviewed_pdf
            else:
                dest = root / "revised.pdf"
                status, log = compile_latex_to_pdf(patch.merged, paths, Path(state.project.entrypoint), dest)
                if status == "compiled" and dest.is_file() and dest.stat().st_size:
                    pdf = dest.read_bytes()
                else:
                    if status == "compiled":
                        status = "failed"
                    warnings.append(f"TeX verification: {status}")

    edges = []
    plan = expected_plan
    if expected_plan is not None and not isinstance(expected_plan, ExpositionPlan):
        if not expected_plan.success or expected_plan.merged != patch.merged:
            checks.append(ValidationCheck(code="plan_mismatch", status="BLOCK",
                                          message="Materialized bytes differ from the compiled plan."))
        else:
            edges = expected_plan.alignment_edges
        plan = expected_plan.plan
    graph = _Lineage(state, revised, patch, edges)
    checks.extend(_context_checks(state, revised, graph))
    if plan:
        checks.extend(_plan_checks(plan, edges, state, revised, graph, patch, originals))
    audit = audit_bidirectional_claims(state, revised, patch=patch, originals=originals,
                                       alignment_edges=edges, _lineage=graph)
    validation = _combine([validation, ValidationReport(checks=checks)])
    return MaterializedRevision(
        nodes=revised, merged=patch.merged, reverse_ops=patch.reverse_ops, reverse_verified=True,
        fingerprint=_fingerprint(state, patch, mode, shared_policy, compile_pdf, pdf, plan, edges),
        validation=validation, claim_audit=audit, alignment_edges=edges,
        warnings=[*patch.warnings, *warnings], compiler_status=status, compiler_log=log, compiled_pdf=pdf,
    )


def materialize_and_reingest(
    service: PaperStudioService, project_id: str, *, mode: Mode = "accepted", compile_pdf: bool = False,
    expected_plan: ExpositionPlan | CompiledPlanResult | None = None, shared_policy: SharedPolicy = "reject",
) -> MaterializedRevision:
    """Review an immutable snapshot. Invalid physical patches raise PatchError."""
    from paperstudio.service import _evaluate

    state = service._current(project_id, None)
    originals = service._originals(state)
    validation, patch = _evaluate(state, originals, mode=mode, shared_policy=shared_policy, compute_reverse=True)
    if patch is None:
        check = validation.checks[0]
        raise PatchError(check.code, check.message)
    revision = _materialize_snapshot(state, originals, patch, validation, mode=mode, shared_policy=shared_policy,
                                     compile_pdf=compile_pdf, expected_plan=expected_plan)
    if compile_pdf and state.project.format == "latex":
        _record_render(service, state, mode, shared_policy, revision)
    return revision
