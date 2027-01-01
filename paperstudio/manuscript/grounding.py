"""Ground edits in immutable source spans and scope review invalidation to consumers.

An extracted claim records what the source said. It does not certify what a
replacement says, and is never promoted to a verified claim by this module.
"""

from __future__ import annotations

import posixpath
import re
from collections import Counter, defaultdict
from hashlib import sha256
from urllib.parse import unquote

from paperstudio.citation.verifier import _bib_parts, _parse_sources
from paperstudio.guard import is_typographic_only
from paperstudio.guard._syntax import citation_spans
from paperstudio.ingest import SourceMap
from paperstudio.models import (
    Anchor, BidirectionalClaimAudit, BlockingReason, Claim, ClaimRelation, Dependency, ProjectState, Proposal,
)
from paperstudio.patch.engine import PatchError, effective_ops, is_annotation, is_comparison, validate_span

from .regions import EdgeKind, build_manuscript_graph_from_nodes


_FIGURE = re.compile(r"\\includegraphics\*?\s*(?:\[[^]]*\]\s*)?\{([^{}]+)\}|!\[[^]]*\]\(\s*<?([^)\s>]+)")
_MD_KEY = re.compile(r"(?<![\w.\\])@([\w:.+-]+)")
_SCIENTIFIC = re.compile(
    r"\d+(?:\.\d+)?|[><=≤≥±∃∀%]|\$[^$]+\$|\\\w+\{[^{}]*\}|"
    r"\b(?:not|never|no|only|all|every|some|any|may|must|can|cannot|always|"
    r"increas\w*|decreas\w*|reduc\w*|improv\w*|caus\w*|significant\w*)\b", re.I,
)
_HEADINGS = {"section", "heading"}
_AUTO = "source-span-"


def _claim_anchors(claim: Claim) -> list[Anchor]:
    return [*claim.anchors, *(r.evidence_anchor for r in claim.relations if r.evidence_anchor)]


def is_source_provenance(claim: Claim) -> bool:
    """Only a literal, unverified source quote can be a generated location record."""
    return (claim.scope == "source_provenance" and claim.evidence_source == "computed" and not claim.verified
            and len(claim.anchors) == 1 and re.fullmatch(_AUTO + r"[a-f0-9]{32}", claim.id) is not None
            and all(r.evidence_anchor and r == ClaimRelation(evidence_anchor=r.evidence_anchor)
                    for r in claim.relations)
            and sha256(claim.text.encode()).hexdigest() == claim.anchors[0].original_span_sha256)


def source_provenance(state: ProjectState) -> dict[str, str]:
    """Resolve computed locations only when linked to an exact node in the current revision."""
    nodes = {n.id: n for n in state.nodes}
    links = {(p.id, key) for p in state.proposals for key in p.claim_ids}
    linked = {e.claim_id for e in state.dependencies if e.kind == "claim_evidence"
              and e.source_proposal_id == e.target_proposal_id and (e.source_proposal_id, e.claim_id) in links}
    return {c.id: n.id for c in state.claims if c.id in linked and is_source_provenance(c)
            and (n := nodes.get(c.anchors[0].node_id)) and n.anchor == c.anchors[0] and n.text == c.text}


def _edit_anchors(proposal: Proposal) -> list[Anchor]:
    return [*proposal.source_anchors, *(a for op in effective_ops(proposal)
                                        for a in (op.anchor, op.target_anchor) if a)]


class _Sources:
    """Index one ingestion. File, node and occurrence IDs change with every parse."""

    def __init__(self, state: ProjectState, originals: dict[str, bytes]):
        self.originals = originals
        self.markdown = state.project.format == "markdown"
        self.files = {f.id: f for f in state.files}
        self.paths = {f.path: f for f in state.files}
        self.maps = {}
        self.nodes = {n.id: n for n in state.nodes}
        self.by_file = defaultdict(list)
        self.by_text = defaultdict(list)
        self.scope = {}
        self.sections = []
        self.links = defaultdict(set)
        self.labels = defaultdict(set)
        graph = build_manuscript_graph_from_nodes(state.nodes)
        headings = Counter((n.parent_id, n.text) for n in state.nodes if n.type in _HEADINGS)
        occurrences = Counter()
        for n in state.nodes:
            a = n.anchor
            self.by_file[a.source_file_id].append(n)
            self.by_text[a.source_file_id, n.type, n.text].append(n)
            scope = self.scope.get(n.parent_id, ())
            if n.type in _HEADINGS:
                key = (n.parent_id, n.text)
                occurrences[key] += 1
                scope += ((n.text, occurrences[key], headings[key]),)
                self.sections.append(scope)
            self.scope[n.id] = scope
            for key in (*graph.nodes[n.id].labels, *re.findall(r"\{#([^}\s]+)", n.text)):
                self.labels[key].add(n.id)
        for edge in graph.edges:
            if edge.kind in {EdgeKind.REFERS_TO, EdgeKind.DEPENDS_ON, EdgeKind.ASSUMES}:
                self.links[edge.source].add(edge.target)
            elif edge.kind in {EdgeKind.PROVES, EdgeKind.SUPPORTS}:
                self.links[edge.target].add(edge.source)
            elif edge.kind == EdgeKind.CONTAINS and self.nodes[edge.source].type in {"figure", "table", "proof"}:
                self.links[edge.source].add(edge.target)
                self.links[edge.target].add(edge.source)
        self.bib_paths = defaultdict(set)
        self.entries = defaultdict(list)
        self.bib_warnings = []
        bib = [(f.path, originals[f.id].decode("utf-8-sig", errors="replace"))
               for f in state.files if f.path.lower().endswith(".bib") and f.id in originals]
        for path, text in bib:
            for kind, key, _ in _bib_parts(text, path, []):
                if kind != "string":
                    self.bib_paths[key].add(path)
        for kind, key, fields in _parse_sources(bib, self.bib_warnings):
            self.entries[key].append((kind, fields))
        self.macros: dict[str, tuple[int, str]] = {}
        if not self.markdown:
            self._index_latex_macros()

    def _index_latex_macros(self) -> None:
        """Collect simple 0-arg and 1-arg TeX macro definitions for figure-path expansion."""
        def _read_braced(src: str, pos: int) -> tuple[str | None, int]:
            while pos < len(src) and src[pos] in " \t\r\n":
                pos += 1
            if pos >= len(src) or src[pos] != "{":
                return None, pos
            depth, start = 0, pos + 1
            i = pos
            while i < len(src):
                ch = src[i]
                if ch == "\\" and i + 1 < len(src):
                    i += 2
                    continue
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        return src[start:i], i + 1
                i += 1
            return None, pos

        cmd_pat = re.compile(
            r"\\(?:(?:re)?newcommand|providecommand)\*?\s*\{?\s*\\([A-Za-z@]+)\s*\}?\s*(?:\[(\d)\])?(?:\[[^\]]*\])?\s*(?=\{)"
            r"|\\def\s*\\([A-Za-z@]+)\s*(#1)?\s*(?=\{)"
        )
        for f in sorted(self.files.values(), key=lambda x: x.path):
            if not f.path.lower().endswith((".tex", ".sty", ".cls")) or f.id not in self.originals:
                continue
            raw = self.originals[f.id].decode("utf-8-sig", errors="replace")
            raw = re.sub(r"(?<!\\)%[^\n]*", "", raw)
            raw = re.sub(r"\\iffalse\b.*?\\fi\b", "", raw, flags=re.S)
            for m in cmd_pat.finditer(raw):
                name = m.group(1) or m.group(3)
                nargs = int(m.group(2)) if m.group(2) else (1 if m.group(4) else 0)
                if nargs > 1:
                    continue
                body, _ = _read_braced(raw, m.end())
                if body is not None and name not in {"newcommand", "renewcommand", "providecommand", "def"}:
                    self.macros[name] = (nargs, body)

    def _expand_macros(self, text: str) -> str:
        if not self.macros:
            return text
        out = text
        for _ in range(5):
            changed = False
            for name, (nargs, body) in self.macros.items():
                token = "\\" + name
                if token not in out:
                    continue
                if nargs == 0:
                    pat = re.compile(r"\\" + re.escape(name) + r"(?![A-Za-z@])")
                    nxt = pat.sub(lambda _: body, out)
                else:
                    pat = re.compile(r"\\" + re.escape(name) + r"\s*\{([^{}]*)\}")
                    nxt = pat.sub(lambda m: body.replace("#1", m.group(1)), out)
                if nxt != out:
                    out = nxt
                    changed = True
            if not changed:
                break
        return out

    def source(self, fid):
        if fid not in self.maps:
            self.maps[fid] = SourceMap(self.originals[fid])
        return self.maps[fid]

    def valid(self, anchor: Anchor) -> bool:
        fid = anchor.source_file_id
        if (fid not in self.files or fid not in self.originals or self.files[fid].sha256 != anchor.source_sha256
                or is_comparison(self.files[fid].path)):
            return False
        try:
            validate_span(self.source(fid), anchor)
        except (PatchError, UnicodeDecodeError):
            return False
        return True

    def owners(self, a: Anchor):
        """Resolve physical intervals even when a caller supplies an unrelated node ID."""
        def contains(n):
            b = n.anchor
            return (a.source_file_id == b.source_file_id
                    and (not a.occurrence_id or a.occurrence_id == b.occurrence_id)
                    and b.char_start <= a.char_start <= a.char_end <= b.char_end)

        named = self.nodes.get(a.node_id)
        if named and contains(named):
            return [named]
        return [n for n in self.by_file[a.source_file_id]
                if contains(n) or (a.char_start < n.anchor.char_end and n.anchor.char_start < a.char_end
                                   and (not a.occurrence_id or a.occurrence_id == n.anchor.occurrence_id))]

    def _references(self, text):
        keys = re.findall(r"\\(?:eq|auto|page|c|C|name|v)?ref\*?\s*\{([^{}]+)\}", text)
        if self.markdown:
            keys += _MD_KEY.findall(text) + re.findall(r"\]\(#([^)]+)\)", text)
        return {nid for group in keys for key in group.split(",") for nid in self.labels.get(key.strip().rstrip("."), ())}

    def _images(self, text, source, links=()):
        expanded = self._expand_macros(text) if not self.markdown else text
        names = [a or b for a, b in _FIGURE.findall(text)]
        if expanded != text:
            names.extend(a or b for a, b in _FIGURE.findall(expanded))
        for link in [*names, *links]:
            name = unquote(link.split("#")[0].split("?")[0]).strip()
            if not name or ":" in name or name.startswith("/"):
                continue
            for base in ("", posixpath.dirname(source)):
                name_at_base = posixpath.normpath(posixpath.join(base, name))
                if name_at_base in self.paths:
                    yield name_at_base
                    break
            else:
                # Extensionless TeX figures and graphicspath directories.
                for path in self.paths:
                    if path.endswith("/" + name) or posixpath.splitext(path)[0] == name or (
                            posixpath.splitext(path)[0].endswith("/" + name)):
                        yield path

    def evidence(self, anchors, extra=()):
        """Traverse explicit source references, including figures inside split floats."""
        nodes = {n.id for a in anchors for n in self.owners(a)}
        paths = {self.files[a.source_file_id].path for a in anchors if a.source_file_id in self.files}
        cites = set()
        todo = list(nodes)
        seen = set()

        def collect(text, path, links=()):
            paths.update(self._images(text, path, links))
            for _, _, keys in citation_spans(text, latex=not self.markdown):
                cites.update(keys)
            if self.markdown:
                cites.update(k.rstrip(".") for k in _MD_KEY.findall(text) if k.rstrip(".") not in self.labels)
            todo.extend(self._references(text))

        for op in extra:
            if op.new_text and op.anchor.source_file_id in self.files:
                collect(op.new_text, self.files[op.anchor.source_file_id].path)
        while todo:
            key = todo.pop()
            if key in seen:
                continue
            seen.add(key)
            n = self.nodes[key]
            path = self.files[n.anchor.source_file_id].path
            paths.add(path)
            todo.extend(self.links[key])
            collect(n.text, path, n.metadata.get("links", ()))
        # BibTeX/Biber children may inherit values from a separately edited
        # parent or one or more xdata records in another bibliography.
        pending = list(cites)
        while pending:
            key = pending.pop()
            paths.update(self.bib_paths.get(key, ()))
            for _, fields in self.entries.get(key, ()):
                for field in ("crossref", "xref", "xdata"):
                    for parent in fields.get(field, "").split(","):
                        parent = parent.strip()
                        if parent and parent not in cites:
                            cites.add(parent)
                            pending.append(parent)
        return seen, paths, cites


def _needs_claim(p, pairs):
    # Native proposals default to prose_clarity, even for an unselected layout
    # suggestion. Only scientific content or explicit evidence justifies a claim
    # at that stage. Selection always forces a review of the actual operations.
    return (p.status in {"accept", "custom"} or p.claim_ids or p.category
            or p.issue_dimension not in {"", "prose_clarity", "clarity_expression"}
            or p.verification_status == "STALE" or p.author_signoff
            or p.kind in {"figure_upgrade", "scientific_gap"} or p.guard_status == "BLOCK"
            or any(op.claim_ids for op in effective_ops(p))
            or any(_SCIENTIFIC.findall(old) != _SCIENTIFIC.findall(new)
                   or (p.issue_dimension and _SCIENTIFIC.search(old + new))
                   or _FIGURE.search(old + new) or _MD_KEY.search(old + new) for old, new in pairs))


def _prune_extracted_claims(state):
    used = {d.claim_id for d in state.dependencies if d.kind == "claim_evidence"}
    if state.epistemic_model:
        used.update(link.claim_id for link in state.epistemic_model.claim_evidence_links)
    state.claims = [c for c in state.claims if c.id in used or not is_source_provenance(c)]


def _typography(ops, pairs):
    return (bool(ops) and all(op.op == "replace" and not op.target_anchor for op in ops)
            and all(is_typographic_only(old, new) for old, new in pairs))


def ground_proposals(state: ProjectState, originals: dict[str, bytes]) -> None:
    """Recompute provenance using byte-validated source intervals, never submitted risk labels."""
    state.dependencies = [d for d in state.dependencies if d.kind != "claim_evidence"]
    if not state.proposals:
        _prune_extracted_claims(state)
        return
    src = _Sources(state, originals)
    claims = {c.id: c for c in state.claims}
    computed = {c.id for c in state.claims if is_source_provenance(c)}
    by_node = defaultdict(set)
    valid = set()
    for c in state.claims:
        anchors = _claim_anchors(c)
        if c.anchors and all(src.valid(a) for a in anchors):
            valid.add(c.id)
            for a in c.anchors:
                for n in src.owners(a):
                    if c.text.strip() == n.text.strip() and a.original_span_sha256 == n.anchor.original_span_sha256:
                        by_node[n.id].add(c.id)
    for p in state.proposals:
        ops = effective_ops(p)
        anchors = _edit_anchors(p)
        stale = p.verification_status == "STALE" and not p.author_signoff
        p.dependency_kind = "unresolved"
        p.evidence_paths = []
        if not stale:
            p.verification_status = "UNRESOLVED"
        if (not anchors or not all(src.valid(a) for a in anchors)
                or (p.kind != "scientific_gap" and all(is_annotation(op, originals) for op in ops))):
            p.claim_ids = [key for key in p.claim_ids if key not in computed]
            continue
        pairs = [("" if op.op == "insert" else src.source(op.anchor.source_file_id).text[
            op.anchor.char_start:op.anchor.char_end], op.new_text) for op in ops]
        if _typography(ops, pairs):
            p.claim_ids = [key for key in p.claim_ids if key not in computed]
            p.dependency_kind = "typographic_only"
            if not stale:
                p.verification_status = "PROVED_BY_DETERMINISTIC_CHECK"
            continue
        if not _needs_claim(p, pairs):
            continue
        linked = {key for key in p.claim_ids if key in valid and key not in computed}
        linked.update(key for op in ops for key in op.claim_ids if key in valid)
        registered = {n.id for key in linked for a in claims[key].anchors for n in src.owners(a)}
        owners = {n.id: n for a in anchors for n in src.owners(a)}
        for n in owners.values():
            if n.id in registered or not n.text.strip() or n.type in {"code", "comment", "other"}:
                continue
            if not by_node[n.id]:
                a = n.anchor
                signature = f"{a.occurrence_id}:{a.source_file_id}:{a.char_start}:{a.original_span_sha256}"
                key = _AUTO + sha256(signature.encode()).hexdigest()[:32]
                evidence, _, _ = src.evidence([a])
                relations = [ClaimRelation(evidence_anchor=src.nodes[k].anchor)
                             for k in sorted(evidence - {n.id})]
                claim = Claim(id=key, text=n.text, anchors=[a], relations=relations, verified=False,
                              scope="source_provenance")
                if key not in claims:
                    state.claims.append(claim)
                    claims[key] = claim
                    computed.add(key)
                    by_node[n.id].add(key)
            supplied = by_node[n.id] - computed
            linked.update(supplied or by_node[n.id])
        p.claim_ids = list(dict.fromkeys([*(k for k in p.claim_ids if k not in computed), *sorted(linked)]))
        _, paths, _ = src.evidence([*anchors, *(a for k in linked for a in _claim_anchors(claims[k]))], ops)
        p.evidence_paths = sorted(paths)
        if linked:
            p.dependency_kind = "scientific"
        for key in sorted(linked):
            state.dependencies.append(Dependency(
                source_proposal_id=p.id, target_proposal_id=p.id, claim_id=key,
                kind="claim_evidence", reason="Source statement and its referenced evidence require review.",
            ))
    _prune_extracted_claims(state)


def grounding_blockers(state: ProjectState, originals: dict[str, bytes], rendered_ids: set[str],
                       audit: BidirectionalClaimAudit) -> list[BlockingReason]:
    """Verify the persisted graph against the current revision without repairing it on read.

    An exact source quote proves location only. A scientific assertion also
    needs a successful disposition from the fresh bidirectional candidate audit.
    """
    from paperstudio.v8.materialize import _scientific

    if not rendered_ids:
        return []
    src = _Sources(state, originals)
    claims = {c.id: c for c in state.claims if c.anchors and all(src.valid(a) for a in _claim_anchors(c))}
    edges = defaultdict(set)
    for d in state.dependencies:
        if d.kind == "claim_evidence" and d.source_proposal_id == d.target_proposal_id:
            edges[d.source_proposal_id].add(d.claim_id)
    resolved = set()
    for row in [*audit.original_claim_dispositions, *audit.revised_assertion_support]:
        if row.revised_anchors and row.disposition in {
            "PRESERVED_EXACT", "PRESERVED_EQUIVALENT", "RELOCATED", "SPLIT", "MERGED", "EVIDENCE_CORRECTED",
        }:
            resolved.update(n.id for a in row.source_anchors if src.valid(a) for n in src.owners(a))
    missing = rendered_ids - {p.id for p in state.proposals}
    unresolved = set()
    for p in state.proposals:
        if p.id not in rendered_ids:
            continue
        anchors = _edit_anchors(p)
        if not all(src.valid(a) for a in anchors):
            missing.add(p.id)
            continue
        ops = [op for op in effective_ops(p) if not is_annotation(op, originals)]
        if not ops:
            continue
        physical = [(op, (op.target_anchor or op.anchor) if op.op == "insert" else op.anchor) for op in ops]
        pairs = [("" if op.op == "insert" else src.source(a.source_file_id).text[a.char_start:a.char_end],
                  op.new_text) for op, a in physical]
        if _typography(ops, pairs):
            continue
        linked = set(p.claim_ids)
        owners = [(op, a, n) for op, a in physical for n in src.owners(a)
                  if n.type not in {"other", "code", "comment"}]
        touched = {n.id for _, _, n in owners}
        scientific = {n.id for op, a, n in owners if _scientific(n)
                      and (op.op != "insert" or n.anchor.char_start < a.char_start < n.anchor.char_end)}
        flagged = (p.issue_dimension in {"scientific_rigor", "formula_math", "citation_bib", "citation_rigor",
                                         "formula_clarity", "visual_figure", "figure_visual"}
                   or p.kind in {"figure_upgrade", "scientific_gap"}
                   or any(_SCIENTIFIC.search(text) for pair in pairs for text in pair)
                   or any(key in claims and not is_source_provenance(claims[key]) for key in linked))
        introduced = any(op.new_text.strip() and _scientific(n.model_copy(update={"text": op.new_text.strip()}))
                         for op, _, n in owners)
        if touched and not scientific and not flagged and not introduced:
            # A legacy signpost such as "An opening." can lack v15 annotations.
            continue
        if (p.dependency_kind != "scientific" or not linked or linked != edges[p.id] or not linked <= claims.keys()
                or not all(set(op.claim_ids) <= linked for op in ops)):
            missing.add(p.id)
            continue
        evidence = [a for key in linked for a in _claim_anchors(claims[key])]
        _, paths, _ = src.evidence([*anchors, *evidence], ops)
        covered = {n.id for key in linked for a in claims[key].anchors for n in src.owners(a)}
        if not touched or not touched <= covered or not paths or paths != set(p.evidence_paths):
            missing.add(p.id)
            continue
        if (p.verification_status in {"STALE", "FAILED", "UNVERIFIABLE", "CONTAMINATED", "CONTRADICTED",
                                     "MISSING", "RUNNING"}
                or not scientific <= resolved or ((flagged or introduced) and not covered.intersection(resolved))):
            unresolved.add(p.id)
    return [BlockingReason(code=code, message=message, proposal_ids=sorted(ids)) for code, message, ids in (
        ("scientific_grounding_missing", "Rebuild the missing or inconsistent source evidence.", missing),
        ("scientific_edit_unresolved", "Recheck the changed assertion against the current source evidence.", unresolved),
    ) if ids]


def _consumers(state, changed):
    reverse = defaultdict(set)
    producers = defaultdict(set)
    claim_users = defaultdict(set)
    for p in state.proposals:
        for a in _edit_anchors(p):
            if a.node_id:
                producers[a.node_id].add(p.id)
        for key in p.claim_ids:
            claim_users[key].add(p.id)
    # A figure, proof or table edit changes the basis for text that cites it.
    # Distinct fragment edits in a paragraph have no such direction by default.
    for claim in state.claims:
        users = claim_users[claim.id]
        for rel in claim.relations:
            if rel.evidence_anchor and rel.evidence_anchor.node_id:
                for provider in producers[rel.evidence_anchor.node_id]:
                    reverse[provider].update(users)
        if not is_source_provenance(claim):
            for provider in users:
                reverse[provider].update(users)
    for edge in state.dependencies:
        if edge.kind in {"conflicts_with", "claim_evidence"}:
            continue
        reverse[edge.target_proposal_id].add(edge.source_proposal_id)
        if edge.kind == "co_required":
            reverse[edge.source_proposal_id].add(edge.target_proposal_id)
    affected = set(changed)
    todo = list(affected)
    while todo:
        for consumer in reverse[todo.pop()] - affected:
            affected.add(consumer)
            todo.append(consumer)
    return affected


def _revoke(p, *, pending=True):
    p.author_signoff = None
    p.approval_status = "proposed"
    p.author_decision = "pending"
    p.verification_status = "STALE"
    p.semantic_paraphrases = []
    if pending and p.status in {"accept", "custom"}:
        p.status = "pending"


def _record(state, previous, changed, affected, removed, reason):
    state.invalidation = {
        "reason": reason, "changed_files": sorted(changed),
        "affected_proposal_ids": sorted(affected), "removed_proposal_ids": sorted(removed),
        "invalidated_signoff_ids": sorted(p.id for p in previous.proposals if p.id in affected and p.author_signoff),
        "invalidated_approval_ids": sorted(p.id for p in previous.proposals if p.id in affected
                                           and (p.author_decision == "accepted" or p.approval_status == "author_approved")),
    }


def invalidate_downstream(state: ProjectState, proposal_ids: set[str]) -> None:
    """Invalidate reviews transitively without discarding the author's new custom edit."""
    affected = _consumers(state, proposal_ids)
    _record(state, state, set(), affected, set(), "manual_edit")
    for p in state.proposals:
        if p.id in affected:
            first_edit = (p.id in proposal_ids and p.status == "pending" and not p.author_signoff
                          and p.verification_status != "STALE")
            _revoke(p, pending=p.id not in proposal_ids)
            if first_edit:
                p.verification_status = "UNRESOLVED"


def _moved_sections(before, after):
    """Ignore inserted or removed headings when comparing surviving sibling order."""
    prior, fresh = Counter(before), Counter(after)
    common = {key for key in prior if prior[key] == fresh[key] == 1}
    positions = []
    for sections in (before, after):
        siblings = Counter()
        order = {}
        for key in sections:
            if key in common:
                order[key] = siblings[key[:-1]]
                siblings[key[:-1]] += 1
        positions.append(order)
    return {key for key in common if positions[0][key] != positions[1][key]}


class _Rebase:
    """Map exact source content into a fresh parse. Ambiguity retires the edit."""

    def __init__(self, before, after):
        self.before = before
        self.after = after
        self.changed = {path for path in before.paths.keys() | after.paths.keys()
                        if path not in before.paths or path not in after.paths
                        or before.paths[path].sha256 != after.paths[path].sha256}
        self.moved = _moved_sections(before.sections, after.sections)
        self.bib_changed = any(p.lower().endswith(".bib") for p in self.changed)

    def anchor(self, a: Anchor) -> Anchor:
        old, new = self.before, self.after
        if not old.valid(a):
            raise ValueError("Invalid original span")
        prior = old.files[a.source_file_id]
        target = new.paths.get(prior.path)
        if target is None or len(prior.occurrence_ids) != len(target.occurrence_ids):
            raise ValueError("Source occurrence no longer identifiable")
        occurrence = target.occurrence_ids[prior.occurrence_ids.index(a.occurrence_id)] if a.occurrence_id else ""
        owners = old.owners(a)
        owner = owners[0] if len(owners) == 1 else None
        source = new.source(target.id)
        start = a.char_start
        if prior.sha256 != target.sha256:
            matches = []
            if owner is not None:
                candidates = [n for n in new.by_text[target.id, owner.type, owner.text]
                              if not occurrence or n.anchor.occurrence_id == occurrence]
                originals = [n for n in old.by_text[prior.id, owner.type, owner.text]
                             if not a.occurrence_id or n.anchor.occurrence_id == a.occurrence_id]
                if len(candidates) == len(originals) == 1:
                    matches = candidates
                elif candidates:
                    scope = old.scope[owner.id]
                    matches = [n for n in candidates if new.scope[n.id] == scope]
                    if len(matches) != 1 or sum(old.scope[n.id] == scope for n in originals) != 1:
                        raise ValueError("Ambiguous source block")
            if matches:
                start += matches[0].anchor.char_start - owner.anchor.char_start
            else:
                original = old.source(prior.id).text
                span = original[a.char_start:a.char_end]
                start = source.text.find(span)
                if (not span or start < 0 or source.text.find(span, start + 1) >= 0
                        or original.find(span) != a.char_start or original.find(span, a.char_start + 1) >= 0):
                    raise ValueError("Edited or ambiguous source span")
        mapped = source.anchor(target.id, start, start + a.char_end - a.char_start, occurrence_id=occurrence)
        if mapped.original_span_sha256 != a.original_span_sha256:
            raise ValueError("Span content changed")
        candidates = new.owners(mapped)
        if len(candidates) == 1:
            mapped.node_id = candidates[0].id
        elif owner is not None:
            raise ValueError("Source block no longer identifiable")
        return mapped

    def impacted(self, before, after, old_ops=(), new_ops=()):
        old, new = self.before, self.after
        origin, paths, cites = old.evidence(before, old_ops)
        current, fresh, keys = new.evidence(after, new_ops)
        if paths != fresh or cites != keys:
            return True
        if any(p in self.changed and not p.lower().endswith(".bib")
               and (not old.paths[p].encoding or old.paths[p].read_only) for p in paths):
            return True
        if self.bib_changed and cites and (
                old.bib_warnings or new.bib_warnings or any(old.entries[k] != new.entries[k] for k in cites)):
            return True
        for key in origin:
            scope = old.scope[key]
            if any(scope[:i] in self.moved for i in range(1, len(scope) + 1)):
                return True

        def context(src, ids):
            return Counter((src.files[n.anchor.source_file_id].path, n.type, n.anchor.original_span_sha256,
                            src.scope[key], n.metadata.get("zone")) for key in ids if (n := src.nodes[key]))

        return context(old, origin) != context(new, current)


def reconcile_sources(previous: ProjectState, state: ProjectState,
                      old: dict[str, bytes], new: dict[str, bytes]) -> None:
    """Transfer only unambiguous annotations. Preserve the previous snapshot for undo."""
    rebase = _Rebase(_Sources(previous, old), _Sources(state, new))
    invalid_claims, removed, changed = set(), set(), set()
    for original in previous.claims:
        claim = original.model_copy(deep=True)
        try:
            claim.anchors = [rebase.anchor(a) for a in original.anchors]
            for rel in claim.relations:
                if rel.evidence_anchor:
                    rel.evidence_anchor = rebase.anchor(rel.evidence_anchor)
        except ValueError:
            invalid_claims.add(claim.id)
            continue
        if not _claim_anchors(claim) or rebase.impacted(_claim_anchors(original), _claim_anchors(claim)):
            invalid_claims.add(claim.id)
            claim.verified = False
        state.claims.append(claim)
    retained_claims = {c.id for c in state.claims}
    for original in previous.proposals:
        p = original.model_copy(deep=True)
        try:
            p.source_anchors = [rebase.anchor(a) for a in original.source_anchors]
            for op in [*p.suggested_ops, *p.custom_ops]:
                op.anchor = rebase.anchor(op.anchor)
                if op.target_anchor:
                    op.target_anchor = rebase.anchor(op.target_anchor)
        except ValueError:
            removed.add(p.id)
            continue
        if (not _edit_anchors(p) or invalid_claims.intersection(p.claim_ids)
                or rebase.impacted(_edit_anchors(original), _edit_anchors(p), effective_ops(original), effective_ops(p))):
            changed.add(p.id)
        p.claim_ids = [k for k in p.claim_ids if k in retained_claims]
        p.match_confidence = p.after_pdf_page = p.after_pdf_match_confidence = None
        p.after_pdf_rects = []
        p.after_pdf_page_rects = {}
        p.guard_checks = []
        p.guard_status = "UNVERIFIED"
        # A disposition binds the original *and* a candidate rendering. Only the
        # former is known here, so never carry an old candidate certificate over.
        p.semantic_paraphrases = []
        state.proposals.append(p)
    affected = _consumers(previous, changed | removed)
    for p in state.proposals:
        if p.id in affected:
            _revoke(p)
    state.dependencies = [d.model_copy(deep=True) for d in previous.dependencies if d.kind != "claim_evidence"
                          and d.source_proposal_id not in removed and d.target_proposal_id not in removed]
    ground_proposals(state, new)
    _record(state, previous, rebase.changed, affected, removed, "external_source_sync")
    state.invalidation["invalidated_claim_ids"] = sorted(invalid_claims)
