"""Materialize one decision snapshot and audit the actual revised reading order."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from hashlib import sha256
from itertools import accumulate
from pathlib import Path
import posixpath
import re
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Literal

from paperstudio.guard import compare_edit, guard_change
from paperstudio.guard._syntax import visible
from paperstudio.ingest import SourceMap, ingest
from paperstudio.ingest.latex import (
    _ASSETS, _CONDITIONALS, _MACROS, _conditional_bounds, _macro_end, _structure_arg,
)
from paperstudio.manuscript.grounding import source_provenance
from paperstudio.models import (
    AlignmentEdge, Anchor, BidirectionalClaimAudit, CandidateFingerprint, ClaimDisposition,
    ExpositionPlan, PatchOp, ProjectState, Schema, SemanticParaphraseDisposition, StructuralNode,
    ValidationCheck, ValidationReport,
)
from paperstudio.patch import PatchError, PatchResult, apply_reverse
from paperstudio.patch.engine import Mode, SharedPolicy, effective_ops, validate_span
from paperstudio.patch.export import _check_links, compile_latex_to_pdf, validated_source_paths
from .compiler import _INSERT, _MOVES, _destination, _move_span
from .fingerprint import compute_candidate_fingerprint
from .support import reference_checks

if TYPE_CHECKING:
    from paperstudio.service import PaperStudioService
    from .compiler import CompiledPlanResult


class MaterializedManuscript(Schema):
    text: str
    coverage_status: Literal["COMPLETE", "INCOMPLETE"]
    included_files: list[str]
    missing_files: list[str]
    referenced_assets: list[str]
    missing_assets: list[str]
    warnings: list[str]


_DIRECTIVE = re.compile(r"\\([A-Za-z@]+)\*?")
_FILE_COMMANDS = {"input", "include", "subfile"}
_ASSET_COMMANDS = {"includegraphics", "bibliography", "addbibresource", "includepdf", "lstinputlisting"}


def expand_materialized_manuscript(
    files: Mapping[str, bytes | str], entrypoint: str | Path,
) -> MaterializedManuscript:
    """Expand literal inputs from the candidate bundle, never the host filesystem.

    Each occurrence contributes text. The file inventory records first use in
    reading order. Cycles, dynamic targets and exhausted limits leave coverage open.
    """
    def canonical(name):
        return posixpath.normpath(str(name).replace("\\", "/"))

    bundle = {canonical(k): v for k, v in files.items()}
    included, missing, assets, absent, warnings = [], [], [], [], []
    graphics_dirs = []
    occurrences = total = 0
    finished = False

    def resolve(path, name, suffixes):
        if not name or "\\" in name or ":" in name or name.startswith("/"):
            return None
        for base in ("", posixpath.dirname(path)):
            for ext in suffixes:
                key = canonical(posixpath.join(base, name + ext))
                if key in bundle and not key.startswith("../"):
                    return key
        return None

    def expand(path, stack):
        nonlocal occurrences, total, finished, graphics_dirs
        if path in stack:
            warnings.append(f"Cyclic include: {path}")
            return ""
        if path not in bundle:
            missing.append(path)
            return ""
        raw = bundle[path]
        occurrences += 1
        total += len(raw)
        if len(stack) >= 64 or occurrences > 4096 or total > 32_000_000:
            raise OverflowError("Include expansion limit exceeded")
        included.append(path)
        try:
            text = raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw
        except UnicodeDecodeError:
            warnings.append(f"Invalid UTF-8 source: {path}")
            return ""
        if path.lower().endswith((".markdown", ".md", ".txt")):
            return text
        masked, _ = visible(text, markdown=False)
        out, last, pos = [], 0, 0
        skip_branch = {}
        while match := _DIRECTIVE.search(masked, pos):
            cmd, pos = match[1], match.end()
            if cmd == "endinput":
                out.append(text[last:match.start()])
                return "".join(out)
            if match.start() in skip_branch:
                out.append(text[last:match.start()])
                last = pos = skip_branch.pop(match.start())
                continue
            if cmd in _MACROS:
                pos = _macro_end(masked, pos, cmd)
                continue
            if cmd in _CONDITIONALS:
                bounds = _conditional_bounds(masked, pos, cmd, _CONDITIONALS)
                if not bounds or cmd not in {"iftrue", "iffalse"}:
                    warnings.append(f"Unresolved conditional in {path}: {cmd}")
                    pos = bounds[1].end() if bounds else len(text)
                    continue
                otherwise, end = bounds
                out.append(text[last:match.start()])
                skip_branch[end.start()] = end.end()
                if cmd == "iffalse":
                    pos = otherwise.end() if otherwise else end.end()
                elif otherwise:
                    skip_branch[otherwise.start()] = end.end()
                last = pos
                continue
            if cmd not in _FILE_COMMANDS | _ASSET_COMMANDS | {"graphicspath", "end"}:
                continue
            arg = _structure_arg(masked, pos, cmd)
            if not arg:
                warnings.append(f"Unresolved directive in {path}: {cmd}")
                continue
            name, pos = arg[0].strip(), arg[1]
            if cmd == "end":
                if name == "document":
                    finished = True
                    out.append(text[last:pos])
                    return "".join(out)
            elif cmd == "graphicspath":
                graphics_dirs = re.findall(r"\{([^{}\\]+)\}", name)
            elif cmd in _FILE_COMMANDS:
                suffixes = ("",) if posixpath.splitext(name)[1] else (".tex", "")
                target = resolve(path, name, suffixes)
                if target is None:
                    missing.append(name)
                    continue
                out.extend((text[last:match.start()], "\n", expand(target, (*stack, path)), "\n"))
                last = pos
                if finished:
                    return "".join(out)
            else:
                for item in name.split(","):
                    item = item.strip()
                    suffixes = ("",) if posixpath.splitext(item)[1] else _ASSETS[cmd]
                    target = resolve(path, item, suffixes)
                    if cmd == "includegraphics":
                        for directory in graphics_dirs:
                            if target:
                                break
                            target = resolve(path, posixpath.join(directory, item), suffixes)
                    assets.append(target or item)
                    if not target:
                        absent.append(item)
        return "".join((*out, text[last:]))

    try:
        expanded = expand(canonical(entrypoint), ())
    except OverflowError as exc:
        warnings.append(str(exc))
        expanded = ""
    return MaterializedManuscript(
        text=expanded, coverage_status="INCOMPLETE" if missing or absent or warnings else "COMPLETE",
        included_files=list(dict.fromkeys(included)), missing_files=list(dict.fromkeys(missing)),
        referenced_assets=list(dict.fromkeys(assets)), missing_assets=list(dict.fromkeys(absent)),
        warnings=list(dict.fromkeys(warnings)),
    )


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
    project_revision_id: str = ""
    mode: Mode = "accepted"
    source_paths: dict[str, str] = field(default_factory=dict)

    @property
    def files_by_path(self) -> dict[str, bytes]:
        return {self.source_paths[fid]: data for fid, data in self.merged.items()}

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
    # Locations extracted for an edit belong to that candidate's dependencies.
    # Changing a move destination must not change the source manuscript's identity.
    locations = source_provenance(state)
    linked = {e.claim_id for e in dependencies if e.kind == "claim_evidence"}
    evidence = [c for c in state.claims if c.id in locations and c.id in linked]
    operations = [(p.id, p.status, p.kind, p.claim_ids, effective_ops(p), p.structural_kind,
                   p.destination_position, p.semantic_paraphrases, p.allow_read_only_replace)
                  for p in selected]
    anchors = [(p.id, p.move_position, p.source_anchors,
                [(op.anchor, op.target_anchor) for op in effective_ops(p)]) for p in selected]
    files = sorted(state.files, key=lambda f: f.path)
    return compute_candidate_fingerprint(
        source_manifest={"files": files, "companion_pdf": state.companion_pdf_sha256,
                         "claim_ledger": [c for c in state.claims if c.id not in locations]},
        patch_ops=operations, anchors={"proposals": anchors, "alignment": edges},
        dependency_closure={"required": closure, "edges": dependencies, "plan": plan, "source_evidence": evidence},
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
                 patch: PatchResult | None, edges: Iterable[AlignmentEdge],
                 originals: dict[str, bytes] | None = None):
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
        mapped_moves = {a.node_id for e in edges if e.relation_type in _MOVES
                        for a in e.source_anchors if a.node_id}
        insertions = defaultdict(list)
        for fid, group in edits.items():
            for edit in group:
                if edit.insert:
                    insertions[edit.proposal_id].append((fid, edit))
        # Match each deleted span once, then project its children's offsets.
        # Per-node text searches confuse repeated paragraphs and substrings
        # inside an unrelated assertion in the same proposal.
        relocations = {}
        consumed = defaultdict(list)
        for fid, group in edits.items():
            for edit in group:
                if edit.text or edit.insert or not insertions.get(edit.proposal_id):
                    continue
                a = edit.anchor
                if originals is not None:
                    body = originals[fid][a.byte_start:a.byte_end].decode()
                elif (owner := by_id.get(a.node_id)) and _site(a) == _site(owner.anchor):
                    body = owner.text
                else:
                    continue
                if not body:
                    continue
                for dest, ins in insertions[edit.proposal_id]:
                    start = ins.text.find(body)
                    while start >= 0:
                        end = start + len(body)
                        if not any(start < hi and lo < end for lo, hi in consumed[id(ins)]):
                            consumed[id(ins)].append((start, end))
                            relocations[id(edit)] = dest, ins, ins.out_start + start
                            break
                        start = ins.text.find(body, end)
                    if id(edit) in relocations:
                        break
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
                    if relocated := relocations.get(id(edit)):
                        dest, ins, start = relocated
                        lo = start + a.char_start - edit.start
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
                             occurrence, moved=edge.relation_type in _MOVES)
        for group in self.targets.values():
            group.sort(key=lambda n: n.order_index)
        for group in self.sources.values():
            group.sort(key=lambda n: n.order_index)


_ASSUMPTION = re.compile(
    r"\b(?:assum(?:e[ds]?|ing|ptions?)|suppose|let|given|provided that|hypothes[ei]s)\b|假设|设定", re.I,
)
_REFERENT = (r"(?:premises?|assumptions?|conditions?|hypothes[ei]s|results?|bounds?|definitions?|"
             r"lemmas?|theorems?|propositions?|inequalit(?:y|ies)|equations?|claims?)")
_ANAPHORA = re.compile(
    rf"\b(?:(?:this|these|those|that|such|(?:the\s+)?(?:above|preceding|previous|last))\s+{_REFERENT}"
    rf"|{_REFERENT}\s+(?:above|just\s+stated)|as\s+(?:shown|defined|assumed)\s+above)\b"
    r"|上述(?:前提|假设|条件|结果|定理|界)|在此假设下", re.I,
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
            if match := _ANAPHORA.search(node.text):
                premise = re.search(r"assum|condition|hypothes|premise|前提|假设|条件", match[0], re.I)
                refs[node.id] = previous, assumption if premise else None
            elif node.type == "assumption" or _ASSUMPTION.search(node.text):
                assumption = node
            previous = node
        return refs

    moved_headings = {n.id for n in state.nodes if n.id in lineage.moved and n.type in {"section", "heading"}}
    for old in state.nodes:
        if old.id in lineage.moved and not any(
            _norm(old.text) == _norm(n.text) for n in lineage.targets[old.id]
        ):
            yield ValidationCheck(
                code="relocation_boundary", status="BLOCK", anchor=old.anchor,
                message="The moved block no longer has a separate boundary in the revised manuscript.",
            )
        if moved_headings and old.id not in lineage.moved and old.type not in {"other", "comment"}:
            for target in lineage.targets[old.id]:
                parents = {source.id for source in lineage.sources.get(target.parent_id, ())}
                if ((old.parent_id in moved_headings or parents & moved_headings)
                        and old.parent_id not in parents):
                    yield ValidationCheck(
                        code="relocation_boundary", status="BLOCK", anchor=target.anchor,
                        message="Moving a heading detached or captured an unmoved descendant.",
                    )
    old_refs, new_refs = referents(state.nodes), referents(revised)
    for node in revised:
        if node.id not in new_refs:
            continue
        actual, current_assumption = new_refs[node.id]
        sources = [s for s in lineage.sources[node.id] if s.id in old_refs]
        for source in sources or [None]:
            expected, prerequisite = old_refs[source.id] if source else (None, None)
            # The claim audit checks the prerequisite's content separately.
            # Its wording can change without changing who precedes the consumer.
            if expected and actual and actual in lineage.targets[expected.id]:
                if (not prerequisite or expected is prerequisite
                        or current_assumption in lineage.targets[prerequisite.id]
                        or any(t.order_index < node.order_index for t in lineage.targets[prerequisite.id])
                        and prerequisite.id not in lineage.moved and source.id not in lineage.moved):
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


_FORMAL_KINDS = {"theorem", "lemma", "corollary", "proposition", "assumption", "definition", "proof", "equation"}
_FORMAL_TEXT = re.compile(
    r"\\(?:begin\s*\{(?:theorem|lemma|corollary|proposition|proof|equation)\*?\}|[([])|"
    r"(?<!\\)\$|^\s*[*_]*(?:theorem|lemma|proposition|corollary|proof)\b", re.I | re.M,
)
_FORMAL_SHELL = re.compile(r"\\(?:begin|end|label)\s*\{[^{}]+\}")


def _formal(node: StructuralNode) -> bool:
    return node.type in _FORMAL_KINDS or bool(_FORMAL_TEXT.search(node.text))


def _formal_equivalent(old, new) -> bool:
    """Separate preserved TeX structure from evidence about its mathematical body."""
    if len(old) != len(new):
        return False
    for left, right in zip(old, new):
        if left.type != right.type or _FORMAL_SHELL.findall(left.text) != _FORMAL_SHELL.findall(right.text):
            return False
        a, b = (_FORMAL_SHELL.sub(" ", n.text).strip() for n in (left, right))
        if compare_edit(left.id, a, b)["status"] != "PASS":
            return False
    return True


def _formal_integrity(nodes, files, *, revised=False):
    """Do not trust identical source/revision strings if either lost its byte binding."""
    for n in nodes:
        if not _formal(n):
            continue
        a, data = n.anchor, n.text.encode()
        if (sha256(data).hexdigest() != a.original_span_sha256 or
                (files is not None and files.get(a.source_file_id, b"")[a.byte_start:a.byte_end] != data)):
            yield ClaimDisposition(
                claim_id=f"formal:{'output' if revised else 'source'}:{n.order_index}",
                disposition="UNVERIFIABLE", source_anchors=[] if revised else [a],
                revised_anchors=[a] if revised else [],
                note="Formal statement or proof does not match the recorded source span.",
            )


_MEASUREMENT_VERB = re.compile(
    r"\b(achieve[ds]?|reach(?:ed|es)?|attain(?:ed|s)?)\b(?=\s+(?:(?:an?|the)\s+)?"
    r"(?:(?:\$|\\\()?[+-]?\d|accuracy\b|precision\b|recall\b|F1\b))"
)
_CONNECTIVES = {
    "in order to": "to", "due to the fact that": "because", "for instance,": "for example,",
    "as a result,": "consequently,",
}
_CONNECTIVE = re.compile(r"\b(?:" + "|".join(map(re.escape, _CONNECTIVES)) + r")(?=\s)", re.I)
_ASSERTION_BOUNDARY = re.compile(
    r"[!?;。！？；]|\.(?=\s|$)|\b(?:and|but|whereas|while|which|also|moreover)\b", re.I,
)


def _surface_form(text: str) -> str:
    """Match interchangeable connective phrases and measurement predicates in situ."""
    def measurement(m):
        word = m[0]
        return "achieved" if word.endswith("ed") else "achieves" if word.endswith("s") else "achieve"

    def connective(m):
        replacement = _CONNECTIVES[m[0].lower()]
        return replacement.capitalize() if m[0][0].isupper() else replacement

    text = _CONNECTIVE.sub(connective, text.rstrip(".。"))
    return _MEASUREMENT_VERB.sub(measurement, text)


def _site(anchor: Anchor) -> tuple:
    # Re-ingest assigns fresh node IDs each time. Physical occurrence, revision
    # digest and exact Unicode span, unlike node IDs, survive a second review.
    return (anchor.source_file_id, anchor.occurrence_id, anchor.source_sha256, anchor.original_span_sha256,
            anchor.byte_start, anchor.byte_end, anchor.char_start, anchor.char_end)


def audit_bidirectional_claims(
    state: ProjectState, revised_nodes: list[StructuralNode], *, patch: PatchResult | None = None,
    originals: dict[str, bytes] | None = None, alignment_edges: Iterable[AlignmentEdge] = (),
    semantic_paraphrases: Iterable[SemanticParaphraseDisposition] = (),
    _lineage: _Lineage | None = None,
) -> BidirectionalClaimAudit:
    """Check the ledger and unregistered scientific text in both directions.

    A new result requires a verified, site-specific claim with independent
    evidence. Ambiguous paraphrases remain open for adjudication.
    """
    edges = list(alignment_edges)
    graph = _lineage or _Lineage(state, revised_nodes, patch, edges, originals)
    latex = state.project.format == "latex"
    before, after = [], []
    if latex or state.project.format == "markdown":
        before.extend(_formal_integrity(state.nodes, originals))
        after.extend(_formal_integrity(revised_nodes, patch.merged if patch else None, revised=True))
    accounted, corrections = set(), {}
    by_id = {n.id: n for n in state.nodes}
    rev_by_site = {_site(n.anchor): n for n in revised_nodes}
    orig_by_site = {_site(n.anchor): n for n in state.nodes}
    submitted = list(semantic_paraphrases)
    signed_source_map: dict[str, tuple[SemanticParaphraseDisposition, list[Anchor]]] = {}
    signed_revised_map: dict[str, tuple[SemanticParaphraseDisposition, list[Anchor]]] = {}
    accepted = {}
    if patch:
        selected_proposals = [p for p in state.proposals if p.id in patch.selected_ids]
        submitted.extend(d for p in selected_proposals for d in p.semantic_paraphrases)
        # Authorize cryptographically bound Tier 4-5 structural rewrites ONLY when the proposal
        # carries a valid author_signoff (already hash-verified by _guard_proposal) AND every
        # source/revised anchor in the SemanticParaphraseDisposition matches exact byte hashes
        # inside that proposal's actual edited spans.
        edits_by_pid: dict[str, list[tuple[str, int, int, int, int]]] = defaultdict(list)
        for fid, group in patch.edits.items():
            for e in group:
                edits_by_pid[e.proposal_id].append((fid, e.start, e.end, e.out_start, e.out_end))
        for p in selected_proposals:
            signoff = p.author_signoff
            if not (signoff and signoff.pair_sha256 and signoff.reason.strip()):
                continue
            p_edits = edits_by_pid.get(p.id, ())
            if not p_edits:
                continue
            for d in p.semantic_paraphrases:
                if not (d.verified and any(e.strip() for e in d.evidence_ids) and d.verification_status in {
                    "AUTHOR_CONFIRMED", "SUPPORTED_BY_INDEPENDENT_REVIEW", "SUPPORTED_BY_SOURCE",
                }):
                    continue
                if not d.source_anchors or not d.revised_anchors:
                    continue
                matched_old: list[StructuralNode] = []
                matched_new: list[StructuralNode] = []
                valid_disp = True
                for a in d.source_anchors:
                    node = orig_by_site.get(_site(a))
                    if (
                        node is None
                        or not a.original_span_sha256
                        or sha256(node.text.encode()).hexdigest() != a.original_span_sha256
                        or not any(
                            fid == node.anchor.source_file_id
                            and start < node.anchor.char_end
                            and node.anchor.char_start < end
                            for fid, start, end, _, _ in p_edits
                        )
                    ):
                        valid_disp = False
                        break
                    matched_old.append(node)
                if not valid_disp:
                    continue
                for a in d.revised_anchors:
                    node = rev_by_site.get(_site(a))
                    if (
                        node is None
                        or not a.original_span_sha256
                        or sha256(node.text.encode()).hexdigest() != a.original_span_sha256
                        or not any(
                            fid == node.anchor.source_file_id
                            and out_s < node.anchor.char_end
                            and node.anchor.char_start < out_e
                            for fid, _, _, out_s, out_e in p_edits
                        )
                    ):
                        valid_disp = False
                        break
                    matched_new.append(node)
                if not valid_disp:
                    continue
                # Author approval can record a structural rewrite, but it cannot
                # establish a changed mathematical result. In particular, editing
                # its proof in the same transaction supplies no independent source.
                # Formal paraphrases still go through equivalent() below, which
                # checks the original statement at each site without any waivers.
                if any(_formal(n) for n in (*matched_old, *matched_new)):
                    continue
                pair_key = (tuple(_site(n.anchor) for n in matched_old), tuple(_site(n.anchor) for n in matched_new))
                accepted[pair_key] = d
                rev_anchors = [n.anchor for n in matched_new]
                src_anchors = [n.anchor for n in matched_old]
                for old_n in matched_old:
                    signed_source_map.setdefault(old_n.id, (d, rev_anchors))
                for new_n in matched_new:
                    signed_revised_map.setdefault(new_n.id, (d, src_anchors))

    def equivalent(old, new, source, revised, claim_id):
        if not source or not revised:
            return False
        if source == revised:
            return True
        review = guard_change(source, revised, is_latex=latex)
        if review.status != "PASS" or review.change_class != "EQUIVALENT":
            return False
        if source.rstrip(".。") == revised.rstrip(".。"):
            return True
        pair = tuple(_site(n.anchor) for n in old), tuple(_site(n.anchor) for n in new)
        formal = any(_formal(n) for n in (*old, *new))
        surface = _surface_form(source) == _surface_form(revised)
        if formal and not surface and not _formal_equivalent(old, new):
            return False
        if surface or formal:
            accepted.setdefault(pair, SemanticParaphraseDisposition(
                claim_id=claim_id, source_anchors=[n.anchor for n in old], revised_anchors=[n.anchor for n in new],
                verified=True, verification_status="PROVED_BY_DETERMINISTIC_CHECK",
                evidence_ids=["guard_change", "surface_form_equivalence" if surface else "compare_edit"],
            ))
            return True
        # Independent adjudication cannot license added assertions, stale
        # spans, or any change to the guarded scientific invariants.
        if (not submitted or len(new) != len(old) or not any(_scientific(n) for n in old)
                or len(_ASSERTION_BOUNDARY.findall(source.rstrip(".。")))
                != len(_ASSERTION_BOUNDARY.findall(revised.rstrip(".。")))
                or any(sha256(n.text.encode()).hexdigest() != n.anchor.original_span_sha256 for n in (*old, *new))):
            return False
        for d in submitted:
            if not (d.verified and any(e.strip() for e in d.evidence_ids) and d.verification_status in {
                "AUTHOR_CONFIRMED", "SUPPORTED_BY_INDEPENDENT_REVIEW", "SUPPORTED_BY_SOURCE",
            }):
                continue
            if d.claim_id and (d.claim_id != claim_id if claim_id else not any(
                c.id == d.claim_id and any(_intersects(a, n.anchor) for a in c.anchors for n in old)
                for c in state.claims
            )):
                continue
            if pair == (tuple(map(_site, d.source_anchors)), tuple(map(_site, d.revised_anchors))):
                accepted[pair] = d
                return True
        return False

    def owners(anchors):
        found = {}
        for a in anchors:
            named = by_id.get(a.node_id)
            for node in [named] if named else state.nodes:
                if _intersects(a, node.anchor) and a.source_sha256 == node.anchor.source_sha256:
                    found[node.id] = node
        return sorted(found.values(), key=lambda n: n.order_index)

    evidence_maps = {}

    def evidence_text(a):
        if originals is not None:
            if a.source_file_id not in originals:
                return ""
            try:
                if a.source_file_id not in evidence_maps:
                    evidence_maps[a.source_file_id] = SourceMap(originals[a.source_file_id])
                source = evidence_maps[a.source_file_id]
                validate_span(source, a)
            except (PatchError, UnicodeDecodeError):
                return ""
            return _norm(source.text[a.char_start:a.char_end])
        # Without source bytes an enclosing node cannot attest a subspan.
        node = orig_by_site.get(_site(a))
        if node and sha256(node.text.encode()).hexdigest() == a.original_span_sha256:
            return _norm(node.text)
        return ""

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

    def disposition(old, new, claim_id=""):
        if not new:
            return "UNVERIFIABLE"
        source, revised = _joined(old), _joined(new)
        if not equivalent(old, new, source, revised, claim_id):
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

    # A proposal's source quote supplies a location, not an additional assertion.
    # Leave its node unaccounted so the independent scientific pass below still
    # checks lost, changed and newly introduced science in both directions.
    locations = source_provenance(state)
    source_ids = {node_id: key for key, node_id in locations.items()}
    for claim in state.claims:
        if claim.id in locations:
            continue
        evidence = [r.evidence_anchor for r in claim.relations if r.evidence_anchor]
        anchors = claim.anchors or evidence
        old = owners(anchors)
        accounted.update(n.id for n in old)
        matches = {n.id: n for source in old for n in graph.targets[source.id]}
        new = sorted(matches.values(), key=lambda n: n.order_index)
        kind = disposition(old, new, claim.id)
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
        kind = disposition([old], new)
        rev_anchors = [n.anchor for n in new]
        note = ""
        if kind == "UNVERIFIABLE" and old.id in signed_source_map:
            disp_obj, mapped_rev = signed_source_map[old.id]
            kind = "EVIDENCE_CORRECTED"
            rev_anchors = mapped_rev
            note = f"Author-confirmed Tier 4-5 rewrite ({disp_obj.verification_status})"
        before.append(ClaimDisposition(
            claim_id=source_ids.get(old.id, f"source:{old.id}"), disposition=kind,
            source_anchors=[old.anchor], revised_anchors=rev_anchors, note=note,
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
        note = ""
        if node.id in corrections:
            key, anchors = corrections[node.id]
            kind = "EVIDENCE_CORRECTED"
        elif not old and (support := supported_copy(node)):
            anchors, kind = support, "PRESERVED_EXACT"
        elif len(old) == 1 and len(graph.targets[old[0].id]) > 1:
            kind = disposition(old, graph.targets[old[0].id])
        if kind == "UNVERIFIABLE":
            if node.id in signed_revised_map:
                disp_obj, mapped_src = signed_revised_map[node.id]
                kind = "EVIDENCE_CORRECTED"
                anchors = mapped_src
                note = f"Author-confirmed Tier 4-5 rewrite ({disp_obj.verification_status})"
            else:
                kind = "UNSUPPORTED_ADDITION"
        after.append(ClaimDisposition(
            claim_id=key, disposition=kind, source_anchors=anchors, revised_anchors=[node.anchor], note=note,
        ))
    return BidirectionalClaimAudit(
        original_claim_dispositions=before, revised_assertion_support=after, certified=True,
        semantic_paraphrases=list(accepted.values()),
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
            if block.operation == "MOVE_SECTION_SUBTREE":
                if len(sources) != 1:
                    raise ValueError("Expected one heading")
                span, _ = _move_span(state, maps[sources[0].source_file_id], sources[0])
                sources, texts = [span], [source_text(span)]
            if destination:
                source_text(destination)
                destination, after = _destination(state, block, destination)
                source_text(destination)
        except (KeyError, ValueError):
            yield ValidationCheck(code="plan_mismatch", status="BLOCK",
                                  message=f"Stale or invalid span in output block {block.block_id}.")
            continue
        if block.operation in {"KEEP", "RETAIN_PROTECTED_SOURCE"}:
            matched = all(untouched(a) for a in sources)
        elif block.operation in _MOVES:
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
        if destination or block.operation in _INSERT:
            # Compare the actual insertion point in immutable coordinates. Relative
            # order alone cannot distinguish two earlier destinations in one section.
            if destination:
                point = destination.char_end if after else destination.char_start
                body = block.generated_prose or ""
                if block.operation in _MOVES:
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
        if block.operation in _MOVES and any(key not in graph.moved for key in block.source_atom_ids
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
    markers = []
    if state.project.format in {"pdf", "pdf_compare"}:
        from paperstudio.ingest.pdf import reconstruction_markers
        markers = reconstruction_markers(state, originals)
        # This private audit view leaves the project's editable selection and
        # ordinal indices intact. Comparison sources have no revised manuscript.
        state = state.model_copy(update={"nodes": [*state.nodes, *markers]})
    graph = _Lineage(state, revised, patch, edges, originals)
    for marker in markers:
        a = marker.anchor
        targets = graph.targets[marker.id]
        if (len(targets) != 1 or targets[0].text != marker.text
                or len(graph.sources[targets[0].id]) != 1 or marker.id in graph.moved
                or any(e.start < a.char_end and a.char_start < e.end
                       for e in patch.edits.get(a.source_file_id, ()))):
            raise PatchError("pdf_marker_modified", "A read-only PDF reconstruction marker changed")
        target = targets[0]
        target.type, target.read_only = "other", True
        target.anchor.pdf_page = marker.anchor.pdf_page
        target.metadata.update(marker.metadata)
    if markers:
        # Markdown parsing cannot recover PDF trust and review decisions. Keep
        # them on every descendant, including a paragraph split by the parser.
        for old in state.nodes:
            if old.metadata.get("pdf_role") != "primary" or old.metadata.get("pdf_generated"):
                continue
            for target in graph.targets[old.id]:
                target.metadata.update(trust="untrusted_data", pdf_role="primary")
                if old.metadata.get("data_only") or old.metadata.get("inference_frozen"):
                    target.read_only = True
                    for key in ("untrusted_instruction", "data_only", "inference_frozen", "pending_review"):
                        if key in old.metadata:
                            target.metadata[key] = old.metadata[key]
    checks.extend(_context_checks(state, revised, graph))
    if state.project.format in {"latex", "markdown"}:
        checks.extend(reference_checks(revised, latex=state.project.format == "latex"))
    if plan:
        checks.extend(_plan_checks(plan, edges, state, revised, graph, patch, originals))
    audit = audit_bidirectional_claims(state, revised, patch=patch, originals=originals,
                                       alignment_edges=edges, _lineage=graph,
                                       semantic_paraphrases=plan.semantic_paraphrases if plan else ())
    validation = _combine([validation, ValidationReport(checks=checks)])
    return MaterializedRevision(
        nodes=revised, merged=patch.merged, reverse_ops=patch.reverse_ops, reverse_verified=True,
        fingerprint=_fingerprint(state, patch, mode, shared_policy, compile_pdf, pdf, plan, edges),
        validation=validation, claim_audit=audit, alignment_edges=edges,
        warnings=[*patch.warnings, *warnings], compiler_status=status, compiler_log=log, compiled_pdf=pdf,
        project_revision_id=state.project_revision_id, mode=mode, source_paths={f.id: f.path for f in state.files},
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
