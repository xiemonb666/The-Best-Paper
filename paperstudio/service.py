"""Single project API for UI, CLI and automation. No network access on startup."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from typing import TYPE_CHECKING, Literal, get_args

from .guard import guard_change, validate_merged
from .guard._merged import verified_alpha_renamings
from .ingest import SourceMap, ingest
from .ingest.common import Manuscript
from .ingest.pdf_locator import confidence_tier, locate_many_on_pdf, render_pdf_pages
from .models import (
    Anchor, AuthorSignOff, Claim, DecisionEvent, Dependency, ExportResult, MergedView, PatchOp,
    Project, ProjectState, Proposal, ReadingStatus, ValidationCheck, ValidationReport,
)
from .patch import PatchError, PatchResult, apply_patches, render_merged_preview
from .patch.engine import effective_ops, validate_span
from .patch.export import _check_links as _check_artifact_path
from .patch.export import compile_latex_to_pdf, export_files, restore_export, validated_source_paths
from .patch.preview import project_merged_view
from .storage import ProjectStore, VersionConflict

if TYPE_CHECKING:
    from .providers import Budget, ProviderGateway

Mode = Literal["accepted", "preview"]
SharedPolicy = Literal["reject", "all_occurrences"]
DecisionInput = Literal["accept", "reject", "pending", "deferred"]


def _rendered_ids(result: PatchResult) -> list[str]:
    # A selected diagnostic or verbatim annotation contributes no PDF text.
    return sorted({e.proposal_id for edits in result.edits.values() for e in edits
                   if e.text or e.end > e.start})


def _render_digest(result: PatchResult) -> str:
    """Identify the exact compiler inputs, independently of the decisions."""
    manifest = sorted((fid, sha256(data).hexdigest()) for fid, data in result.merged.items())
    return sha256(json.dumps(manifest, separators=(",", ":")).encode()).hexdigest()


def _proposal(state: ProjectState, proposal_id: str) -> Proposal:
    for proposal in state.proposals:
        if proposal.id == proposal_id:
            return proposal
    raise KeyError(f"Unknown proposal: {proposal_id}")


def _combine(reports: list[ValidationReport]) -> ValidationReport:
    classes = ("EQUIVALENT", "NARROWED", "EVIDENCE_CORRECTED", "UNSUPPORTED_DRIFT")
    levels = ("PASS", "WARN", "BLOCK")
    return ValidationReport(
        checks=[check for report in reports for check in report.checks],
        status=max((r.status for r in reports), key=levels.index, default="PASS"),
        change_class=max((r.change_class for r in reports), key=classes.index, default="EQUIVALENT"),
    )


def _blocked(error: PatchError, proposal_id: str | None = None) -> ValidationReport:
    return ValidationReport(change_class="UNSUPPORTED_DRIFT", checks=[
        ValidationCheck(code=error.code, message=str(error), status="BLOCK", proposal_id=proposal_id)
    ])


def _check_links(state: ProjectState) -> None:
    ids = {p.id for p in state.proposals}
    if len(ids) != len(state.proposals):
        raise ValueError("Duplicate proposal ID")
    if len({c.id for c in state.claims}) != len(state.claims):
        raise ValueError("Duplicate claim ID")
    for edge in state.dependencies:
        if edge.source_proposal_id == edge.target_proposal_id:
            raise ValueError("A proposal cannot depend on itself")
        if not {edge.source_proposal_id, edge.target_proposal_id} <= ids:
            raise ValueError("Unknown dependency endpoint")


_SIGNABLE = frozenset({
    "negation_drift", "certainty_drift", "quantifier_drift", "quantifier_order",
    "quantifier_binding", "number_drift", "unit_drift", "denominator_drift",
    "metric_relation_drift", "metric_binding_drift", "direction_drift", "bound_drift",
    "causality_drift", "condition_drift", "operator_drift", "math_symbol_drift",
    "complexity_drift", "metric_qualifier_drift", "citation_binding_drift", "comparison_binding_drift",
})


def _guard_proposal(
    state: ProjectState, proposal: Proposal, originals: dict[str, bytes],
    maps: dict[str, SourceMap], verified_alpha: dict[str, str] | None = None,
) -> tuple[ValidationReport, str | None]:
    """Review actual edits with local context, even for a one-word deletion."""
    ops = effective_ops(proposal)
    if not ops:
        if proposal.status == "custom":
            return _blocked(PatchError("invalid_patch", "No custom operations"), proposal.id), None
        return ValidationReport(), None
    fragment_move = False
    if proposal.kind == "move" or any(op.op == "delete" and op.target_anchor for op in ops):
        boundaries = {(n.anchor.source_file_id, n.anchor.char_start, n.anchor.char_end) for n in state.nodes}
        fragment_move = any(
            op.op == "delete" and (op.anchor.source_file_id, op.anchor.char_start, op.anchor.char_end)
            not in boundaries for op in ops
        )
        if fragment_move:
            # The word being moved can be unchanged while both claims reverse.
            # Review the source and destination clauses in their local contexts.
            expanded = []
            for op in ops:
                if op.op == "delete" and op.target_anchor:
                    a = op.anchor
                    raw = originals.get(a.source_file_id, b"")[a.byte_start:a.byte_end]
                    expanded.extend([
                        PatchOp(op="delete", anchor=a),
                        PatchOp(op="insert", anchor=op.target_anchor, new_text=raw.decode("utf-8", "replace")),
                    ])
                else:
                    expanded.append(op)
            ops = expanded
    # Retain context around fragment edits. Otherwise deleting just "not" or
    # changing the subject next to an unchanged number evades comparison.
    contexts = defaultdict(list)
    nodes = {}
    old, new = [], []
    for op in ops:
        for anchor in (op.anchor, op.target_anchor):
            if anchor is None:
                continue
            fid = anchor.source_file_id
            if fid not in originals:
                return _blocked(PatchError("invalid_anchor", fid), proposal.id), None
            try:
                if fid not in maps:
                    maps[fid] = SourceMap(originals[fid])
                validate_span(maps[fid], anchor)
            except UnicodeDecodeError:
                return _blocked(PatchError("read_only", fid), proposal.id), None
            except PatchError as exc:
                return _blocked(exc, proposal.id), None
        a = (op.target_anchor or op.anchor) if op.op == "insert" else op.anchor
        end = a.char_start if op.op == "insert" else a.char_end
        before = maps[a.source_file_id].text[a.char_start:end]
        after = op.new_text if op.op != "delete" else (before if op.target_anchor else "")
        # A transferred assertion must be compared as a unit. Treat neither
        # side of a cut-and-paste as an independent new measurement.
        compound = not fragment_move and proposal.kind in ("move", "merge", "split") and len(ops) > 1
        node = next((n for n in state.nodes if n.anchor.source_file_id == a.source_file_id
                     and (not a.occurrence_id or n.anchor.occurrence_id == a.occurrence_id)
                     and n.anchor.char_start <= a.char_start <= end <= n.anchor.char_end), None)
        if node is None or compound:
            old.append(before)
            new.append(after)
        else:
            nodes[node.id] = node
            start = node.anchor.char_start
            contexts[node.id].append((a.char_start - start, end - start, after))

    pairs = []
    if old:
        pairs.append(("\n".join(filter(None, old)), "\n".join(filter(None, new))))
    for node_id, edits in contexts.items():
        original = text = nodes[node_id].text
        for lo, hi, value in sorted(edits, reverse=True):
            text = text[:lo] + value + text[hi:]
        pairs.append((original, text))
    # Hash the exact reviewed contexts, retaining whitespace and pair boundaries.
    digest = sha256(json.dumps(pairs, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    signoff = proposal.author_signoff
    if signoff and signoff.pair_sha256 != digest:
        proposal.author_signoff = signoff = None
    reports = []
    for before, after in pairs:
        review = guard_change(before, after, proposal=proposal, claims=state.claims,
                              verified_alpha=verified_alpha)
        if signoff:
            for check in review.checks:
                if check.status == "BLOCK" and check.code in _SIGNABLE and check.code in signoff.codes:
                    check.status = "WARN"
                    check.details.update(author_acknowledged=True, author_reason=signoff.reason,
                                         acknowledged_by="human")
            if review.status == "BLOCK" and not any(c.status == "BLOCK" for c in review.checks):
                review = ValidationReport(checks=review.checks, change_class="EVIDENCE_CORRECTED")
        reports.append(review)
    return _combine(reports), digest


def _interactions(state: ProjectState, result: PatchResult,
                  renamings: dict[str, dict[str, str]]) -> list[ValidationReport]:
    """Check interacting fragments together in original reading order."""
    reports = []
    # Complete paragraphs can be relocated together before another block.
    # Their numbers were already checked against the corresponding source.
    blocks = {(n.anchor.source_file_id, n.anchor.char_start, n.anchor.char_end): n.text.strip()
              for n in state.nodes}
    transferred = {(e.proposal_id, blocks[fid, e.start, e.end])
                   for fid, edits in result.edits.items() for e in edits
                   if not e.text and (fid, e.start, e.end) in blocks}
    for node in state.nodes:
        a = node.anchor
        edits = [e for e in result.edits.get(a.source_file_id, [])
                 if a.char_start <= e.start <= e.end <= a.char_end and not (
                     e.move_destination and e.start in (a.char_start, a.char_end)
                     and (e.proposal_id, e.text.strip()) in transferred)]
        ids = {e.proposal_id for e in edits}
        if len(ids) < 2:
            continue

        def render(included):
            text = node.text
            for edit in reversed(edits):
                if edit.proposal_id in included:
                    lo, hi = edit.start - a.char_start, edit.end - a.char_start
                    text = text[:lo] + edit.text + text[hi:]
            return text

        text = render(ids)
        participants = [p for p in state.proposals if p.id in ids]
        verified = next((p for p in participants if p.id in renamings), None)
        combined = {k: v for pid in ids for k, v in renamings.get(pid, {}).items()}
        report = guard_change(node.text, text, proposal=verified, verified_alpha=combined or None)
        if report.status == "BLOCK" and all(p.guard_status != "BLOCK" for p in participants):
            # A code covered on another node cannot excuse a new interaction here.
            # Compare each edit alone and in the context of all its neighbours.
            covered, novel = set(), set()
            for p in participants:
                solo = guard_change(node.text, render({p.id}), proposal=p, verified_alpha=renamings.get(p.id))
                individual = {c.code for c in solo.checks if c.status == "BLOCK"}
                if p.guard_exempt_intent == "illustrative_toy_example":
                    # Attribute only the exempt edit's own numbers and symbols.
                    # A neighbouring change to the same paragraph gets no waiver.
                    unmarked = guard_change(node.text, render({p.id}))
                    covered.update(c.code for c in unmarked.checks if c.status == "BLOCK"
                                   and c.code in {"number_drift", "math_symbol_drift"}
                                   and c.code not in individual)
                covered.update(c.code for c in p.guard_checks if c.code in individual
                               and (c.details.get("author_acknowledged")
                                    or p.change_class == "EVIDENCE_CORRECTED" and c.status == "WARN"))
                marginal = guard_change(render(ids - {p.id}), text, proposal=p, verified_alpha=renamings.get(p.id))
                novel.update(c.code for c in marginal.checks if c.status == "BLOCK"
                             and c.code not in individual)
            # The individual report already contains the attributed warning.
            duplicates = covered - novel
            remaining = [c for c in report.checks if c.status != "BLOCK" or c.code not in duplicates]
            report = ValidationReport(checks=remaining, change_class=(
                "UNSUPPORTED_DRIFT" if any(c.status == "BLOCK" for c in remaining) else "EQUIVALENT"
            ))
        for check in report.checks:
            check.anchor = a
            check.details["proposal_ids"] = sorted(ids)
        reports.append(report)
    return reports


def _evaluate(
    state: ProjectState, originals: dict[str, bytes], *,
    mode: Mode = "accepted", shared_policy: SharedPolicy = "reject",
) -> tuple[ValidationReport, PatchResult | None]:
    reports = {}
    maps = {}
    renamings = {}
    try:
        result = apply_patches(state, originals, mode=mode, shared_policy=shared_policy)
    except PatchError as exc:
        result, failure = None, _blocked(exc)
    else:
        renamings = verified_alpha_renamings(state, originals, result.merged,
                                             selected_ids=result.selected_ids)
    for p in state.proposals:
        report, _ = _guard_proposal(state, p, originals, maps, renamings.get(p.id))
        p.guard_status = report.status
        p.guard_checks = report.checks
        p.change_class = report.change_class
        reports[p.id] = report
    if result is None:
        return failure, None
    selected = [r for pid, r in reports.items() if pid in result.selected_ids]
    selected.extend(_interactions(state, result, renamings))
    selected.append(validate_merged(state, originals, result.merged, selected_ids=result.selected_ids))
    return _combine(selected), result


class PaperStudioService:
    """A registry of open stores. Reopen the directory to resume in a new process."""

    def __init__(self) -> None:
        self._stores: dict[str, ProjectStore] = {}
        self._lock = RLock()

    def _register(self, store: ProjectStore, project: Project) -> Project:
        with self._lock:
            previous = self._stores.get(project.id)
            if previous and previous.project_dir != store.project_dir:
                raise ValueError("A different copy of this project is already open")
            self._stores[project.id] = store
        return project

    def _store(self, project_id: str) -> ProjectStore:
        with self._lock:
            if project_id not in self._stores:
                raise KeyError(f"Unknown project: {project_id}")
            return self._stores[project_id]


    def open_project(
        self, path: str | Path, project_dir: str | Path | None = None, *,
        compare_path: str | Path | None = None, name: str | None = None,
        companion_pdf: str | Path | None = None,
    ) -> Project:
        source = Path(path).resolve(strict=True)
        if source.is_dir() and (source / "project.sqlite3").is_file() and not project_dir:
            return self.load_project(source)
        root = Path(project_dir).resolve() if project_dir else source.with_suffix(".paperproject")
        store = ProjectStore(root)
        if root.exists() and (not root.is_dir() or any(root.iterdir())):
            raise FileExistsError(f"Choose a new or empty project directory: {root}")
        bundle = ingest(source, compare_path=compare_path, render_dir=root / "artifacts" / "render")
        project = Project(name=name or source.stem, project_dir=str(root),
                          entrypoint=bundle.entrypoint, format=bundle.format)
        state = ProjectState(project=project, files=bundle.files, nodes=bundle.nodes,
                             warnings=bundle.warnings, bib_keys=bundle.bib_keys, pdf_pages=bundle.pdf_pages)
        if companion_pdf is not None:
            self._stage_pdf(store, state, Path(companion_pdf).read_bytes(), root / "artifacts")
        state.validation, _ = _evaluate(state, bundle.objects)
        return self._register(store, store.create(state, bundle.objects).project)

    def load_project(self, project_dir: str | Path) -> Project:
        store = ProjectStore(project_dir)
        return self._register(store, store.load().project)

    def close_project(self, project_id: str) -> None:
        with self._lock:
            self._stores.pop(project_id)

    def provider_gateway(self, project_id: str, *, budget: Budget | None = None) -> ProviderGateway:
        from .providers import ProviderGateway

        return ProviderGateway(self._store(project_id).project_dir, budget=budget)

    def _with_ledger(self, state: ProjectState) -> ProjectState:
        # Authorizations and usage never roll back with manuscript edits.
        if (Path(state.project.project_dir) / "provider.sqlite3").is_file():
            gateway = self.provider_gateway(state.project.id)
            state.consents, state.model_runs = gateway.consents(), gateway.runs()
        return state

    def get_state(self, project_id: str) -> ProjectState:
        return self._with_ledger(self._store(project_id).load())

    def history(self, project_id: str) -> list[DecisionEvent]:
        return self._store(project_id).history()


    def _current(self, project_id: str, expected_version: int | None) -> ProjectState:
        state = self._store(project_id).load()
        if state.project.id != project_id:
            raise ValueError("Project directory has been replaced")
        if expected_version is not None and state.project.version != expected_version:
            raise VersionConflict(expected_version, state.project.version)
        return state

    def _originals(self, state: ProjectState) -> dict[str, bytes]:
        store = self._store(state.project.id)
        return {file.id: store.read_object(file.sha256) for file in state.files}

    def sync_external_source(
        self, project_id: str, files: dict[str, bytes], *, expected_version: int | None = None,
    ) -> ProjectState:
        """Reparse external files relative to the project, preserving undo history.

        The previous revision owns its annotations, sign-offs and PDF coordinates.
        They cannot be reused against newly ingested source offsets.
        """
        previous = self._current(project_id, expected_version)
        if previous.project.format not in {"latex", "markdown"}:
            raise ValueError("External sync requires a LaTeX or Markdown source project")
        if not files or not all(isinstance(k, str) and isinstance(v, bytes) for k, v in files.items()):
            raise ValueError("Provide relative source paths and file bytes")
        store = self._store(project_id)
        sources = {f.path: store.read_object(f.sha256) for f in previous.files}
        entry = previous.project.entrypoint
        if entry not in sources:
            raise ValueError("Missing project entrypoint")
        paths = validated_source_paths((name, name) for name in sources.keys() | files.keys())
        if all(sources.get(k) == v for k, v in files.items()):
            return self._with_ledger(previous)
        with TemporaryDirectory(dir=store.project_dir) as tmp:
            root = Path(tmp)
            for name, data in (sources | files).items():
                target = root / paths[name]
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            bundle = ingest(root / paths[entry])
            present = {f.path for f in bundle.files}
            # Preserve previously imported assets that are no longer referenced
            # by the entrypoint, without creating editable orphan nodes.
            extras = Manuscript(root / paths[entry], bundle.format)
            for name in sources:
                if name not in present:
                    extras.add_file(root / paths[name])
            if unknown := files.keys() - sources.keys() - present:
                raise ValueError(f"Unreferenced new source paths: {sorted(unknown)}")
            bundle.files.extend(extras.result.files)
            bundle.objects.update(extras.result.objects)
            bundle.bib_keys = list(dict.fromkeys(bundle.bib_keys + extras.result.bib_keys))
        state = ProjectState(project=previous.project, files=bundle.files, nodes=bundle.nodes,
                             warnings=bundle.warnings, bib_keys=bundle.bib_keys)
        state.validation, _ = _evaluate(state, bundle.objects)
        with self._lock:
            saved = store.sync_sources(state, bundle.objects, expected_version=previous.project.version)
            if previous.companion_pdf_sha256:
                target = store.project_dir / "artifacts/pdf/original.pdf"
                _check_artifact_path(target)
                target.unlink(missing_ok=True)
            self._discard_obsolete_pages(store.project_dir, previous.pdf_pages, saved)
        return self._with_ledger(saved)

    @staticmethod
    def _stage_pdf(store: ProjectStore, state: ProjectState, data: bytes, artifacts: Path) -> None:
        if b"%PDF-" not in data[:1024]:
            raise ValueError("Missing PDF header")
        try:
            pages = render_pdf_pages(data, artifacts / "render")
        except RuntimeError as exc:
            raise ValueError("Cannot render companion PDF") from exc
        if not pages:
            state.warnings.append("PyMuPDF unavailable. Original PDF retained without page previews.")
        digest = sha256(data).hexdigest()
        store._put_object(digest, data)
        state.companion_pdf_sha256 = digest
        state.pdf_pages = pages + [p for p in state.pdf_pages if p.side == "after"]
        (artifacts / "pdf").mkdir(parents=True, exist_ok=True)
        (artifacts / "pdf" / "original.pdf").write_bytes(data)

    @staticmethod
    def _publish_pdf(staged: Path, root: Path) -> None:
        for source in staged.glob("*/*"):
            target = root / "artifacts" / source.relative_to(staged)
            _check_artifact_path(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            source.replace(target)

    @staticmethod
    def _discard_obsolete_pages(root: Path, old_pages, state: ProjectState) -> None:
        # Only retire artifacts owned by the previous revision. Never use a
        # serialized filename as a deletion path.
        current = {(p.side, p.page) for p in state.pdf_pages}
        for page in old_pages:
            if (page.side, page.page) in current:
                continue
            target = root / "artifacts/render" / f"{page.side}_p{page.page:03d}.png"
            _check_artifact_path(target)
            target.unlink(missing_ok=True)
        if not state.revised_pdf_sha256 and state.project.format == "latex" and any(p.side == "after" for p in old_pages):
            target = root / "artifacts/pdf/revised.pdf"
            _check_artifact_path(target)
            target.unlink(missing_ok=True)

    def _locate_proposals(self, state: ProjectState, proposals: list[Proposal]) -> None:
        if not proposals or (not state.companion_pdf_sha256 and state.project.format not in ("pdf", "pdf_compare")):
            return
        store = self._store(state.project.id)
        pdfs = {f.path.startswith("comparison/"): f.sha256 for f in state.files
                if f.media_type == "application/pdf"}
        if state.companion_pdf_sha256:
            pdfs[False] = state.companion_pdf_sha256
        files = {f.id: f for f in state.files}
        nodes = {n.id: n for n in state.nodes}
        maps, batches = {}, defaultdict(list)
        for proposal in proposals:
            for anchor in proposal.source_anchors:
                source = files.get(anchor.source_file_id)
                if source is None or not source.encoding:
                    continue
                comparison = state.project.format == "pdf_compare" and source.path.startswith("comparison/")
                digest = pdfs.get(comparison)
                if not digest:
                    continue
                if source.id not in maps:
                    maps[source.id] = SourceMap(store.read_object(source.sha256))
                text = maps[source.id].text[anchor.char_start:anchor.char_end]
                node = nodes.get(anchor.node_id)
                context = node.text if node else ""
                order = node.order_index if node else len(nodes)
                batches[digest].append((order, anchor, (text or context, context)))
        for digest, batch in batches.items():
            batch.sort(key=lambda item: (item[0], item[1].char_start))
            results = locate_many_on_pdf(store.read_object(digest), [query for _, _, query in batch])
            for (_, anchor, _), match in zip(batch, results, strict=True):
                anchor.pdf_page, anchor.pdf_rects, anchor.pdf_match_confidence = match
                anchor.pdf_page_rects = match.page_rects
        for proposal in proposals:
            if proposal.source_anchors:
                proposal.match_confidence = confidence_tier(proposal.source_anchors[0].pdf_match_confidence)

    def attach_pdf(
        self, project_id: str, pdf_path: str | Path, *, expected_version: int | None = None,
    ) -> ProjectState:
        state = self._current(project_id, expected_version)
        store = self._store(project_id)
        old_pages = state.pdf_pages
        with TemporaryDirectory(dir=store.project_dir) as tmp:
            staged = Path(tmp)
            self._stage_pdf(store, state, Path(pdf_path).read_bytes(), staged)
            self._locate_proposals(state, state.proposals)
            # A stale writer must not replace the active revision's images.
            with self._lock:
                saved = self._commit(state, "attach_pdf")
                self._publish_pdf(staged, store.project_dir)
                self._discard_obsolete_pages(store.project_dir, old_pages, saved)
            return saved

    @staticmethod
    def _locate_revised(state: ProjectState, originals: dict[str, bytes], patch: PatchResult,
                        pdf: bytes) -> None:
        view = project_merged_view(state, originals, patch, mode=state.preview_mode or "preview")
        blocks = {b.node_id: b for b in view.blocks}
        locations = {}
        for index, block in enumerate(view.blocks):
            for segment in block.segments:
                if segment.text:
                    for pid in segment.proposal_ids:
                        locations.setdefault(pid, (index, block))
        edits = defaultdict(list)
        for group in patch.edits.values():
            for edit in group:
                edits[edit.proposal_id].append(edit)
        queries = []
        for proposal in state.proposals:
            anchor = next(iter(proposal.source_anchors), None)
            order, block = locations.get(proposal.id, (len(blocks), blocks.get(anchor.node_id) if anchor else None))
            context = block.text if block else ""
            if proposal.id in edits:
                # A deletion has no glyphs. For a move use the actual destination.
                text = next((e.text for e in edits[proposal.id] if e.text.strip()), "")
            elif anchor and anchor.source_file_id in originals:
                original = originals[anchor.source_file_id][anchor.byte_start:anchor.byte_end]
                text = original.decode("utf-8") or context
            else:
                text = context
            queries.append((order, proposal, (text, context)))
        queries.sort(key=lambda row: row[0])
        matches = locate_many_on_pdf(pdf, [q for _, _, q in queries])
        for (_, proposal, _), match in zip(queries, matches, strict=True):
            proposal.after_pdf_page, proposal.after_pdf_rects, proposal.after_pdf_match_confidence = match
            proposal.after_pdf_page_rects = match.page_rects

    def compile_preview_pdf(
        self, project_id: str, *, mode: Mode = "preview", shared_policy: SharedPolicy = "reject",
        allow_network_bundle: bool = True,
    ) -> tuple[ProjectState, str, str]:
        """Compile a review snapshot. The export guard still applies independently."""
        state = self._current(project_id, None)
        if state.project.format != "latex":
            return state, "failed", "A LaTeX source project is required for recompilation."
        originals = self._originals(state)
        try:
            patch = apply_patches(state, originals, mode=mode, shared_policy=shared_policy)
        except PatchError as exc:
            return state, "failed", f"{exc.code}: {exc}"
        store = self._store(project_id)
        paths = {f.id: Path(f.path) for f in state.files}
        entrypoint = Path(state.project.entrypoint)
        logs = []
        old_pages = state.pdf_pages
        with TemporaryDirectory(dir=store.project_dir) as tmp:
            staged = Path(tmp)
            original = staged / "pdf/original.pdf"
            revised = staged / "pdf/revised.pdf"
            if not any(p.side == "before" for p in state.pdf_pages):
                if state.companion_pdf_sha256:
                    data = store.read_object(state.companion_pdf_sha256)
                else:
                    status, log = compile_latex_to_pdf(originals, paths, entrypoint, original,
                                                       allow_network_bundle=allow_network_bundle)
                    logs.append(log)
                    if status != "compiled":
                        return state, status, log
                    data = original.read_bytes()
                self._stage_pdf(store, state, data, staged)
            self._locate_proposals(state, state.proposals)
            status, log = compile_latex_to_pdf(patch.merged, paths, entrypoint, revised,
                                               allow_network_bundle=allow_network_bundle)
            logs.append(log)
            if status != "compiled":
                return self.get_state(project_id), status, "\n".join(logs)
            data = revised.read_bytes()
            after = render_pdf_pages(data, staged / "render", side="after")
            state.pdf_pages = [p for p in state.pdf_pages if p.side == "before"] + after
            state.revised_pdf_sha256 = sha256(data).hexdigest()
            store._put_object(state.revised_pdf_sha256, data)
            state.preview_mode = mode
            state.rendered_compile_mode = mode
            state.rendered_proposal_ids = _rendered_ids(patch)
            state.rendered_input_sha256 = _render_digest(patch)
            state.revised_pdf_stale = False
            self._locate_revised(state, originals, patch, data)
            with self._lock:
                saved = self._commit(state, "compile_preview_pdf")
                self._publish_pdf(staged, store.project_dir)
                self._discard_obsolete_pages(store.project_dir, old_pages, saved)
            return saved, "compiled", "\n".join(logs)

    def make_anchor(self, project_id: str, node_id: str, start: int, end: int) -> Anchor:
        state = self._current(project_id, None)
        node = next((n for n in state.nodes if n.id == node_id), None)
        if node is None:
            raise KeyError(f"Unknown node: {node_id}")
        if not 0 <= start <= end <= len(node.text):
            raise ValueError("Range must be inside the selected node")
        a = node.anchor
        source = SourceMap(self._store(project_id).read_object(a.source_sha256))
        span = source.anchor(a.source_file_id, a.char_start + start, a.char_start + end,
                             occurrence_id=a.occurrence_id, node_id=node.id)
        span.pdf_page, span.pdf_rects = a.pdf_page, a.pdf_rects
        return span

    @staticmethod
    def _refresh_staleness(state: ProjectState, action: str, originals: dict[str, bytes],
                           accepted: PatchResult | None) -> None:
        if not state.revised_pdf_sha256 or action in {
            "compile_preview_pdf", "attach_pdf", "set_reading_status", "acknowledge",
            "add_dependencies", "add_claims", "remove_claim",
        }:
            return
        mode = state.rendered_compile_mode or state.preview_mode
        if mode == "preview":
            if action in {"accept", "reject", "deferred", "batch_decide_proposals"}:
                return
            # Decisions leave the compiled preview frozen. Compare custom
            # wording against the same selection, even after a rejection.
            rendered = set(state.rendered_proposal_ids)
            proposals = [
                p if p.status == "custom" else p.model_copy(update={"status": "accept"})
                for p in state.proposals if p.id in rendered or p.status == "custom"
                or (action in {"add_proposals", "regenerate"} and p.status in {"accept", "pending"})
            ]
            snapshot = state.model_copy(update={"proposals": proposals})
            try:
                accepted = apply_patches(snapshot, originals, shared_policy="all_occurrences")
            except PatchError:
                accepted = None
        state.revised_pdf_stale = (
            accepted is None or _rendered_ids(accepted) != sorted(state.rendered_proposal_ids)
            or (state.rendered_input_sha256 is not None and _render_digest(accepted) != state.rendered_input_sha256)
            or (state.rendered_input_sha256 is None and action in {"custom", "regenerate"})
        )

    def _commit(self, state: ProjectState, action: str, proposal_id: str | None = None) -> ProjectState:
        _check_links(state)
        originals = self._originals(state)
        state.validation, accepted = _evaluate(state, originals)
        self._refresh_staleness(state, action, originals, accepted)
        store = self._store(state.project.id)
        with self._lock:
            saved = store.save(
                state, action=action, proposal_id=proposal_id, expected_version=state.project.version,
            )
        return self._with_ledger(saved)

    def add_proposals(
        self, project_id: str, proposals: Iterable[Proposal], dependencies: Iterable[Dependency] | None = None,
        *, replace: bool = False, expected_version: int | None = None,
    ) -> ProjectState:
        state = self._current(project_id, expected_version)
        if replace:
            state.proposals.clear()
            state.dependencies.clear()
        first_new = len(state.proposals)
        for value in proposals:
            p = Proposal.model_validate(value).model_copy(deep=True)
            p.author_signoff = None  # Only an explicit author decision may grant a waiver.
            p.after_pdf_page = p.after_pdf_match_confidence = None
            p.after_pdf_rects = []
            p.after_pdf_page_rects = {}
            if not p.source_anchors:
                p.source_anchors = [op.anchor for op in p.suggested_ops]
            state.proposals.append(p)
        self._locate_proposals(state, state.proposals[first_new:])
        state.dependencies.extend(Dependency.model_validate(d) for d in dependencies or ())
        return self._commit(state, "regenerate" if replace else "add_proposals")

    def regenerate(
        self, project_id: str, proposals: Iterable[Proposal], dependencies: Iterable[Dependency] | None = None,
        *, expected_version: int | None = None,
    ) -> ProjectState:
        return self.add_proposals(project_id, proposals, dependencies, replace=True,
                                  expected_version=expected_version)

    def add_dependencies(
        self, project_id: str, dependencies: Iterable[Dependency], *, expected_version: int | None = None,
    ) -> ProjectState:
        state = self._current(project_id, expected_version)
        state.dependencies.extend(Dependency.model_validate(d) for d in dependencies)
        return self._commit(state, "add_dependencies")


    def add_claims(
        self, project_id: str, claims: Iterable[Claim], *, expected_version: int | None = None,
        replace: bool = False,
    ) -> ProjectState:
        state = self._current(project_id, expected_version)
        if replace:
            state.claims.clear()
        source_maps: dict[str, SourceMap] = {}
        files = {file.id: file for file in state.files}
        for value in claims:
            claim = Claim.model_validate(value)
            anchors = [*claim.anchors, *(r.evidence_anchor for r in claim.relations if r.evidence_anchor)]
            for a in anchors:
                file = files.get(a.source_file_id)
                if not file or file.sha256 != a.source_sha256:
                    raise ValueError("Claim evidence is not anchored to this project")
                if file.id not in source_maps:
                    source_maps[file.id] = SourceMap(self._store(project_id).read_object(file.sha256))
                actual = source_maps[file.id].anchor(file.id, a.char_start, a.char_end)
                if (a.original_span_sha256, a.byte_start, a.byte_end) != (
                    actual.original_span_sha256, actual.byte_start, actual.byte_end
                ):
                    raise ValueError("Stale evidence span")
            state.claims.append(claim)
        return self._commit(state, "add_claims")

    def remove_proposal(
        self, project_id: str, proposal_id: str, *, expected_version: int | None = None,
    ) -> ProjectState:
        state = self._current(project_id, expected_version)
        state.proposals.remove(_proposal(state, proposal_id))
        if any(d.target_proposal_id == proposal_id for d in state.dependencies):
            raise ValueError("A retained proposal depends on this proposal")
        state.dependencies = [d for d in state.dependencies if d.source_proposal_id != proposal_id]
        return self._commit(state, "remove_proposal", proposal_id)

    def remove_claim(
        self, project_id: str, claim_id: str, *, expected_version: int | None = None,
    ) -> ProjectState:
        state = self._current(project_id, expected_version)
        if not any(c.id == claim_id for c in state.claims):
            raise KeyError(f"Unknown claim: {claim_id}")
        state.claims = [c for c in state.claims if c.id != claim_id]
        for p in state.proposals:
            p.claim_ids = [i for i in p.claim_ids if i != claim_id]
        return self._commit(state, "remove_claim")

    def decide_proposal(
        self, project_id: str, proposal_id: str, decision: DecisionInput, *,
        expected_version: int | None = None, accept_dependencies: Iterable[str] = (),
    ) -> ProjectState:
        state = self._current(project_id, expected_version)
        p = _proposal(state, proposal_id)
        # Resolve the entire decision against one revision. A missing ID or
        # concurrent edit cannot leave half of a dependency group accepted.
        for dep_id in accept_dependencies:
            if decision != "accept" or dep_id == proposal_id:
                raise ValueError("Dependencies can be accepted only with their consumer")
            dependency = _proposal(state, dep_id)
            if dependency.status != "custom":
                dependency.status = "accept"
        self._set_decision(p, decision)
        return self._commit(state, "reset" if decision == "pending" else decision, proposal_id)

    @staticmethod
    def _set_decision(proposal: Proposal, decision: str) -> None:
        if decision not in get_args(DecisionInput):
            raise ValueError("Use edit_proposal for a custom decision")
        proposal.status = decision
        if decision == "pending":
            proposal.custom_ops.clear()
            proposal.author_signoff = None

    def batch_decide_proposals(
        self, project_id: str, decisions: dict[str, str], *, expected_version: int | None = None,
    ) -> ProjectState:
        """Apply and validate a group of decisions as one undoable revision."""
        state = self._current(project_id, expected_version)
        if not decisions:
            return self._with_ledger(state)
        by_id = {p.id: p for p in state.proposals}
        for pid, decision in decisions.items():
            if pid not in by_id:
                raise KeyError(f"Unknown proposal: {pid}")
            self._set_decision(by_id[pid], decision)
        return self._commit(state, "batch_decide_proposals")

    def set_reading_status(
        self, project_id: str, proposal_id: str, status: ReadingStatus, *,
        expected_version: int | None = None,
    ) -> ProjectState:
        if status not in get_args(ReadingStatus):
            raise ValueError(f"Unknown reading status: {status}")
        state = self._current(project_id, expected_version)
        proposal = _proposal(state, proposal_id)
        if proposal.reading_status == status:
            return self._with_ledger(state)
        proposal.reading_status = status
        return self._commit(state, "set_reading_status", proposal_id)

    def acknowledge_proposal(
        self, project_id: str, proposal_id: str, reason: str, *,
        codes: Iterable[str] | None = None, expected_version: int | None = None,
    ) -> ProjectState:
        """Record a human review without changing the proposal's selection."""
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("Author review requires a reason")
        state = self._current(project_id, expected_version)
        p = _proposal(state, proposal_id)
        originals = self._originals(state)
        # Evaluate even a pending proposal as selected, including conflicts,
        # dependencies and merged references, before recording a decision.
        trial = state.model_copy(deep=True)
        candidate = _proposal(trial, proposal_id)
        if candidate.status != "custom":
            candidate.status = "accept"
        merged, _ = _evaluate(trial, originals)
        hard = {c.code for c in merged.checks if c.status == "BLOCK" and c.code not in _SIGNABLE}
        if hard:
            raise ValueError(f"Cannot acknowledge hard checks: {sorted(hard)}")
        report, digest = _guard_proposal(state, p, originals, {})
        risks = {c.code for c in report.checks if c.status == "BLOCK"}
        requested = risks if codes is None else {codes} if isinstance(codes, str) else set(codes)
        if not digest or not requested or not requested <= (risks & _SIGNABLE):
            raise ValueError("Only active scientific BLOCK codes can be acknowledged")
        if p.author_signoff:
            requested = requested | set(p.author_signoff.codes)
        p.author_signoff = AuthorSignOff(pair_sha256=digest, codes=sorted(requested), reason=reason.strip())
        return self._commit(state, "acknowledge", proposal_id)

    def edit_proposal(
        self, project_id: str, proposal_id: str, new_text: str | None = None, *,
        custom_ops: Iterable[PatchOp] | None = None, expected_version: int | None = None,
    ) -> ProjectState:
        if (new_text is None) == (custom_ops is None):
            raise ValueError("Provide either new_text or custom_ops")
        state = self._current(project_id, expected_version)
        p = _proposal(state, proposal_id)
        if custom_ops is not None:
            ops = [PatchOp.model_validate(op) for op in custom_ops]
            if not ops:
                raise ValueError("A custom edit requires an operation")
        else:
            prior = p.custom_ops if p.status == "custom" else p.suggested_ops
            if (p.kind == "merge" and sum(op.op == "replace" for op in prior) == 1
                    and all(op.op in {"replace", "delete"} for op in prior)):
                ops = [op.model_copy(update={"new_text": new_text}) if op.op == "replace" else op
                       for op in prior]
            elif len(prior) == 1 and prior[0].op == "insert":
                op = prior[0]
                ops = [PatchOp(op="insert", anchor=op.anchor, target_anchor=op.target_anchor,
                               new_text=new_text)]
            elif len(prior) == 1 and prior[0].op == "delete" and prior[0].target_anchor:
                ops = [PatchOp(op="delete", anchor=prior[0].anchor),
                       PatchOp(op="insert", anchor=prior[0].target_anchor, new_text=new_text)]
            elif len(prior) == 2 and {op.op for op in prior} == {"insert", "delete"}:
                ops = [op if op.op == "delete" else PatchOp(
                    op="insert", anchor=op.anchor, target_anchor=op.target_anchor, new_text=new_text
                ) for op in prior]
            elif len(prior) == 1 or (not prior and len(p.source_anchors) == 1):
                anchor = prior[0].anchor if prior else p.source_anchors[0]
                ops = [PatchOp(op="replace", anchor=anchor, new_text=new_text)]
            else:
                raise ValueError("Ambiguous edit: supply explicit custom_ops for this proposal")
        p.author_signoff = None
        p.custom_ops = ops
        p.status = "custom"
        return self._commit(state, "custom", proposal_id)

    def reset_proposal(
        self, project_id: str, proposal_id: str, *, expected_version: int | None = None,
    ) -> ProjectState:
        return self.decide_proposal(project_id, proposal_id, "pending", expected_version=expected_version)

    def restore_original(self, project_id: str, *, expected_version: int | None = None) -> ProjectState:
        """Clear decisions and custom text, retaining diagnostics and undo history."""
        state = self._current(project_id, expected_version)
        for p in state.proposals:
            p.status = "pending"
            p.custom_ops.clear()
            p.author_signoff = None
        return self._commit(state, "restore")

    def _navigate(self, project_id: str, expected_version: int | None, *, redo: bool) -> ProjectState:
        with self._lock:
            previous = self._current(project_id, expected_version)
            store = self._store(project_id)
            state = (store.redo if redo else store.undo)(expected_version=previous.project.version)
            if previous.companion_pdf_sha256 != state.companion_pdf_sha256:
                digest = state.companion_pdf_sha256
                with TemporaryDirectory(dir=store.project_dir) as tmp:
                    staged = Path(tmp)
                    if digest:
                        self._stage_pdf(store, state, store.read_object(digest), staged)
                    else:
                        target = store.project_dir / "artifacts/pdf/original.pdf"
                        _check_artifact_path(target)
                        target.unlink(missing_ok=True)
                        if state.project.format in ("pdf", "pdf_compare"):
                            original = next(f for f in state.files if f.media_type == "application/pdf")
                            render_pdf_pages(store.read_object(original.sha256), staged / "render")
                    self._publish_pdf(staged, store.project_dir)
            if previous.revised_pdf_sha256 != state.revised_pdf_sha256 and state.revised_pdf_sha256:
                data = store.read_object(state.revised_pdf_sha256)
                with TemporaryDirectory(dir=store.project_dir) as tmp:
                    staged = Path(tmp)
                    (staged / "pdf").mkdir()
                    (staged / "pdf/revised.pdf").write_bytes(data)
                    render_pdf_pages(data, staged / "render", side="after")
                    self._publish_pdf(staged, store.project_dir)
            if previous.pdf_pages != state.pdf_pages or previous.revised_pdf_sha256 != state.revised_pdf_sha256:
                self._discard_obsolete_pages(store.project_dir, previous.pdf_pages, state)
            return self._with_ledger(state)

    def undo(self, project_id: str, *, expected_version: int | None = None) -> ProjectState:
        return self._navigate(project_id, expected_version, redo=False)

    def redo(self, project_id: str, *, expected_version: int | None = None) -> ProjectState:
        return self._navigate(project_id, expected_version, redo=True)

    def get_merged_view(
        self, project_id: str, mode: Mode = "accepted", *, shared_policy: SharedPolicy = "reject",
    ) -> MergedView:
        state = self._current(project_id, None)
        return render_merged_preview(state, self._originals(state), mode=mode, shared_policy=shared_policy)

    render_merged_preview = get_merged_view

    def validate_project(
        self, project_id: str, *, mode: Mode = "accepted", shared_policy: SharedPolicy = "reject",
    ) -> ValidationReport:
        state = self._current(project_id, None)
        report, _ = _evaluate(state, self._originals(state), mode=mode, shared_policy=shared_policy)
        return report

    def export_project(
        self, project_id: str, output_dir: str | Path, *, compile_tex: bool = False,
        shared_policy: SharedPolicy = "reject", expected_version: int | None = None,
    ) -> ExportResult:
        """Publish only the exact revision validated here, never a pending preview."""
        state = self._current(project_id, expected_version)
        originals = self._originals(state)
        validation, result = _evaluate(state, originals, shared_policy=shared_policy)
        if result is None or validation.status == "BLOCK":
            return ExportResult(success=False, output_dir=str(output_dir), validation=validation)
        output = export_files(state, originals, result, output_dir,
                              validation=validation, compile_tex=compile_tex)
        output.warnings.extend(state.warnings)
        return output

    restore_export = staticmethod(restore_export)
