"""Single project API for UI, CLI and automation. No network access on startup."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Iterable
from contextlib import nullcontext
from dataclasses import dataclass, field
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from threading import RLock
from typing import TYPE_CHECKING, Any, Literal, get_args

from .guard import guard_change, validate_merged
from .guard._merged import verified_alpha_renamings
from .guard._science import align_relocations
from .ingest import SourceMap, ingest
from .ingest.pdf_locator import confidence_tier, locate_many_on_pdf, render_pdf_pages
from .manuscript.binding import bind_state, bind_tree, measure_tree
from .manuscript.grounding import ground_proposals, grounding_blockers, invalidate_downstream, reconcile_sources
from .models import (
    Anchor, AuthorSignOff, BlockingReason, CandidateAssessment, Claim, DecisionEvent, Dependency,
    EvidenceRequirement, ExportResult, MergedView, PatchOp, Project, ProjectState, Proposal,
    ReadingStatus, ReleaseCertificate, ValidationCheck, ValidationReport,
)
from .patch import PatchError, PatchResult, apply_patches
from .patch.companion import assess_companion, clear_companion_locations
from .patch.engine import _merge_for_review, effective_ops, validate_payload, validate_span
from .patch.export import _check_links as _check_artifact_path
from .patch.export import _destination, _pdf_path, _publish, _write
from .patch.export import compile_latex_to_pdf, export_files, restore_export, validated_source_paths
from .patch.preview import project_merged_view
from .providers.base import is_truncated
from .storage import ProjectStore, VersionConflict, _candidate_trees
from .storage.snapshot import (
    by_path, capture_original, complete_bundle, layout_digests, layout_transition, prewarm_layout, read_original_bundle,
)

if TYPE_CHECKING:
    from .models import ExpositionPlan
    from .providers import Budget, ProviderGateway
    from .v8.compiler import CompiledPlanResult
    from .v8.materialize import MaterializedRevision

Mode = Literal["accepted", "preview"]
SharedPolicy = Literal["reject", "all_occurrences"]
DecisionInput = Literal["accept", "reject", "pending", "deferred"]


def analysis_execution_status(outcome: Any) -> str:
    """Read the terminal state, including stop gates from older pipelines."""
    trace = getattr(outcome, "pipeline_trace", None) or {}
    status = getattr(outcome, "execution_status", None) or "complete"
    if status in {"complete", "partial"} and trace.get("execution_status") not in (None, "complete"):
        status = trace["execution_status"]
    if status in {"complete", "partial"} and (
        getattr(outcome, "truncation_occurred", False) or trace.get("truncation_occurred")
        or is_truncated(getattr(outcome, "finish_reason", None)) or is_truncated(trace.get("finish_reason"))
        or getattr(outcome, "truncated_stages", None) or trace.get("truncated_stages")
    ):
        return "incomplete_truncated"
    if status == "complete" and trace.get("halted_by_stop_gate"):
        return "halted_stop_gate"
    if status == "complete" and (getattr(outcome, "uncovered_units", None) or trace.get("uncovered_units")):
        return "partial"
    return status


def _research_audit(state: ProjectState, manuscript_sha256: str, ledger: Any) -> dict[str, Any]:
    """Check independent project bindings alongside the five-pass structural audit."""
    from .research.five_pass import FivePassReconstructionLedger, audit_five_pass_ledger

    record = (FivePassReconstructionLedger(manuscript_sha256=manuscript_sha256) if ledger is None
              else FivePassReconstructionLedger.model_validate(ledger, strict=True))
    audit = audit_five_pass_ledger(record)
    issues = audit["issues"]
    delivery = record.pass5_delivery
    if ledger is None:
        issues.append("No five-pass ledger was supplied.")
        audit.update(reason="MISSING_LEDGER", at="ledger")
    elif record.manuscript_sha256 != manuscript_sha256:
        issues.append("The ledger belongs to a different manuscript snapshot.")
        audit.update(reason="STALE_MANUSCRIPT", at="manuscript_sha256")
    elif delivery and not delivery.passed:
        if audit.get("status") != "BLOCK":
            issues.append("Delivered artifact inspection failed.")
        audit.update(status="BLOCK", reason="FAILED_DELIVERY", at="delivery")
    elif "status" not in audit and (record.pass1_scientific_gaps or not record.pass3_objection_steps
                                    or not record.pass4_commitments or not delivery):
        # The legacy checker only validated steps present in the ledger.
        issues.append("Unresolved gaps or missing objection, commitment or delivery evidence.")
    elif not issues and delivery:
        digest = state.revised_pdf_sha256
        if not digest and state.project.format == "pdf":
            digest = next((f.sha256 for f in state.files if f.path == state.project.entrypoint), None)
        elif not digest and state.companion_assessment.get("causal_attribution"):
            digest = state.companion_pdf_sha256
        if not digest or state.revised_pdf_stale or not getattr(delivery, "inspected", False):
            issues.append("No current inspected delivery is bound to this manuscript.")
            audit.update(reason="UNVERIFIED_ARTIFACT", at="delivery")
        elif getattr(delivery, "artifact_sha256", "") != digest:
            issues.append("The delivered artifact digest does not match the current rendering.")
            audit.update(reason="STALE_ARTIFACT", at="delivery")
    audit["passed"] = not issues and audit["passed"] and audit.get("status", "PASS") == "PASS"
    if audit.get("status") != "BLOCK":
        audit["status"] = "PASS" if audit["passed"] else "HOLD"
    if not audit["passed"] and audit.get("reason") in {None, "COMPLETE"}:
        audit["reason"] = "INCOMPLETE"
    return audit


def _rendered_ids(result: PatchResult) -> list[str]:
    # A selected diagnostic or verbatim annotation contributes no PDF text.
    return sorted({e.proposal_id for edits in result.edits.values() for e in edits
                   if e.text or e.end > e.start})


def _render_digest(result: PatchResult) -> str:
    """Identify the exact compiler inputs, independently of the decisions."""
    manifest = sorted((fid, sha256(data).hexdigest()) for fid, data in result.merged.items())
    return sha256(json.dumps(manifest, separators=(",", ":")).encode()).hexdigest()


def _record_preview(state: ProjectState, patch: PatchResult) -> None:
    from .trace import record_activity

    record_activity(state.project.project_dir, state, station="preview", compile_tree=patch.merged, payload={
        "status": "compiled", "mode": state.rendered_compile_mode,
        "rendered_proposal_ids": state.rendered_proposal_ids,
        "rendered_input_sha256": state.rendered_input_sha256, "revised_pdf_sha256": state.revised_pdf_sha256,
    })


def _requirements(state: ProjectState) -> dict[str, set[str]]:
    required = defaultdict(set)
    for edge in state.dependencies:
        a, b = edge.source_proposal_id, edge.target_proposal_id
        if edge.kind in {"co_required", "requires_definition"}:
            required[a].add(b)
        if edge.kind == "co_required":
            required[b].add(a)
    return required


def _closure(required: dict[str, set[str]], pid: str) -> set[str]:
    group, todo = {pid}, [pid]
    while todo:
        for other in required.get(todo.pop(), ()):
            if other not in group:
                group.add(other)
                todo.append(other)
    return group


_UNSET = object()
_GATE3 = "analysis/per_edit_scores.json"
_CERTIFICATE = "v8/release_certificate.json"
_REJECTED = {"fail", "failed", "stale", "revert_recommended", "unverifiable", "cached", "unsupported_drift",
             "hold", "block", "blocked", "incomplete_truncated",
             "contradicted", "contaminated", "missing", "running", "unresolved", "indeterminate", "incomplete"}


def _vote_status(record: dict[str, Any]) -> str | None:
    verdicts = record.get("verdicts", {})
    if not isinstance(verdicts, dict):
        return "fail"
    flags = {str(v).strip().casefold() for v in (
        record.get("status"), record.get("verdict"), record.get("recommendation"),
        record.get("evidence_status"), record.get("guard_status"), record.get("change_class"), *verdicts.values(),
    )}
    if record.get("stale") or "stale" in flags:
        return "stale"
    if record.get("cached") or record.get("revert_recommended_any") or record.get("revert_recommended") or flags & _REJECTED:
        return "fail"
    votes = [record[k] for k in ("scientific_fidelity_pass", "scientific_fidelity_pass_all") if k in record]
    if votes:
        return "pass" if all(v is True for v in votes) else "fail"
    return None


def _gate3_statuses(
    state: ProjectState,
    report: dict[str, Any] | None,
    *,
    candidate_hash: str | None = None,
    allowed_candidate_hashes: Iterable[str] | None = None,
    require_binding: bool = False,
) -> dict[str, str]:
    """An aggregate cannot overrule an omitted or dissenting judge."""
    if not report:
        return {}
    rows = dict(report.get("by_proposal_id", {}))
    for row in report.get("edits", []):
        pid = row["proposal_id"]
        if pid in rows and rows[pid] != row:
            raise ValueError("Conflicting Gate 3 records")
        rows[pid] = row
    if not rows:
        rows = report
    files = sorted((f.path, f.sha256) for f in state.files)
    manuscript = sha256(json.dumps(files, ensure_ascii=False).encode()).hexdigest()
    has_manuscript_binding = report.get("manuscript_sha256") == manuscript
    stale = (report.get("manuscript_sha256") not in (None, manuscript)
             or report.get("project_revision_id") not in (None, state.project_revision_id)
             or report.get("gate3_stale_count") or report.get("gate3_stale")
             or (require_binding and not has_manuscript_binding))
    omitted = set(report.get("omitted_proposal_ids") or ())
    for harness in report.get("harnesses", []):
        omitted.update(harness.get("omitted_proposal_ids") or ())
    expected = max(report.get("harness_count", 0), report.get("required_harness_count", 0),
                   len(report.get("harnesses", [])))
    declared = {h["harness_label"] for h in report.get("harnesses", []) if "harness_label" in h}
    # Native Gate 3 packets bind original/revised edit pairs and candidate hashes.
    # ALWAYS recompute pair_hashes and proposal_set_hash whenever pair hashes or candidate_hash appear!
    pair_hashes: dict[str, str] = {}
    has_any_pair_hash = "proposal_hashes" in report or any(
        isinstance(r, dict) and "proposal_hash" in r for r in rows.values()
    )
    has_any_candidate_hash = ("candidate_hash" in report and report["candidate_hash"] is not None) or any(
        isinstance(r, dict) and (
            ("candidate_hash" in r and r["candidate_hash"] is not None)
            or (
                isinstance(r.get("scores_by_harness"), dict)
                and any(
                    isinstance(v, dict) and "candidate_hash" in v and v["candidate_hash"] is not None
                    for v in r["scores_by_harness"].values()
                )
            )
        )
        for r in rows.values()
    )
    proposal_set_hash = ""
    if has_any_pair_hash or has_any_candidate_hash or require_binding:
        from .editorial.pipeline import _edit_pairs, _proposal_pair_hash

        pair_hashes = {item["proposal_id"]: _proposal_pair_hash(item["original"], item["revised"])
                       for item in _edit_pairs(state, state.proposals)}
        proposal_set_hash = sha256(
            json.dumps({"manuscript_sha256": manuscript, "proposal_hashes": pair_hashes}, sort_keys=True).encode("utf-8")
        ).hexdigest()
        if "proposal_hashes" in report and report["proposal_hashes"] != pair_hashes:
            stale = True
    valid_candidate_hashes = (
        {candidate_hash}
        if candidate_hash
        else ({h for h in (allowed_candidate_hashes or ()) if h} | ({proposal_set_hash} if proposal_set_hash else set()))
    )
    statuses = {}
    for p in state.proposals:
        row = rows.get(p.id)
        if not isinstance(row, dict):
            continue
        votes = row.get("scores_by_harness", {})
        if not isinstance(votes, dict) or row.get("proposal_id", p.id) != p.id:
            statuses[p.id] = "fail"
            continue
        records = [report, row, *votes.values()]
        text = "\n".join(op.new_text for op in effective_ops(p) if op.new_text)
        digest = sha256(text.encode()).hexdigest()
        hashes = [rec[k] for rec in records[1:] for k in (
            "revised_text_sha256", "after_text_sha256", "after_sha256", "text_sha256"
        ) if k in rec]
        supplied_cand_hashes = [
            rec["candidate_hash"]
            for rec in records
            if isinstance(rec, dict) and "candidate_hash" in rec and rec["candidate_hash"] is not None
        ]
        if candidate_hash:
            candidate_hash_invalid = (not supplied_cand_hashes) or any(h != candidate_hash for h in supplied_cand_hashes)
        elif supplied_cand_hashes:
            candidate_hash_invalid = (
                len(set(supplied_cand_hashes)) != 1
                or any(not isinstance(h, str) or not h.strip() or h not in valid_candidate_hashes for h in supplied_cand_hashes)
            )
        else:
            candidate_hash_invalid = False
        # Verified edit binding requires recomputed hash verification; an invalid/unverifiable
        # candidate_hash ALWAYS rejects even if text or pair hashes match!
        row_pair_hash = row.get("proposal_hash")
        pair_hash_mismatch = (
            (row_pair_hash is not None and (p.id not in pair_hashes or row_pair_hash != pair_hashes[p.id]))
            or ("proposal_hashes" in report and p.id not in pair_hashes)
        )
        verified_pair_binding = (
            not pair_hash_mismatch
            and p.id in pair_hashes
            and (row_pair_hash == pair_hashes[p.id] or (report.get("proposal_hashes") or {}).get(p.id) == pair_hashes[p.id])
        )
        verified_text_binding = bool(hashes) and all(h == digest for h in hashes)
        verified_candidate_binding = bool(supplied_cand_hashes) and not candidate_hash_invalid
        has_verified_edit_binding = verified_text_binding or verified_pair_binding or verified_candidate_binding
        if (stale or p.id in (report.get("stale_proposal_ids") or ())
                or pair_hash_mismatch
                or candidate_hash_invalid
                or (require_binding and not has_verified_edit_binding)
                or any(rec.get("project_revision_id") not in (None, state.project_revision_id) for rec in records)
                or any(h != digest for h in hashes) or (p.status == "custom" and not hashes and not verified_candidate_binding)):
            statuses[p.id] = "stale"
            continue
        results = [_vote_status(rec) for rec in records]
        needs_per_harness_votes = require_binding or (
            "scientific_fidelity_pass_all" in row and "scientific_fidelity_pass" not in row
        )
        min_votes = max(expected, 1 if needs_per_harness_votes else 0)
        if "stale" in results:
            statuses[p.id] = "stale"
        elif "fail" in results or report.get("gate3_fail_count") or report.get("gate3_fail"):
            statuses[p.id] = "fail"
        elif (p.id not in omitted and not report.get("missing_required_harnesses") and declared <= votes.keys()
              and len(votes) >= min_votes and all(v == "pass" for v in results[2:])
              and ("pass" in results[2:] if needs_per_harness_votes else "pass" in results[1:])):
            statuses[p.id] = "pass"
    return statuses


def _substantive(p: Proposal) -> bool:
    try:
        validate_payload(p, effective_ops(p))
    except PatchError:
        return False
    return p.kind not in {"keep", "scientific_gap"} and any(
        (op.op == "insert" and bool(op.new_text))
        or (op.op == "delete" and op.anchor.byte_start < op.anchor.byte_end)
        or (op.op == "replace" and sha256(op.new_text.encode()).hexdigest() != op.anchor.original_span_sha256)
        for op in effective_ops(p)
    )


def _overlaps(proposals: Iterable[Proposal]) -> set[str]:
    """Find conflicting physical byte ranges, including coincident insertions."""
    spans = defaultdict(list)
    for proposal in proposals:
        for op in effective_ops(proposal):
            a = op.anchor
            if op.op != "insert":
                if (op.op == "replace" and sha256(op.new_text.encode()).hexdigest()
                        == a.original_span_sha256):
                    continue
                spans[a.source_file_id].append((a.byte_start, a.byte_end, proposal.id))
            if op.op == "insert" or op.target_anchor:
                target = op.target_anchor or a
                point = (target.byte_end if proposal.kind == "move" and proposal.move_position == "after"
                         else target.byte_start)
                spans[target.source_file_id].append((point, point, proposal.id))
    conflicts = set()
    for group in spans.values():
        previous = None
        for start, end, pid in sorted(group):
            if previous and (start < previous[1] or previous[0] == previous[1] == start == end):
                conflicts.update((previous[2], pid))
            if previous is None or end >= previous[1]:
                previous = start, end, pid
    return conflicts


def _semantic_vetoes(state: ProjectState, *supplied: dict[str, Any]) -> set[str]:
    """Union both Stage 6 projections. A positive score cannot undo a veto."""
    blocked: set[str] = set()
    all_ids = {p.id for p in state.proposals}

    def inspect(pid: str, row: Any) -> None:
        if not isinstance(pid, str) or not pid:
            raise ValueError("Missing semantic audit proposal ID")
        if isinstance(row, str):
            row = {"verdict": row}
        if not isinstance(row, dict) or row.get("proposal_id", pid) != pid:
            raise ValueError("Mismatched semantic audit record")
        if _vote_status(row) in {"fail", "stale"}:
            blocked.add(pid)

    try:
        raw = _read_artifact(state, "analysis/latest.json")
        if raw is not None:
            saved = json.loads(raw)
            if not isinstance(saved, dict) or saved.get("project_id", state.project.id) != state.project.id:
                return all_ids
            binding = saved.get("analysis_binding")
            if binding and binding.get("manuscript_sha256") != bind_state(state)["manuscript_sha256"]:
                return all_ids
            supplied = (*supplied, saved)
        for report in supplied:
            for section in (report, report.get("pipeline_trace") or {}, report.get("narrative") or {}):
                if section.get("execution_status") in {"incomplete_truncated", "blocked", "hold", "halted_stop_gate"}:
                    return all_ids
                for pid, row in (section.get("semantic_audit_by_proposal") or {}).items():
                    inspect(pid, row)
                audit = section.get("semantic_audit") or {}
                for row in audit.get("items", []):
                    inspect(row["proposal_id"], row)
    except (ValueError, TypeError, KeyError, AttributeError, OSError):
        # An unreadable review must never be interpreted as a clean review.
        return all_ids
    return blocked


def _guard_passed(p: Proposal) -> bool:
    return (p.guard_status == "PASS" and p.change_class != "UNSUPPORTED_DRIFT"
            and not any(c.status == "BLOCK" or c.code == "semantic_hold"
                        or c.details.get("semantic_status") in {"HOLD", "BLOCK"} for c in p.guard_checks))


def _check_auto_accept(state: ProjectState, proposal_ids: Iterable[str], *, explicit_batch: bool = False) -> None:
    ids = set(proposal_ids)
    if not ids:
        return
    blocked = _semantic_vetoes(state)
    for p in state.proposals:
        if p.id not in ids:
            continue
        if p.is_blocking:
            raise PatchError("blocked_severity", p.id)
        if p.id in blocked:
            raise PatchError("stage6_semantic_veto", p.id)
        # Explicit, caller-enumerated batch decisions can enter the author's
        # sign-off workflow. Selection by an automated actor always needs PASS.
        if not explicit_batch and not _guard_passed(p):
            raise PatchError("guard_not_pass", p.id)


def select_safe_pass_proposals(
    state: ProjectState, *, gate3_report: dict[str, Any] | None | object = _UNSET,
    scores: dict[str, Any] | None = None, verdicts: dict[str, str] | None = None,
    require_gate3: bool | None = None,
    require_binding: bool = False,
    candidate_hash: str | None = None,
    allowed_candidate_hashes: Iterable[str] | None = None,
) -> tuple[dict[str, str], list[dict[str, Any]]]:
    """Explicit gate3_report=None (including CLI --accept-pass) or require_binding=True requires valid bound votes."""
    if require_binding:
        require_gate3 = True
    elif require_gate3 is None:
        require_gate3 = gate3_report is not _UNSET or scores is not None or verdicts is not None
    try:
        statuses = _gate3_statuses(
            state,
            None if gate3_report is _UNSET else gate3_report,
            candidate_hash=candidate_hash,
            allowed_candidate_hashes=allowed_candidate_hashes,
            require_binding=require_binding,
        )
    except (ValueError, TypeError, AttributeError, KeyError):
        statuses = {p.id: "fail" for p in state.proposals}
    for pid, score in (scores or {}).items():
        if statuses.get(pid) in {"fail", "stale"}:
            continue
        if isinstance(score, dict):
            try:
                status = _gate3_statuses(
                    state,
                    {"by_proposal_id": {pid: score}},
                    candidate_hash=candidate_hash,
                    allowed_candidate_hashes=allowed_candidate_hashes,
                    require_binding=require_binding,
                ).get(pid)
            except (ValueError, TypeError, AttributeError, KeyError):
                status = "fail"
        elif require_binding:
            status = "fail"
        elif isinstance(score, str):
            status = score.casefold()
        else:
            status = "pass" if score is True else "fail"
        statuses[pid] = status if status in {"pass", "stale"} else "fail"
    for pid, verdict in (verdicts or {}).items():
        flag = str(verdict).strip().casefold()
        if flag in _REJECTED:
            statuses[pid] = "stale" if flag == "stale" else "fail"
    vetoes = _semantic_vetoes(state, gate3_report if isinstance(gate3_report, dict) else {})
    required = _requirements(state)
    active = {p.id for p in state.proposals if p.status in {"accept", "custom"}}
    eligible, reasons = set(), {}
    for p in state.proposals:
        if p.status not in {"pending", "accept", "custom"}:
            continue
        if p.is_blocking:
            reasons[p.id] = "blocked_severity"
        elif not _guard_passed(p):
            reasons[p.id] = "guard_not_pass"
        elif p.id in vetoes:
            reasons[p.id] = "stage6_semantic_veto"
        elif not _substantive(p):
            reasons[p.id] = "no_edit"
        elif statuses.get(p.id) in {"fail", "stale"}:
            reasons[p.id] = "gate3_" + statuses[p.id]
        elif require_gate3 and statuses.get(p.id) != "pass":
            reasons[p.id] = "gate3_unscored"
        elif p.status == "pending" and p.custom_ops:
            reasons[p.id] = "custom_edit"
        else:
            eligible.add(p.id)

    consumers = defaultdict(set)
    for pid, dependencies in required.items():
        for dep in dependencies:
            consumers[dep].add(pid)

    def prune():
        todo = [pid for pid in eligible if not required.get(pid, set()) <= eligible or pid in reasons]
        while todo:
            pid = todo.pop()
            if pid in eligible:
                eligible.remove(pid)
                reasons.setdefault(pid, "dependency")
                todo.extend(consumers[pid])

    prune()
    selected = active | eligible
    for edge in state.dependencies:
        pair = {edge.source_proposal_id, edge.target_proposal_id}
        if edge.kind == "conflicts_with" and pair <= selected:
            for pid in pair:
                reasons[pid] = "conflict"
    prune()
    for pid in _overlaps(p for p in state.proposals if p.id in active or p.id in eligible):
        reasons[pid] = "overlap"
    prune()
    decisions, skipped = {}, []
    for p in state.proposals:
        if p.status == "pending":
            if p.id in eligible:
                decisions[p.id] = "accept"
            else:
                skipped.append({"proposal_id": p.id, "reason": reasons[p.id]})
    return decisions, skipped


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
        if edge.kind == "claim_evidence":
            if (edge.source_proposal_id != edge.target_proposal_id or edge.source_proposal_id not in ids
                    or not any(c.id == edge.claim_id and c.anchors for c in state.claims)):
                raise ValueError("A claim edge requires a valid consumer and anchored evidence")
            continue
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


class _NodeIndex:
    """Look up physical spans without conflating repeated file occurrences."""

    def __init__(self, state: ProjectState):
        self.by_id = {node.id: node for node in state.nodes}
        self.boundaries = set()
        self.groups = defaultdict(list)
        for node in state.nodes:
            a = node.anchor
            self.boundaries.add((a.source_file_id, a.char_start, a.char_end))
            self.groups[a.source_file_id, a.occurrence_id].append(node)
            if a.occurrence_id:
                self.groups[a.source_file_id, ""].append(node)
        for nodes in self.groups.values():
            nodes.sort(key=lambda n: n.anchor.char_start)

    def enclosing(self, a: Anchor, end: int):
        node = self.by_id.get(a.node_id)
        if (node and node.anchor.source_file_id == a.source_file_id
                and (not a.occurrence_id or a.occurrence_id == node.anchor.occurrence_id)
                and node.anchor.char_start <= a.char_start <= end <= node.anchor.char_end):
            return node
        nodes = self.groups[a.source_file_id, a.occurrence_id]
        i = bisect_right(nodes, a.char_start, key=lambda n: n.anchor.char_start)
        if i and end <= nodes[i - 1].anchor.char_end:
            return nodes[i - 1]
        return None


def _splice_context(original: str, edits: Iterable[tuple[int, int, str]]) -> str:
    parts, cursor = [], 0
    for start, end, value in sorted(edits, key=lambda e: (e[0], e[1])):
        if start < cursor:
            raise PatchError("patch_conflict", "Overlapping operations in a single proposal")
        parts.extend((original[cursor:start], value))
        cursor = end
    parts.append(original[cursor:])
    return "".join(parts)


def _guard_proposal(
    state: ProjectState, proposal: Proposal, originals: dict[str, bytes],
    maps: dict[str, SourceMap], verified_alpha: dict[str, str] | None = None,
    index: _NodeIndex | None = None,
) -> tuple[ValidationReport, str | None]:
    """Review actual edits with local context, even for a one-word deletion."""
    ops = effective_ops(proposal)
    if proposal.is_blocking:
        return _blocked(PatchError("blocked_severity", proposal.id), proposal.id), None
    if not ops:
        if proposal.status == "custom":
            return _blocked(PatchError("invalid_patch", "No custom operations"), proposal.id), None
        return ValidationReport(), None
    index = index or _NodeIndex(state)
    fragment_move = False
    # A compiled plan may arrive as an ordinary proposal. Recognize a cut
    # and a positioned splice by their physical ranges, independently of
    # user-supplied operation labels or the presence of final punctuation.
    transfer = (any(op.op == "delete" for op in ops) and any(
        op.op == "insert" or op.op == "replace" and op.anchor.char_start == op.anchor.char_end
        for op in ops
    ) and all(op.op != "replace" or op.anchor.char_start == op.anchor.char_end for op in ops))
    if transfer or proposal.kind == "move" or any(op.op == "delete" and op.target_anchor for op in ops):
        def cuts_node(a):
            if (a.source_file_id, a.char_start, a.char_end) in index.boundaries:
                return False
            return any(n.anchor.char_start < point < n.anchor.char_end
                       for n in index.groups[a.source_file_id, a.occurrence_id]
                       for point in (a.char_start, a.char_end))

        fragment_move = any(cuts_node(op.target_anchor or op.anchor) if op.op == "insert"
                            else cuts_node(op.anchor) for op in ops)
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
        compound = not fragment_move and (transfer or proposal.kind in ("move", "merge", "split")) and len(ops) > 1
        node = None if compound else index.enclosing(a, end)
        if node is None:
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
        original = nodes[node_id].text
        try:
            pairs.append((original, _splice_context(original, edits)))
        except PatchError as exc:
            return _blocked(exc, proposal.id), None
    # Hash the exact reviewed contexts, retaining whitespace and pair boundaries.
    digest = sha256(json.dumps(pairs, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    signoff = proposal.author_signoff
    if signoff and signoff.pair_sha256 != digest:
        proposal.author_signoff = signoff = None
    reports = []
    for before, after in align_relocations(pairs):
        review = guard_change(before, after, proposal=proposal, claims=state.claims,
                              verified_alpha=verified_alpha, is_latex=state.project.format == "latex")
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
    is_latex = state.project.format == "latex"
    # Complete paragraphs can be relocated together before another block.
    # Their numbers were already checked against the corresponding source.
    blocks = {(n.anchor.source_file_id, n.anchor.char_start, n.anchor.char_end): n.text.strip()
              for n in state.nodes}
    transferred = {(e.proposal_id, blocks[fid, e.start, e.end])
                   for fid, edits in result.edits.items() for e in edits
                   if not e.text and (fid, e.start, e.end) in blocks}
    by_id = {p.id: p for p in state.proposals}
    starts = {fid: [e.start for e in edits] for fid, edits in result.edits.items()}
    for node in state.nodes:
        a = node.anchor
        positions = starts.get(a.source_file_id)
        if not positions:
            continue
        start = bisect_left(positions, a.char_start)
        stop = bisect_right(positions, a.char_end)
        if stop - start < 2:
            continue
        edits = [e for e in result.edits[a.source_file_id][start:stop]
                 if a.char_start <= e.start <= e.end <= a.char_end and not (
                     e.move_destination and e.start in (a.char_start, a.char_end)
                     and (e.proposal_id, e.text.strip()) in transferred)]
        ids = {e.proposal_id for e in edits}
        if len(ids) < 2:
            continue

        def render(included):
            return _splice_context(node.text, (
                (e.start - a.char_start, e.end - a.char_start, e.text)
                for e in edits if e.proposal_id in included
            ))

        text = render(ids)
        participants = [by_id[pid] for pid in sorted(ids)]
        verified = next((p for p in participants if p.id in renamings), None)
        combined = {k: v for pid in ids for k, v in renamings.get(pid, {}).items()}
        report = guard_change(node.text, text, proposal=verified, verified_alpha=combined or None,
                              is_latex=is_latex)
        if report.status == "BLOCK" and all(p.guard_status != "BLOCK" for p in participants):
            # A code covered on another node cannot excuse a new interaction here.
            # Compare each edit alone and in the context of all its neighbours.
            covered, novel = set(), set()
            for p in participants:
                solo = guard_change(node.text, render({p.id}), proposal=p, verified_alpha=renamings.get(p.id),
                                    is_latex=is_latex)
                individual = {c.code for c in solo.checks if c.status == "BLOCK"}
                if p.guard_exempt_intent == "illustrative_toy_example":
                    # Attribute only the exempt edit's own numbers and symbols.
                    # A neighbouring change to the same paragraph gets no waiver.
                    unmarked = guard_change(node.text, render({p.id}), is_latex=is_latex)
                    covered.update(c.code for c in unmarked.checks if c.status == "BLOCK"
                                   and c.code in {"number_drift", "math_symbol_drift"}
                                   and c.code not in individual)
                covered.update(c.code for c in p.guard_checks if c.code in individual
                               and (c.details.get("author_acknowledged")
                                    or p.change_class == "EVIDENCE_CORRECTED" and c.status == "WARN"))
                marginal = guard_change(render(ids - {p.id}), text, proposal=p,
                                        verified_alpha=renamings.get(p.id), is_latex=is_latex)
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


_DRAWING = re.compile(
    r"\\begin\s*\{(?:tikzpicture|pgfpicture|axis|groupplot|figure\*?)\}|\\(?:tikz|includegraphics)\b"
)
_INCLUDE = re.compile(r"\\(?:input|include)\b")


def _patch_state(state: ProjectState, mode: Mode) -> ProjectState:
    """Grant write access only to explicitly targeted, complete visual islands."""
    selected = [p for p in state.proposals if not p.is_blocking and (
        p.status in {"accept", "custom"} or (mode == "preview" and p.status == "pending"))]
    if not any(p.kind == "figure_upgrade" or p.allow_read_only_replace for p in selected):
        return state
    allowed = set()
    for node in state.nodes:
        if not node.read_only or not _DRAWING.search(node.text) or _INCLUDE.search(node.text):
            continue
        n = node.anchor
        touches = [(p, op) for p in selected for op in effective_ops(p)
                   if any(a and a.source_file_id == n.source_file_id and a.char_start < n.char_end
                          and (a.char_end > n.char_start or a.char_start == n.char_start)
                          for a in (op.anchor, op.target_anchor))]
        if len(touches) != 1:
            continue
        proposal, op = touches[0]
        if ((proposal.kind == "figure_upgrade" or proposal.allow_read_only_replace)
                and op.op == "replace" and op.anchor == n and not op.target_anchor
                and _DRAWING.search(op.new_text) and not _INCLUDE.search(op.new_text)):
            allowed.add(node.id)
    if not allowed:
        return state
    return state.model_copy(update={"nodes": [
        n.model_copy(update={"read_only": False}) if n.id in allowed else n for n in state.nodes
    ]})


def _evaluate(
    state: ProjectState, originals: dict[str, bytes], *,
    mode: Mode = "accepted", shared_policy: SharedPolicy = "reject", compute_reverse: bool = False,
    review_ids: set[str] | None = None, digests: dict[str, str | None] | None = None,
) -> tuple[ValidationReport, PatchResult | None]:
    reports, fresh = {}, {}
    index = _NodeIndex(state)
    maps = {}
    renamings = {}
    try:
        result = _merge_for_review(_patch_state(state, mode), originals, mode=mode,
                                   shared_policy=shared_policy, compute_reverse=compute_reverse)
    except PatchError as exc:
        result, failure = None, _blocked(exc)
    else:
        renamings = verified_alpha_renamings(state, originals, result.merged,
                                             selected_ids=result.selected_ids)
    for p in state.proposals:
        if (review_ids is not None and p.id not in review_ids and p.guard_status != "UNVERIFIED"
                and not p.author_signoff and p.guard_exempt_intent != "global_alpha_renaming"):
            reports[p.id] = ValidationReport(status=p.guard_status, checks=p.guard_checks, change_class=p.change_class)
            continue
        report, digest = _guard_proposal(state, p, originals, maps, renamings.get(p.id), index)
        if digests is not None:
            digests[p.id] = digest
        p.guard_status = report.status
        p.guard_checks = report.checks
        p.change_class = report.change_class
        reports[p.id] = fresh[p.id] = report
    if result is None:
        if failure.checks[0].code == "empty_replacement":
            # A legacy empty replacement may have intended a deletion. Diagnose
            # interactions on a private copy but never return executable bytes.
            diagnostic = state.model_copy(deep=True)
            for item in diagnostic.proposals:
                for op in (item.custom_ops if item.status == "custom" else item.suggested_ops):
                    if op.op == "replace" and not op.new_text and not op.target_anchor:
                        op.op = "delete"
            try:
                trial = _merge_for_review(diagnostic, originals, mode=mode, shared_policy=shared_policy,
                                          compute_reverse=False)
            except PatchError:
                pass
            else:
                risks = _combine([*(reports[pid] for pid in sorted(trial.selected_ids)),
                                  *_interactions(state, trial, {})])
                if risks.status == "BLOCK":
                    for check in risks.checks:
                        if check.status == "BLOCK":
                            check.details["patch_refusal"] = failure.checks[0].code
                    return risks, None
                failure = _combine([failure, risks])
        return failure, None
    selected = [r for pid, r in reports.items() if pid in result.selected_ids]
    selected.extend(_interactions(state, result, renamings))
    selected.append(validate_merged(state, originals, result.merged, selected_ids=result.selected_ids,
                                    reviewed=fresh))
    return _combine(selected), result


@dataclass
class _CandidateReview:
    """One source snapshot and the exact bytes reviewed for publication."""
    state: ProjectState
    originals: dict[str, bytes]
    patch: PatchResult | None
    assessment: CandidateAssessment
    revision: MaterializedRevision | None = None
    certificate: ReleaseCertificate | None = None
    release_failure: str = "missing_release_certificate"
    scores: dict[str, str] = field(default_factory=dict)
    artifacts: dict[str, bytes] = field(default_factory=dict)
    observed: dict[str, bytes | None] = field(default_factory=dict)


def _read_artifact(state: ProjectState, key: str) -> bytes | None:
    path = Path(state.project.project_dir) / "artifacts" / key
    _check_artifact_path(path)
    return path.read_bytes() if path.exists() else None


def _assess_gate3(review: _CandidateReview, supplied: dict[str, Any] | None) -> None:
    from .v8.fingerprint import _hash

    state, a = review.state, review.assessment
    # Inspect actual edits. A proposal labelled "keep" cannot smuggle in a replacement.
    selected = set(_rendered_ids(review.patch))
    try:
        stored = _read_artifact(state, _GATE3)
        review.observed[_GATE3] = stored
        reports = [] if stored is None else [json.loads(stored)]
        if supplied is not None and supplied not in reports:
            reports.append(supplied)
        if any(not isinstance(data, dict) for data in reports):
            raise ValueError("Invalid Gate 3 scores")
        # The persisted report is authoritative when available. Supplied
        # reports also have veto power but cannot replace recorded evidence.
        a.evidence_digests["gate3"] = _hash({
            "required": sorted(selected), "reports": reports[:1] if selected else [],
        })
        # Legacy counters describe per-edit votes while validating any supplied
        # candidate_hash against the verified candidate identity; clearance
        # strictly requires exact candidate_hash binding.
        for data in reports:
            for pid, result in _gate3_statuses(state, data, allowed_candidate_hashes={a.candidate_hash}).items():
                if review.scores.get(pid) not in {"fail", "stale"}:
                    review.scores[pid] = result
        votes = [_gate3_statuses(state, r, candidate_hash=a.candidate_hash) for r in reports] or [{}]
        missing = sorted(pid for pid in selected if any(pid not in rows for rows in votes))
        rejected = sorted(pid for pid in selected if any(rows.get(pid) in {"fail", "stale"} for rows in votes))
        if missing:
            a.missing_evidence.append(EvidenceRequirement(code="gate3_unscored", proposal_ids=missing))
        if rejected:
            stale = any(rows.get(pid) == "stale" for rows in votes for pid in rejected)
            a.evaluation_status = "STALE" if stale else "FAILED"
            a.blocking_reasons.append(BlockingReason(
                code="gate3_stale" if stale else "gate3_failed", proposal_ids=rejected,
            ))
        elif not missing:
            a.evaluation_status = "COMPLETE"
        if stored is not None and selected:
            review.artifacts[_GATE3] = stored
        elif supplied is not None and selected:
            review.artifacts[_GATE3] = json.dumps(supplied, ensure_ascii=False, allow_nan=False).encode()
    except (OSError, TypeError, ValueError, KeyError, AttributeError):
        a.evaluation_status = "UNVERIFIABLE"
        a.blocking_reasons.append(BlockingReason(code="invalid_gate3_report"))


def _assess_manuscript(review: _CandidateReview) -> None:
    from .patch.engine import is_comparison
    from .v8.fingerprint import _hash, revision_evidence_digests
    from .v8.materialize import expand_materialized_manuscript
    from .v9.baseline_audit import audit_manuscript_baseline

    state, revision, a = review.state, review.revision, review.assessment
    files = {p: b for p, b in revision.files_by_path.items() if not is_comparison(p)}
    primary_ids = {f.id for f in state.files if not is_comparison(f.path)}
    root_rev_nodes = [n for n in revision.nodes if n.anchor.source_file_id in primary_ids]
    entry = state.project.entrypoint
    a.evidence_digests.update(revision_evidence_digests(revision))
    complete = True
    asset_paths = set(files)
    if state.project.format == "latex":
        book = expand_materialized_manuscript(files, entry)
        text = book.text
        a.evidence_digests["coverage"] = _hash(book)
        # The expansion has already resolved relative and graphicspath lookups.
        # Give the flat-text baseline the same filenames, including suffixes
        # relative to include directories. Unresolved paths still fail coverage.
        for path in book.referenced_assets:
            if path in files:
                parts = Path(path).parts
                asset_paths.update(Path(*parts[i:]).as_posix() for i in range(1, len(parts)))
        complete = book.coverage_status == "COMPLETE"
        if not complete:
            a.blocking_reasons.append(BlockingReason(
                code="incomplete_manuscript_coverage", details=book.model_dump(exclude={"text"}),
            ))
        a.visual_status = "COMPLETE" if not book.missing_assets else "FAILED"
    else:
        text = "\n\n".join(n.text for n in root_rev_nodes)
        a.evidence_digests["coverage"] = _hash([entry, text])
        a.visual_status = "COMPLETE" if state.project.format == "markdown" else "UNVERIFIABLE"
        if a.visual_status != "COMPLETE":
            a.missing_evidence.append(EvidenceRequirement(code="visual_verification", status=a.visual_status))
    baseline = audit_manuscript_baseline(
        text, nodes=root_rev_nodes, asset_paths=asset_paths, bib_keys=set(state.bib_keys),
        verify_assets_and_citations=True,
    )
    a.evidence_digests["baseline"] = _hash(baseline)
    inherited = [c for c in revision.validation.checks if c.details.get("release_blocker")
                 or (c.details.get("pre_existing") and c.code not in {"symbol_before_definition", "undefined_symbol"})]
    a.baseline_clean = baseline.deliverable_clean and not inherited and complete
    for defect in baseline.defects:
        if defect.severity == "BLOCK":
            a.blocking_reasons.append(BlockingReason(
                code=defect.code, message=defect.title, details=defect.evidence,
            ))
    for check in inherited:
        a.blocking_reasons.append(BlockingReason(code=check.code, message=check.message, details=check.details))
    if not a.baseline_clean and not a.blocking_reasons:
        a.blocking_reasons.append(BlockingReason(code="baseline_unclean"))
    a.coherence_verdict = "BLOCK" if any(
        c.code in {"contextual_relocation", "relocation_boundary", "plan_mismatch"} and c.status == "BLOCK"
        for c in revision.validation.checks
    ) else "PASS"
    a.claim_audit_certified = revision.claim_audit.certified
    if not a.claim_audit_certified:
        a.blocking_reasons.append(BlockingReason(code="claim_audit_uncertified"))
    grounding = grounding_blockers(state, review.originals, set(_rendered_ids(review.patch)), revision.claim_audit,
                                   candidate_files=files)
    if any(reason.code == "unresolved_tex_asset" for reason in grounding):
        a.visual_status = "FAILED"
    a.blocking_reasons.extend(grounding)
    # v14 Science Track hard stop-gate & upstream-evidence freeze verification enforcement
    from .research.expression_track import get_frozen_anchor_node_ids, load_persisted_evidence_freezes
    from .research.science_track import check_scientific_sufficiency

    if state.project.format == "latex":
        from .ingest._visibility import visible_tex_nodes

        root_rev_nodes = visible_tex_nodes(root_rev_nodes)
    sufficiency_gate = check_scientific_sufficiency(state, root_nodes=root_rev_nodes)
    if sufficiency_gate.should_halt_polishing:
        a.blocking_reasons.append(
            BlockingReason(
                code="stop_evidence_gap",
                message=sufficiency_gate.guidance,
                details={"blocking_gaps": sufficiency_gate.blocking_gaps},
            )
        )
    if load_persisted_evidence_freezes(state.project.project_dir):
        frozen_nodes, frozen_ivs = get_frozen_anchor_node_ids(state)
        frozen_spans = [
            (
                n.anchor.source_file_id,
                n.anchor.byte_start,
                n.anchor.byte_end,
                n.anchor.char_start,
                n.anchor.char_end,
                n.id,
            )
            for n in state.nodes
            if n.id in frozen_nodes
        ]

        def _ranges_overlap(a0: int, a1: int, b0: int, b1: int) -> bool:
            if a0 == a1:
                return b0 <= a0 <= b1
            return a0 < b1 and a1 > b0

        def _matched_frozen_nodes(anc) -> set[str]:
            hits: set[str] = set()
            if anc is None:
                return hits
            if anc.node_id in frozen_nodes:
                hits.add(anc.node_id)
            # Physical file byte/char span overlap check: prevents bypassing freeze by spoofing
            # anchor.node_id to an unfrozen node while targeting a frozen node's physical span!
            for f_fid, fb0, fb1, fc0, fc1, f_nid in frozen_spans:
                if anc.source_file_id != f_fid:
                    continue
                if _ranges_overlap(anc.byte_start, anc.byte_end, fb0, fb1) or _ranges_overlap(
                    anc.char_start, anc.char_end, fc0, fc1
                ):
                    hits.add(f_nid)
            return hits

        hit_nodes: set[str] = set()
        for p in state.proposals:
            if p.status not in {"accept", "custom"}:
                continue
            # Inspect ACTUAL effective operations (never filter by p.kind — a `keep` proposal
            # turned into `status="custom"` via edit_proposal has real write custom_ops!).
            eff_ops = p.custom_ops if p.status == "custom" else p.suggested_ops
            if not eff_ops:
                continue
            for anc in p.source_anchors:
                hit_nodes.update(_matched_frozen_nodes(anc))
            for op in eff_ops:
                hit_nodes.update(_matched_frozen_nodes(op.anchor))
                if op.target_anchor is not None:
                    hit_nodes.update(_matched_frozen_nodes(op.target_anchor))
        if hit_nodes:
            a.blocking_reasons.append(
                BlockingReason(
                    code="upstream_evidence_frozen",
                    message=f"Accepted or custom edit touches anchor frozen by upstream evidence conflict ({', '.join(frozen_ivs[:6])}).",
                    details={"frozen_node_ids": sorted(hit_nodes), "frozen_intervention_ids": frozen_ivs},
                )
            )
    if a.compilation_requested:
        a.compilation_status = "COMPLETE" if (
            revision.compiler_status == "compiled" and revision.compiled_pdf
        ) else "FAILED"
        if a.compilation_status != "COMPLETE":
            a.blocking_reasons.append(BlockingReason(code="rendering_unverified", message=revision.compiler_status))


def _publish_evidence(store: ProjectStore, saved: ProjectState, previous: ProjectState) -> None:
    """Restore only registered service artifacts, never paths supplied by a proposal."""
    keys = {_GATE3, _CERTIFICATE, "v8/accepted-reject.json", "v8/accepted-all_occurrences.json"}
    for key in sorted(keys.intersection(previous.evidence_pointers.keys() | saved.evidence_pointers.keys())):
        digest = saved.evidence_pointers.get(key)
        path = store.project_dir / "artifacts" / key
        _check_artifact_path(path)
        if digest is None:
            # Leave an unrelated, more recent external review intact.
            if path.is_file() and sha256(path.read_bytes()).hexdigest() == previous.evidence_pointers[key]:
                path.unlink()
            continue
        if path.is_file():
            current = sha256(path.read_bytes()).hexdigest()
            if current == digest or current != previous.evidence_pointers.get(key):
                # An external reviewer replaced this working copy. Keep it
                # separate from the authenticated revision evidence.
                continue
        data = store.read_object(digest)
        path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=path.parent) as tmp:
            staged = Path(tmp) / "artifact"
            staged.write_bytes(data)
            if path.is_file() and sha256(path.read_bytes()).hexdigest() != previous.evidence_pointers.get(key):
                continue
            staged.replace(path)


def _evidence_current(review: _CandidateReview) -> bool:
    """Refuse a release if its sidecars changed while the manuscript was being reviewed."""
    try:
        return all(_read_artifact(review.state, k) == v for k, v in review.observed.items())
    except (ValueError, OSError):
        return False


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
        companion_pdf: str | Path | None = None, source_bundle: bool = False,
    ) -> Project:
        source = Path(path).resolve(strict=True)
        if source.is_dir() and (source / "project.sqlite3").is_file() and not project_dir:
            return self.load_project(source)
        root = Path(project_dir).resolve() if project_dir else source.with_suffix(".paperproject")
        if root.exists() and (not root.is_dir() or any(root.iterdir())):
            raise FileExistsError(f"Choose a new or empty project directory: {root}")
        root.parent.mkdir(parents=True, exist_ok=True)
        # Keep every import artifact, including SQLite and the original
        # snapshot, private until the complete directory can be published.
        with TemporaryDirectory(dir=root.parent, prefix=".paperstudio-", ignore_cleanup_errors=True) as tmp:
            stage = Path(tmp) / "project"
            store = ProjectStore(stage)
            bundle = ingest(source, compare_path=compare_path, render_dir=stage / "artifacts" / "render")
            directories = complete_bundle(bundle, source.parent if source_bundle and source.is_file() else source, root)
            project = Project(name=name or source.stem, project_dir=str(stage),
                              entrypoint=bundle.entrypoint, format=bundle.format)
            state = ProjectState(project=project, files=bundle.files, nodes=bundle.nodes,
                                 ingest_metadata=bundle.metadata, source_directories=directories,
                                 warnings=bundle.warnings, bib_keys=bundle.bib_keys, pdf_pages=bundle.pdf_pages)
            state.analysis_binding = bind_state(state)
            if "tex_metrics" in state.ingest_metadata:
                state.ingest_metadata["tex_metrics"]["analysis_binding"] = state.analysis_binding
            if companion_pdf is not None:
                self._stage_pdf(store, state, Path(companion_pdf).read_bytes(), stage / "artifacts",
                                objects=bundle.objects)
                self._freeze_pdf(stage / "artifacts", stage, state)
            state.validation, _ = _evaluate(state, bundle.objects)
            capture_original(state, bundle.objects)
            state.project.project_dir = str(root)
            store.create(state, bundle.objects)
            with self._lock:
                existed = root.exists()
                if existed:
                    root.rmdir()  # Only an empty directory can be replaced on Windows.
                try:
                    stage.rename(root)
                except BaseException:
                    if existed:
                        root.mkdir(exist_ok=True)
                    raise
                return self._register(ProjectStore(root), state.project)

    def load_project(self, project_dir: str | Path, *, restore_layout: bool = True) -> Project:
        store = ProjectStore(project_dir)
        state = store.load()
        store.restore_candidate_mirrors()
        if restore_layout and layout_digests(state) and not self._current_artifacts(store, state):
            self._restore_artifacts(store, state)
        return self._register(store, state.project)

    def close_project(self, project_id: str) -> None:
        with self._lock:
            self._stores.pop(project_id)

    def provider_gateway(self, project_id: str, *, budget: Budget | None = None) -> ProviderGateway:
        from .providers import ProviderGateway

        return ProviderGateway(self._store(project_id).project_dir, budget=budget)

    def _with_ledger(self, state: ProjectState) -> ProjectState:
        # Authorizations and usage never roll back with manuscript edits.
        if (Path(state.project.project_dir) / "provider.sqlite3").is_file():
            from .providers import ProviderGateway

            state.consents, state.model_runs = ProviderGateway.read_ledger(state.project.project_dir)
        if not state.analysis_binding:
            state.analysis_binding = bind_state(state)
        return state

    def get_state(self, project_id: str) -> ProjectState:
        return self._with_ledger(self._store(project_id).load())

    def research_analysis(self, project_id: str, *, ledger: dict[str, Any] | None = None) -> dict[str, Any]:
        """One snapshot and one evidence audit for both CLI and HTTP clients."""
        from .research.expression_track import build_research_bundle

        state = self.get_state(project_id)
        if state.project.format == "latex":
            from .ingest._visibility import visible_tex_nodes

            state = state.model_copy(update={"nodes": visible_tex_nodes(state.nodes)})
        bundle = build_research_bundle(state)
        payload = bundle.model_dump(mode="json")
        payload["execution_source"] = "offline_rules_only"
        for track in ("science_track", "expression_track"):
            if isinstance(payload.get(track), dict):
                payload[track]["execution_source"] = payload["execution_source"]
        if ledger is None:
            ledger = payload.get("five_pass_ledger")
        payload["five_pass_audit"] = _research_audit(state, bundle.manuscript_sha256, ledger)
        return payload

    def run_research(self, project_id: str, **kwargs: Any) -> dict[str, Any]:
        from .research.live_engine import ResearchRequest, ResearchService

        return ResearchService(self).run(ResearchRequest(project_id=project_id, **kwargs))

    def get_research(self, project_id: str, run_id: str | None = None) -> dict[str, Any]:
        from .research.live_engine import ResearchService

        return ResearchService(self).get(project_id, run_id)

    def get_candidate_tree(self, project_id: str) -> dict[str, Any]:
        from .editorial.candidate_tree import current_tree

        return current_tree(self._store(project_id))

    def revive_candidate(self, project_id: str, candidate_id: str, *,
                         expected_version: int | None = None) -> dict[str, Any]:
        from .editorial.candidate_tree import revive_as_pending_child

        with self._lock, self._store(project_id).atomic():
            return revive_as_pending_child(self._current(project_id, expected_version), candidate_id)

    def get_trace(self, project_id: str, run_id: str | None = None) -> dict[str, Any]:
        from .trace import read_trace

        trace = read_trace(self._store(project_id).project_dir, run_id)
        if trace["project_id"] != project_id:
            raise ValueError("Trace belongs to another project")
        return trace

    def bind_analysis_result(self, project_id: str, binding: dict[str, str], outcome) -> dict[str, Any]:
        """Bind a terminal analysis, refusing a concurrent source or result change."""
        from .trace import record_trace

        store = self._store(project_id)
        path = store.project_dir / "artifacts" / "analysis" / "latest.json"
        _check_artifact_path(path)
        with store.atomic() as state:
            if bind_state(state) != binding:
                raise ValueError("Analysis inputs changed. Re-run against the current manuscript.")
            payload = outcome.model_dump(mode="json")
            if payload.get("project_id") != project_id:
                raise ValueError("Analysis belongs to a different project")
            if path.is_file() and json.loads(path.read_bytes()) != payload:
                raise ValueError("Another analysis replaced this result")
            payload.update(analysis_binding=binding, project_revision_id=state.project_revision_id,
                           execution_status=analysis_execution_status(outcome))
            run_ids = set(payload.get("model_run_ids", []))
            runs = [r for r in self._with_ledger(state).model_runs if r.id in run_ids]
            if payload["execution_status"] == "incomplete_truncated" or any(
                is_truncated(r.finish_reason, r.error) for r in runs
            ):
                payload.update(execution_status="incomplete_truncated", execution_source="partial_incomplete",
                               truncation_occurred=True, finish_reason="length")
            if payload.get("pipeline_trace") is not None:
                payload["pipeline_trace"]["execution_status"] = payload["execution_status"]
                if payload.get("truncation_occurred"):
                    payload["pipeline_trace"].update(truncation_occurred=True, finish_reason="length",
                                                     execution_source=payload["execution_source"])
            path.parent.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=path.parent) as tmp:
                staged = Path(tmp) / "analysis.json"
                _write(staged, json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2).encode())
                staged.replace(path)
            if payload.get("run_id"):
                record_trace(store.project_dir, state, run_id=payload["run_id"], kind="analysis", model_runs=runs,
                             status=payload["execution_status"], execution_source=payload.get("execution_source"),
                             request={"provider": payload.get("provider"), "model": payload.get("model")},
                             response=payload.get("pipeline_trace"), selection=payload.get("narrative"), storage=payload)
        return payload

    def history(self, project_id: str) -> list[DecisionEvent]:
        return self._store(project_id).history()


    def _current(self, project_id: str, expected_version: int | None) -> ProjectState:
        state = self._store(project_id).load()
        if state.project.id != project_id:
            raise ValueError("Project directory has been replaced")
        if expected_version is not None and state.project.version != expected_version:
            raise VersionConflict(expected_version, state.project.version)
        if not state.analysis_binding:
            state.analysis_binding = bind_state(state)
        return state

    def _originals(self, state: ProjectState) -> dict[str, bytes]:
        store = self._store(state.project.id)
        return {file.id: store.read_object(file.sha256) for file in state.files}

    def sync_external_source(
        self, project_id: str, files: dict[str, bytes], *, expected_version: int | None = None,
    ) -> ProjectState:
        """Reparse external files relative to the project, preserving undo history.

        Keep only reviews with an unambiguous span and unchanged evidence.
        """
        previous = self._current(project_id, expected_version)
        if previous.project.format not in {"latex", "markdown"}:
            raise ValueError("External sync requires a LaTeX or Markdown source project")
        if not files or not all(isinstance(k, str) and isinstance(v, bytes) for k, v in files.items()):
            raise ValueError("Provide relative source paths and file bytes")
        store = self._store(project_id)
        old = self._originals(previous)
        sources = by_path(previous, old)
        entry = previous.project.entrypoint
        if entry not in sources:
            raise ValueError("Missing project entrypoint")
        paths = validated_source_paths((name, name) for name in sources.keys() | files.keys())
        if all(sources.get(k) == v for k, v in files.items()):
            return self._with_ledger(previous)
        with TemporaryDirectory(dir=store.project_dir) as tmp:
            root = Path(tmp)
            for folder in previous.source_directories:
                relative = validated_source_paths([(folder, folder)])[folder]
                (root / relative).mkdir(parents=True, exist_ok=True)
            for name, data in (sources | files).items():
                target = root / paths[name]
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            bundle = ingest(root / paths[entry])
            present = {f.path for f in bundle.files}
            unknown = files.keys() - sources.keys() - present
            if previous.project.format == "latex":
                unknown = {k for k in unknown if Path(k).suffix.casefold() in {".tex", ".ltx"}}
            if unknown:
                raise ValueError(f"Unreferenced new source paths: {sorted(unknown)}")
            directories = complete_bundle(bundle, root, store.project_dir)
            # Retire a no-longer-referenced bibliography from the active tree.
            # Its original bytes remain available for rollback.
            active_bibs = {f.path for f in previous.files if f.path.lower().endswith(".bib") and f.encoding}
            for item in list(bundle.files):
                if item.path in active_bibs - present and item.path not in files:
                    bundle.files.remove(item)
                    bundle.objects.pop(item.id)
        state = ProjectState(project=previous.project, files=bundle.files, nodes=bundle.nodes,
                             ingest_metadata=bundle.metadata, source_directories=directories,
                             warnings=bundle.warnings, bib_keys=bundle.bib_keys)
        state.analysis_binding = bind_state(state)
        if "tex_metrics" in state.ingest_metadata:
            state.ingest_metadata["tex_metrics"]["analysis_binding"] = state.analysis_binding
        reconcile_sources(previous, state, old, bundle.objects)
        _check_links(state)
        state.validation, _ = _evaluate(state, bundle.objects)
        return self._replace_snapshot(previous, state, bundle.objects, "sync_external_source")

    def _replace_snapshot(self, previous, state, objects, action):
        from .storage.sidecars import sidecar_transition

        store = self._store(previous.project.id)
        prewarm_layout(store, state)
        with (self._lock, layout_transition(store, previous, state) as protect_layout,
              sidecar_transition(store, previous, action=action) as sidecars):
            def publish(saved):
                sidecars(saved)
                protect_layout()
                self._restore_artifacts(store, saved, previous)
                _publish_evidence(store, saved, previous)

            saved = store.sync_sources(state, objects, action=action, before_commit=publish,
                                       expected_version=previous.project.version)
        return self._with_ledger(saved)

    def rollback_project(self, project_id: str, *, expected_version: int | None = None) -> ProjectState:
        """Restore the verified import as one undoable revision, leaving external files alone."""
        previous = self._current(project_id, expected_version)
        store = self._store(project_id)
        if (store.project_dir / "snapshots" / "original").exists():
            state, objects = read_original_bundle(store.project_dir)
        else:
            state = store.original_state()
            if state.analysis_binding:
                raise ValueError("Missing original snapshot")
            objects = self._originals(state)
            state.warnings.append("Legacy project: only files retained at import could be recovered.")
        state.project.version = previous.project.version
        state.analysis_binding = bind_state(state)
        before = {f.path: f.sha256 for f in previous.files}
        after = {f.path: f.sha256 for f in state.files}
        state.invalidation = {
            "reason": "rollback_project",
            "changed_files": sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k)),
            "affected_proposal_ids": [p.id for p in previous.proposals],
            "removed_proposal_ids": [p.id for p in previous.proposals],
            "invalidated_signoff_ids": [p.id for p in previous.proposals if p.author_signoff],
        }
        return self._replace_snapshot(previous, state, objects, "rollback_project")

    @staticmethod
    def _stage_pdf(store: ProjectStore, state: ProjectState, data: bytes, artifacts: Path, *,
                   compiled_from_source: bool = False, objects: dict[str, bytes] | None = None) -> None:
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
        prior = state.companion_assessment.get("warning")
        if prior and prior in state.warnings:
            state.warnings.remove(prior)
        if objects is None and not compiled_from_source:
            objects = {f.id: store.read_object(f.sha256) for f in state.files}
        state.companion_assessment = assess_companion(
            state, data, compiled_from_source=compiled_from_source, objects=objects,
        )
        if warning := state.companion_assessment["warning"]:
            state.warnings.append(warning)
        state.companion_pdf_sha256 = digest
        state.pdf_pages = pages + [p for p in state.pdf_pages if p.side == "after"]
        (artifacts / "pdf").mkdir(parents=True, exist_ok=True)
        (artifacts / "pdf" / "original.pdf").write_bytes(data)

    @staticmethod
    def _current_artifacts(store: ProjectStore, state: ProjectState, *, before_only: bool = False) -> bool:
        from .storage.snapshot import layout_page_valid

        root = store.project_dir / "artifacts"
        for name, digest in (("original", state.companion_pdf_sha256), ("revised", state.revised_pdf_sha256)):
            if before_only and name == "revised":
                break
            if not digest:
                continue
            path = root / "pdf" / f"{name}.pdf"
            _check_artifact_path(path)
            if not path.is_file() or sha256(path.read_bytes()).hexdigest() != digest:
                return False
        return all(layout_page_valid(store, state, root / "render" / f"{p.side}_p{p.page:03d}.png", p.side)
                   for p in state.pdf_pages if p.side == "before" or not before_only)

    @staticmethod
    def _freeze_pdf(staged: Path, root: Path, state: ProjectState) -> None:
        """The revision's two digests identify durable files even if flat aliases are lost."""
        for side, name, digest in (("before", "original", state.companion_pdf_sha256),
                                   ("after", "revised", state.revised_pdf_sha256)):
            pdf = staged / "pdf" / f"{name}.pdf"
            if not digest or not pdf.is_file():
                continue
            if sha256(pdf.read_bytes()).hexdigest() != digest:
                raise ValueError("Staged PDF digest mismatch")
            images = {}
            for page in state.pdf_pages:
                if page.side != side:
                    continue
                image = staged / "render" / f"{side}_p{page.page:03d}.png"
                _check_artifact_path(image)
                if not image.is_file() or not image.stat().st_size:
                    raise ValueError("Missing staged PDF page")
                actual = sha256(image.read_bytes()).hexdigest()
                if page.render_sha256 and page.render_sha256 != actual:
                    raise ValueError("Staged PDF page digest mismatch")
                images[image.name] = page.render_sha256 = actual
            state.ingest_metadata.setdefault("import_layout", {})[side] = {
                "pdf_sha256": digest, "images": images,
            }
            parent = root / "artifacts" / "by-sha256" / digest
            _check_artifact_path(parent)
            parent.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=parent) as tmp:
                for source in (pdf, *(staged / "render" / name for name in images)):
                    dest = parent / source.name
                    _check_artifact_path(dest)
                    temp = Path(tmp) / source.name
                    shutil.copyfile(source, temp)
                    temp.replace(dest)

    @staticmethod
    def _publish_pdf(staged: Path, root: Path) -> None:
        # Compatibility names consumed by the CLI and server. The writer lock
        # and version check precede this short sequence of same-volume renames.
        moves = []
        try:
            for source in [*staged.glob("pdf/*.pdf"), *staged.glob("render/*.png")]:
                target = root / "artifacts" / source.relative_to(staged)
                _check_artifact_path(target)
                target.parent.mkdir(parents=True, exist_ok=True)
                backup = staged / (source.name + ".old") if target.is_file() else None
                if backup:
                    target.replace(backup)
                moves.append((target, backup))
                source.replace(target)
        except BaseException:
            for target, backup in reversed(moves):
                if backup:
                    backup.replace(target)
                else:
                    target.unlink(missing_ok=True)
            raise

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
        if state.companion_pdf_sha256 and state.project.format in {"latex", "markdown"}:
            if not state.companion_assessment:
                state.companion_assessment = assess_companion(
                    state, store.read_object(state.companion_pdf_sha256), objects=self._originals(state),
                )
            if not state.companion_assessment["causal_attribution"]:
                clear_companion_locations(proposals)
                return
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

        # Locate revised text on the right-hand PDF when a compiled target PDF or external
        # comparison PDF is attached, while STRICTLY never reporting read-only comparison
        # PDF hits as compiled/rendered target edits!
        has_compiled_revised = bool(state.revised_pdf_sha256)
        right_digest = state.revised_pdf_sha256 or pdfs.get(True)
        if state.project.format == "pdf_compare" and right_digest:
            after_queries: list[tuple[int, Proposal, tuple[str, str]]] = []
            for proposal in proposals:
                proposal.after_pdf_page, proposal.after_pdf_rects = None, []
                proposal.after_pdf_page_rects, proposal.after_pdf_match_confidence = {}, "unmatched"
                order = len(nodes)
                if proposal.source_anchors and proposal.source_anchors[0].node_id in nodes:
                    order = nodes[proposal.source_anchors[0].node_id].order_index
                targets = [op.new_text.strip() for op in effective_ops(proposal) if op.new_text and op.new_text.strip()]
                if not targets:
                    # Keep / praise / diagnostic proposals highlight the preserved passage on the right PDF too.
                    for anc in proposal.source_anchors:
                        src = files.get(anc.source_file_id)
                        if src is not None and src.id in maps:
                            snippet = maps[src.id].text[anc.char_start:anc.char_end].strip()
                            if snippet:
                                targets.append(snippet)
                for text in targets:
                    after_queries.append((order, proposal, (text, text)))
            if after_queries:
                after_queries.sort(key=lambda item: item[0])
                after_matches = locate_many_on_pdf(
                    store.read_object(right_digest),
                    [q for _, _, q in after_queries],
                )
                after_confs: dict[str, list[str]] = defaultdict(list)
                for (_, prop, _), match in zip(after_queries, after_matches, strict=True):
                    after_confs[prop.id].append(match[2])
                    for page, rects in match.page_rects.items():
                        group = prop.after_pdf_page_rects.setdefault(page, [])
                        group.extend(r for r in rects if r not in group)
                for prop in proposals:
                    if prop.after_pdf_page_rects:
                        prop.after_pdf_page = min(prop.after_pdf_page_rects)
                        prop.after_pdf_rects = prop.after_pdf_page_rects[prop.after_pdf_page]
                        vals = set(after_confs[prop.id])
                        prop.after_pdf_match_confidence = vals.pop() if len(vals) == 1 else "approximate"
            if has_compiled_revised:
                state.rendered_proposal_ids = sorted(
                    {p.id for p in state.proposals if p.after_pdf_page and p.kind not in {"keep", "scientific_gap"}}
                )
                state.rendered_compile_mode = "preview"
                state.revised_pdf_stale = False
            else:
                state.rendered_proposal_ids = []
                state.rendered_compile_mode = None
                state.revised_pdf_stale = False

    def attach_pdf(
        self, project_id: str, pdf_path: str | Path, *, expected_version: int | None = None,
    ) -> ProjectState:
        state = self._current(project_id, expected_version)
        store = self._store(project_id)
        with TemporaryDirectory(dir=store.project_dir, ignore_cleanup_errors=True) as tmp:
            staged = Path(tmp)
            self._stage_pdf(store, state, Path(pdf_path).read_bytes(), staged)
            self._locate_proposals(state, state.proposals)
            # A stale writer must not replace the active revision's images.
            return self._commit(state, "attach_pdf", staged=staged)

    @staticmethod
    def _locate_revised(state: ProjectState, originals: dict[str, bytes], patch: PatchResult,
                        pdf: bytes) -> None:
        view = project_merged_view(state, originals, patch, mode=state.preview_mode or "preview")
        blocks = {b.node_id: b for b in view.blocks}
        locations = defaultdict(list)
        for index, block in enumerate(view.blocks):
            for segment in block.segments:
                if segment.text:
                    for pid in segment.proposal_ids:
                        if not locations[pid] or locations[pid][-1][0] != index:
                            locations[pid].append((index, block))
        edits = defaultdict(list)
        for group in patch.edits.values():
            for edit in group:
                edits[edit.proposal_id].append(edit)
        queries = []
        for p in state.proposals:
            p.after_pdf_page, p.after_pdf_rects = None, []
            p.after_pdf_page_rects, p.after_pdf_match_confidence = {}, "unmatched"
            if p.id in edits:
                targets = [(e.anchor, e.text) for e in edits[p.id] if e.text.strip()]
            else:
                targets = [(a, originals[a.source_file_id][a.byte_start:a.byte_end].decode("utf-8"))
                           for a in p.source_anchors if a.source_file_id in originals]
            for anchor, text in targets:
                index, block = next(((i, b) for i, b in locations[p.id]
                                     if b.node_id == anchor.node_id or text and text in b.text),
                                    (len(blocks), blocks.get(anchor.node_id)))
                context = block.text if block else ""
                queries.append((index, p, (text or context, context)))
        queries.sort(key=lambda row: row[0])
        matches = locate_many_on_pdf(pdf, [q for _, _, q in queries])
        confidences = defaultdict(list)
        for (_, p, _), match in zip(queries, matches, strict=True):
            confidences[p.id].append(match[2])
            for page, rects in match.page_rects.items():
                group = p.after_pdf_page_rects.setdefault(page, [])
                group.extend(r for r in rects if r not in group)
        for p in state.proposals:
            if p.after_pdf_page_rects:
                p.after_pdf_page = min(p.after_pdf_page_rects)
                p.after_pdf_rects = p.after_pdf_page_rects[p.after_pdf_page]
                values = set(confidences[p.id])
                p.after_pdf_match_confidence = values.pop() if len(values) == 1 else "approximate"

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
            patch = apply_patches(_patch_state(state, mode), originals, mode=mode, shared_policy=shared_policy, compute_reverse=False)
        except PatchError as exc:
            return state, "failed", f"{exc.code}: {exc}"
        store = self._store(project_id)
        digest = _render_digest(patch)
        cached = state.revised_pdf_sha256 if digest == state.rendered_input_sha256 else None
        ids = _rendered_ids(patch)
        if (cached and state.rendered_compile_mode == mode and not state.revised_pdf_stale
                and state.rendered_proposal_ids == ids and self._current_artifacts(store, state)):
            _record_preview(state, patch)
            return self._with_ledger(state), "compiled", "Reused the current PDF."
        paths = {f.id: Path(f.path) for f in state.files}
        entrypoint = Path(state.project.entrypoint)
        logs = []
        with TemporaryDirectory(dir=store.project_dir, ignore_cleanup_errors=True) as tmp:
            staged = Path(tmp)
            original = staged / "pdf/original.pdf"
            initial_companion = state.companion_pdf_sha256
            revised = staged / "pdf/revised.pdf"
            if (not state.companion_pdf_sha256 or not any(p.side == "before" for p in state.pdf_pages)
                    or not self._current_artifacts(store, state, before_only=True)):
                if state.companion_pdf_sha256:
                    data = store.read_object(state.companion_pdf_sha256)
                else:
                    status, log = compile_latex_to_pdf(originals, paths, entrypoint, original,
                                                       allow_network_bundle=allow_network_bundle)
                    logs.append(log)
                    if status != "compiled":
                        return state, status, log
                    data = original.read_bytes()
                self._stage_pdf(store, state, data, staged, compiled_from_source=(
                    not state.companion_pdf_sha256 or state.companion_assessment.get("compiled_from_source", False)
                ))
            self._locate_proposals(state, state.proposals)
            reuse = (state.companion_pdf_sha256 if patch.merged == originals
                     and state.companion_assessment.get("compiled_from_source") else cached)
            if reuse:
                data = store.read_object(reuse)
                revised.parent.mkdir(parents=True, exist_ok=True)
                revised.write_bytes(data)
                logs.append("Reused PDF for identical input bytes.")
            else:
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
            state.rendered_proposal_ids = ids
            state.rendered_input_sha256 = digest
            state.revised_pdf_stale = False
            self._locate_revised(state, originals, patch, data)
            # Preserve choices made during compilation when the actual inputs
            # have not changed. Never rebase a PDF onto another source tree.
            for attempt in range(3):
                current = self._current(project_id, None)
                if current.project.version != state.project.version:
                    if current.files != state.files or current.companion_pdf_sha256 != initial_companion:
                        raise VersionConflict(state.project.version, current.project.version)
                    projected = apply_patches(_patch_state(current, mode), originals, mode=mode,
                                              shared_policy=shared_policy, compute_reverse=False)
                    if _render_digest(projected) != digest:
                        raise VersionConflict(state.project.version, current.project.version)
                    for name in ("pdf_pages", "companion_pdf_sha256", "companion_assessment",
                                 "revised_pdf_sha256", "preview_mode", "rendered_compile_mode",
                                 "rendered_input_sha256", "revised_pdf_stale"):
                        setattr(current, name, getattr(state, name))
                    current.rendered_proposal_ids = _rendered_ids(projected)
                    self._locate_proposals(current, current.proposals)
                    self._locate_revised(current, originals, projected, data)
                    state = current
                try:
                    saved = self._commit(state, "compile_preview_pdf", staged=staged)
                    break
                except VersionConflict:
                    if attempt == 2:
                        raise
            _record_preview(saved, patch)
            return saved, "compiled", "\n".join(logs)

    def make_anchor(self, project_id: str, node_id: str, start: int, end: int) -> Anchor:
        return self.make_anchors_batch(project_id, [(node_id, start, end)])[0]

    def make_anchors_batch(
        self, project_id: str, specs: Iterable[tuple[str, int, int] | dict[str, Any]],
    ) -> list[Anchor]:
        state = self._current(project_id, None)
        nodes = {node.id: node for node in state.nodes}
        maps = {}
        result = []
        for spec in specs:
            if isinstance(spec, dict):
                node_id, start, end = spec["node_id"], spec["start"], spec["end"]
            else:
                node_id, start, end = spec
            node = nodes.get(node_id)
            if node is None:
                raise KeyError(f"Unknown node: {node_id}")
            if not 0 <= start <= end <= len(node.text):
                raise ValueError("Range must be inside the selected node")
            a = node.anchor
            if a.source_sha256 not in maps:
                maps[a.source_sha256] = SourceMap(self._store(project_id).read_object(a.source_sha256))
            span = maps[a.source_sha256].anchor(
                a.source_file_id, a.char_start + start, a.char_start + end,
                occurrence_id=a.occurrence_id, node_id=node.id,
            )
            span.pdf_page, span.pdf_rects = a.pdf_page, a.pdf_rects
            result.append(span)
        return result

    @staticmethod
    def _refresh_staleness(state: ProjectState, action: str, originals: dict[str, bytes],
                           accepted: PatchResult | None) -> None:
        if not state.revised_pdf_sha256 or action in {"compile_preview_pdf", "attach_pdf"}:
            return
        mode = state.rendered_compile_mode or state.preview_mode or "accepted"
        if mode == "preview" or accepted is None:
            try:
                accepted = apply_patches(_patch_state(state, mode), originals, mode=mode, shared_policy="all_occurrences",
                                         compute_reverse=False)
            except PatchError:
                accepted = None
        state.revised_pdf_stale = accepted is None or _render_digest(accepted) != state.rendered_input_sha256

    def _commit(self, state: ProjectState, action: str, proposal_id: str | None = None,
                *, staged: Path | None = None, rationale: str = "", actor: str = "author",
                candidate_hash: str = "", proposal_ids: list[str] | None = None,
                automatic_ids: Iterable[str] = ()) -> ProjectState:
        automatic_ids = set(automatic_ids)
        explicit_batch = action == "batch_decide_proposals" and actor == "batch"
        _check_auto_accept(state, automatic_ids, explicit_batch=explicit_batch)
        if action not in {"set_reading_status", "attach_pdf", "compile_preview_pdf"}:
            originals = self._originals(state)
            ground_proposals(state, originals)
            _check_links(state)
            refresh = {proposal_id} if proposal_id and action in {
                "accept", "reset", "reject", "deferred", "custom", "acknowledge",
            } else None
            state.validation, accepted = _evaluate(state, originals, review_ids=refresh)
            if action == "accept_group" and state.validation.status == "BLOCK":
                raise PatchError("blocked_group", "The selected group failed merged validation")
            if accepted is None:
                refusal = state.validation.checks[0]
                if refusal.code in {"explanation_as_text", "editorial_instruction",
                                    "blocked_severity"}:
                    raise PatchError(refusal.code, refusal.message)
            self._refresh_staleness(state, action, originals, accepted)
        store = self._store(state.project.id)
        if staged is not None:
            previous = self._current(state.project.id, state.project.version)
            self._freeze_pdf(staged, store.project_dir, state)

        def publish(saved):
            _check_auto_accept(saved, automatic_ids, explicit_batch=explicit_batch)
            if staged:
                from .storage.snapshot import layout_page_valid

                for image in (staged / "render").glob("*.png"):
                    if not layout_page_valid(store, saved, image, image.name.partition("_")[0]):
                        raise ValueError("Unexpected or changed rendered page")
                protect_layout()
                self._publish_pdf(staged, store.project_dir)
                self._discard_obsolete_pages(store.project_dir, previous.pdf_pages, saved)
            if state.evidence_pointers:
                _publish_evidence(store, saved, state)

        transition = layout_transition(store, previous, state) if staged is not None else nullcontext()
        with self._lock, transition as protect_layout:
            saved = store.save(
                state, action=action, proposal_id=proposal_id, expected_version=state.project.version,
                before_commit=publish, actor=actor, rationale=rationale, candidate_hash=candidate_hash,
                proposal_ids=proposal_ids,
            )
        if action in {"accept", "reject", "reset", "deferred", "custom", "accept_group", "rollback_group",
                      "batch_decide_proposals", "restore", "acknowledge"}:
            from .trace import record_activity

            record_activity(store.project_dir, saved, station="selection", payload={
                "action": action, "proposal_ids": proposal_ids or ([proposal_id] if proposal_id else []),
            })
        return self._with_ledger(saved)

    def add_proposals(
        self, project_id: str, proposals: Iterable[Proposal], dependencies: Iterable[Dependency] | None = None,
        *, replace: bool = False, expected_version: int | None = None,
    ) -> ProjectState:
        state = self._current(project_id, expected_version)
        ranking = (proposals.ranking(state) if isinstance(proposals, _candidate_trees.RankedProposals)
                   and not replace and not state.proposals else None)
        if replace:
            state.proposals.clear()
            state.dependencies.clear()
        first_new = len(state.proposals)
        for value in proposals:
            p = Proposal.model_validate(value).model_copy(deep=True)
            if p.guard_status == "BLOCK" and p.status in ("accept", "custom"):
                raise PatchError("blocked_guard", p.id)
            p.author_signoff = None  # Only an explicit author decision may grant a waiver.
            p.author_decision = "pending"
            p.verification_status = "MISSING"
            p.approval_status = "proposed"
            if not p.is_blocking:
                try:
                    validate_payload(p, effective_ops(p))
                except PatchError as exc:
                    if exc.code != "empty_replacement":
                        raise
            p.after_pdf_page = p.after_pdf_match_confidence = None
            p.after_pdf_rects = []
            p.after_pdf_page_rects = {}
            if not p.source_anchors:
                p.source_anchors = [op.anchor for op in p.suggested_ops]
            state.proposals.append(p)
        self._locate_proposals(state, state.proposals[first_new:])
        state.dependencies.extend(Dependency.model_validate(d) for d in dependencies or ())
        if ranking is not None:
            with self._lock, self._store(project_id)._transaction(write=True) as db:
                saved = self._commit(state, "add_proposals")
                _candidate_trees.bind(db, saved, ranking)
                return saved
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
            claim = Claim.model_validate(value).model_copy(update={"scope": "assertion"})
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
        if any(d.target_proposal_id == proposal_id and d.kind != "claim_evidence" for d in state.dependencies):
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
        revert_to_suggested: bool = False, rationale: str = "", actor: str = "author", candidate_hash: str = "",
    ) -> ProjectState:
        state = self._current(project_id, expected_version)
        p = _proposal(state, proposal_id)
        # Resolve the entire decision against one revision. A missing ID or
        # concurrent edit cannot leave half of a dependency group accepted.
        by_id = {item.id: item for item in state.proposals}
        allowed = _closure(_requirements(state), proposal_id)
        accept_dependencies = list(accept_dependencies)
        if (decision == p.status == "accept" and not accept_dependencies and not revert_to_suggested
                and not rationale and not candidate_hash
                and (actor != "author" or p.approval_status == "author_approved")):
            return self._with_ledger(state)
        for dep_id in accept_dependencies:
            if decision != "accept" or dep_id == proposal_id:
                raise ValueError("Dependencies can be accepted only with their consumer")
            dependency = by_id[dep_id]
            if dep_id not in allowed:
                raise ValueError(f"Unrelated dependency: {dep_id}")
            if dependency.status != "custom":
                self._set_decision(dependency, "accept", actor=actor)
        self._set_decision(p, decision, revert_to_suggested=revert_to_suggested, actor=actor)
        automatic = list(accept_dependencies) if actor != "author" else []
        if decision == "accept" and actor != "author":
            automatic.append(proposal_id)
        return self._commit(state, "reset" if decision == "pending" else decision, proposal_id,
                            proposal_ids=[proposal_id, *accept_dependencies], rationale=rationale,
                            actor=actor, candidate_hash=candidate_hash, automatic_ids=automatic)

    @staticmethod
    def _set_decision(proposal: Proposal, decision: str, *, revert_to_suggested: bool = False,
                      actor: str = "author") -> None:
        if decision not in get_args(DecisionInput):
            raise ValueError("Use edit_proposal for a custom decision")
        if decision == "accept" and proposal.custom_ops and not revert_to_suggested:
            raise ValueError("Use revert_to_suggested=True to replace a custom edit")
        if decision == "accept" and proposal.is_blocking:
            raise PatchError("blocked_severity", proposal.id)
        proposal.status = decision
        proposal.author_decision = (
            {"accept": "accepted", "reject": "rejected"}.get(decision, "pending")
            if actor == "author" else "pending"
        )
        proposal.approval_status = "proposed"
        if decision == "reject":
            proposal.author_signoff = None
        if decision == "accept" and actor == "author":
            proposal.approval_status = "author_approved"
        if decision == "pending" or (decision == "accept" and revert_to_suggested):
            proposal.custom_ops.clear()
            proposal.author_signoff = None

    def valid_gate3_candidate_hashes(
        self, project_id: str, *, mode: Literal["preview", "accepted"] = "preview",
    ) -> set[str]:
        """Independently compute valid candidate hashes for the current project state and mode."""
        state = self.get_state(project_id)
        files = sorted((f.path, f.sha256) for f in state.files)
        manuscript = sha256(json.dumps(files, ensure_ascii=False).encode()).hexdigest()
        from .editorial.pipeline import _edit_pairs, _proposal_pair_hash

        pair_hashes = {
            item["proposal_id"]: _proposal_pair_hash(item["original"], item["revised"])
            for item in _edit_pairs(state, state.proposals)
        }
        proposal_set_hash = sha256(
            json.dumps({"manuscript_sha256": manuscript, "proposal_hashes": pair_hashes}, sort_keys=True).encode("utf-8")
        ).hexdigest()
        valid = {proposal_set_hash}
        try:
            mat = self.materialize_and_reingest(project_id, mode=mode, compile_pdf=False)
            if mat.fingerprint.candidate_hash:
                valid.add(mat.fingerprint.candidate_hash)
        except Exception:
            pass
        return valid

    def batch_decide_proposals(
        self, project_id: str, decisions: dict[str, str], *, expected_version: int | None = None,
        rationale: str = "", actor: str = "batch", candidate_hash: str = "",
    ) -> ProjectState:
        """Apply one undoable revision. Only explicit actor='author' grants approvals."""
        state = self._current(project_id, expected_version)
        if not decisions:
            return self._with_ledger(state)
        by_id = {p.id: p for p in state.proposals}
        for pid, decision in decisions.items():
            if pid not in by_id:
                raise KeyError(f"Unknown proposal: {pid}")
            self._set_decision(by_id[pid], decision, actor=actor)
        return self._commit(state, "batch_decide_proposals", proposal_ids=list(decisions),
                            rationale=rationale, actor=actor, candidate_hash=candidate_hash,
                            automatic_ids=[pid for pid, decision in decisions.items()
                                           if decision == "accept" and actor != "author"])

    def accept_group(
        self, project_id: str, proposal_ids: Iterable[str], *, expected_version: int | None = None,
    ) -> ProjectState:
        """Apply the entire route and its required dependencies or none of it."""
        state = self._current(project_id, expected_version)
        if isinstance(proposal_ids, str) or not (roots := set(proposal_ids)):
            raise ValueError("Select at least one proposal")
        required = _requirements(state)
        group = set().union(*(_closure(required, pid) for pid in roots))
        for pid in sorted(group):
            p = _proposal(state, pid)
            if p.guard_status == "BLOCK" or p.is_blocking:
                raise PatchError("blocked_group", pid)
            if p.status == "custom":
                p.author_decision = "accepted"
                p.approval_status = "author_approved"
            else:
                self._set_decision(p, "accept")
        return self._commit(state, "accept_group", proposal_ids=sorted(group), automatic_ids=group - roots)

    def rollback_group(
        self, project_id: str, proposal_ids: Iterable[str], *, expected_version: int | None = None,
    ) -> ProjectState:
        """Reset a selection and withdraw dependent approvals as one undoable change."""
        state = self._current(project_id, expected_version)
        if isinstance(proposal_ids, str) or not (roots := set(proposal_ids)):
            raise ValueError("Select at least one proposal")
        selected = [_proposal(state, pid) for pid in sorted(roots)]
        invalidate_downstream(state, roots)
        state.invalidation["reason"] = "rollback_group"
        for p in selected:
            self._set_decision(p, "pending")
        return self._commit(state, "rollback_group", proposal_ids=state.invalidation["affected_proposal_ids"])

    def project_metrics(self, project_id: str, *, mode: Mode = "preview") -> dict[str, Any]:
        from .ingest.tex_pages import bind_pages

        if mode not in {"preview", "accepted"}:
            raise ValueError("Expected preview or accepted")
        state = self._current(project_id, None)
        originals = self._originals(state)
        patch = apply_patches(_patch_state(state, mode), originals, mode=mode, compute_reverse=False)
        store = self._store(project_id)
        before, after = by_path(state, originals), by_path(state, patch.merged)
        original, revised = measure_tree(state, before), measure_tree(state, after)
        prior = state.companion_assessment
        if (state.project.format == "latex" and state.companion_pdf_sha256
                and prior.get("causal_attribution") and prior.get("pdf_sha256") == state.companion_pdf_sha256
                and prior.get("source_sha256") == original["analysis_binding"]["manuscript_sha256"]):
            original = bind_pages(original, before, store.read_object(state.companion_pdf_sha256))
        if (state.project.format == "latex" and state.revised_pdf_sha256 and not state.revised_pdf_stale
                and state.rendered_compile_mode == mode and state.rendered_input_sha256 == _render_digest(patch)):
            revised = bind_pages(revised, after, store.read_object(state.revised_pdf_sha256))
        return {"mode": mode, "original": original, "revised": revised}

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

    def _assess_snapshot(
        self, project_id: str, *, mode: Mode = "accepted", compile_pdf: bool = False,
        expected_plan: ExpositionPlan | CompiledPlanResult | None = None,
        shared_policy: SharedPolicy = "reject", expected_version: int | None = None,
        gate3_report: dict[str, Any] | None = None, release_certificate: ReleaseCertificate | None = None,
        check_certificate: bool = False, reviewed_hash: str | None = None,
        read_only: bool = False,
    ) -> _CandidateReview:
        from .v8.fingerprint import verify_attestation
        from .v8.materialize import _materialize_snapshot, _reviewed_pdf

        state = self._current(project_id, expected_version)
        originals = self._originals(state)
        validation, patch = _evaluate(state, originals, mode=mode, shared_policy=shared_policy, compute_reverse=True)
        a = CandidateAssessment(project_revision_id=state.project_revision_id, mode=mode,
                                analysis_binding=bind_tree(by_path(state, patch.merged)) if patch else bind_state(state),
                                compilation_requested=compile_pdf, validation=validation)
        review = _CandidateReview(state, originals, patch, a, certificate=release_certificate)
        if check_certificate and review.certificate is None:
            try:
                raw = _read_artifact(state, _CERTIFICATE)
                review.observed[_CERTIFICATE] = raw
                if raw is not None:
                    review.certificate = ReleaseCertificate.model_validate_json(raw)
            except (OSError, ValueError):
                review.release_failure = "invalid_release_certificate"
        cert = review.certificate
        pdf = None
        if compile_pdf and mode == "accepted" and (cert or reviewed_hash):
            try:
                pdf = _reviewed_pdf(self, state, shared_policy, cert.candidate_hash if cert else reviewed_hash)
            except (OSError, ValueError):
                pass
        if patch is not None:
            try:
                def materialize(rendered):
                    return _materialize_snapshot(
                        state, originals, patch, validation, mode=mode, shared_policy=shared_policy,
                        compile_pdf=compile_pdf and (not read_only or rendered is not None),
                        reviewed_pdf=rendered, expected_plan=expected_plan,
                    )

                revision = materialize(pdf)
                if pdf is not None and revision.fingerprint.candidate_hash != (
                    cert.candidate_hash if cert else reviewed_hash
                ):
                    # Never pair a draft of a new subset with a stale reviewed rendering.
                    pdf = None
                    revision = materialize(None)
                review.revision = revision
                a.validation = revision.validation
            except (OSError, ValueError) as exc:
                error = exc if isinstance(exc, PatchError) else PatchError("materialization_failed", str(exc))
                a.validation = _combine([validation, _blocked(error)])
        a.guard_status = a.validation.status
        for check in a.validation.checks:
            if check.status == "BLOCK":
                a.blocking_reasons.append(BlockingReason(
                    code=check.code, message=check.message, details=check.details,
                    proposal_ids=[check.proposal_id] if check.proposal_id else check.details.get("proposal_ids", []),
                ))
        if review.revision is None:
            a.materialization_status = "FAILED"
            if any(c.code == "splice_hygiene" for c in a.validation.checks):
                a.coherence_verdict = "BLOCK"
            return review
        a.materialization_status = "COMPLETE"
        a.candidate_hash = revision.fingerprint.candidate_hash
        a.draft_eligible = mode == "accepted" and a.guard_status != "BLOCK"
        if any(f.path.split("/")[0].casefold() in {"release_manifest.json", "unverified_draft_warning.txt"}
               for f in state.files):
            a.draft_eligible = False
            a.blocking_reasons.append(BlockingReason(code="reserved_release_path"))
        _assess_manuscript(review)
        _assess_gate3(review, gate3_report)
        a.verified_eligible = a.draft_eligible and not a.blocking_reasons and not a.missing_evidence
        if cert:
            ok, reason = verify_attestation(
                cert, revision.fingerprint, project_revision_id=a.project_revision_id,
                evidence_digests=a.evidence_digests,
            )
            if compile_pdf and pdf is None:
                review.release_failure = "missing_or_stale_reviewed_pdf"
            elif not ok:
                review.release_failure = reason
            elif not a.verified_eligible:
                failures = a.blocking_reasons or a.missing_evidence
                review.release_failure = failures[0].code if failures else "candidate_not_eligible"
            else:
                review.release_failure = ""
        return review

    def assess_candidate(
        self, project_id: str, mode: Mode = "accepted", compile_pdf: bool = False,
        expected_plan: ExpositionPlan | CompiledPlanResult | None = None, *,
        shared_policy: SharedPolicy = "reject", gate3_report: dict[str, Any] | None = None,
        reviewed_hash: str | None = None, read_only: bool = False,
    ) -> CandidateAssessment:
        """Assess eligibility for issuance independently of any previous certificate."""
        review = self._assess_snapshot(
            project_id, mode=mode, compile_pdf=compile_pdf, expected_plan=expected_plan,
            shared_policy=shared_policy, gate3_report=gate3_report, reviewed_hash=reviewed_hash, read_only=read_only,
        )
        if compile_pdf and not read_only and review.revision is not None and review.state.project.format == "latex":
            from .v8.materialize import _record_render

            _record_render(self, review.state, mode, shared_policy, review.revision)
        return review.assessment

    def certify_release(
        self, project_id: str, expected_hash: str | None = None, *, compile_pdf: bool = False,
        expected_plan: ExpositionPlan | CompiledPlanResult | None = None,
        shared_policy: SharedPolicy = "reject", gate3_report: dict[str, Any] | None = None,
    ) -> ReleaseCertificate:
        """Publish an evidence manifest for one accepted revision without advancing the timeline."""
        from .v8.fingerprint import issue_release_certificate

        review = self._assess_snapshot(
            project_id, compile_pdf=compile_pdf, expected_plan=expected_plan, shared_policy=shared_policy,
            gate3_report=gate3_report, reviewed_hash=expected_hash,
        )
        a, state, revision = review.assessment, review.state, review.revision
        if expected_hash is not None and a.candidate_hash != expected_hash:
            raise ValueError("candidate_hash_mismatch")
        if not a.verified_eligible or revision is None:
            codes = [r.code for r in [*a.blocking_reasons, *a.missing_evidence]]
            raise ValueError("release_refused: " + ", ".join(codes))
        cert = issue_release_certificate(a, revision)
        store = self._store(project_id)
        if revision.compiled_pdf is not None:
            store._put_object(revision.compiled_pdf_sha256, revision.compiled_pdf)
            review.artifacts[f"v8/accepted-{shared_policy}.json"] = revision.fingerprint.model_dump_json().encode()
        review.artifacts[_CERTIFICATE] = cert.model_dump_json(indent=2).encode()
        pointers = {}
        for key, data in review.artifacts.items():
            pointers[key] = sha256(data).hexdigest()
            store._put_object(pointers[key], data)

        def publish(saved):
            if not _evidence_current(review):
                raise ValueError("gate3_evidence_changed")
            _publish_evidence(store, saved, state)

        with self._lock:
            store.bind_evidence(
                project_revision_id=a.project_revision_id, expected_version=state.project.version, pointers=pointers,
                before_commit=publish,
            )
        return cert

    def get_export_preflight(
        self, project_id: str, *, gate3_report: dict[str, Any] | None = None,
        compile_tex: bool = False, shared_policy: SharedPolicy = "reject",
        export_kind: Literal["auto", "verified", "draft"] = "auto",
        release_certificate: ReleaseCertificate | None = None,
        expected_plan: ExpositionPlan | CompiledPlanResult | None = None,
        expected_version: int | None = None,
    ) -> dict[str, Any]:
        if export_kind not in {"auto", "verified", "draft"}:
            raise ValueError("Expected auto, verified or draft")
        review = self._assess_snapshot(
            project_id, expected_version=expected_version, compile_pdf=compile_tex, shared_policy=shared_policy,
            expected_plan=expected_plan, gate3_report=gate3_report, check_certificate=export_kind != "draft",
            release_certificate=release_certificate if export_kind != "draft" else None,
        )
        a, state, scores = review.assessment, review.state, review.scores
        files, edits = review.patch.change_counts(review.originals) if review.patch else (0, 0)
        accepted = [p for p in state.proposals if p.status in {"accept", "custom"}]
        verified = a.verified_eligible and not review.release_failure
        return {
            **a.model_dump(mode="json"),
            "project_version": state.project.version, "accepted_count": len(accepted),
            "author_signoffs": state.author_signoffs,
            "signoffs_top": state.signoffs_top,
            "changed_file_count": files, "effective_edit_count": edits, "has_changes": files > 0,
            "accepted_warn_count": sum(p.guard_status == "WARN" for p in accepted),
            "blocked_accepted_count": sum(p.guard_status == "BLOCK" for p in accepted),
            "gate3_fail_count": sum(scores.get(p.id) == "fail" for p in accepted),
            "gate3_stale_count": sum(scores.get(p.id) == "stale" for p in accepted),
            "gate3_unscored_count": sum(p.id not in scores for p in accepted),
            "can_export": verified if export_kind == "verified" else a.draft_eligible,
            "can_export_verified": verified, "release_failure": review.release_failure,
        }

    export_preflight = get_export_preflight

    def _signoff_trial(self, state: ProjectState, pid: str) -> tuple[dict[str, Any], str | None]:
        by_id = {p.id: p for p in state.proposals}
        group = _closure(_requirements(state), pid)
        if pid not in by_id:
            raise KeyError(f"Unknown proposal: {pid}")
        missing = sorted(k for k in group - {pid} if by_id[k].status not in {"accept", "custom"})
        originals = self._originals(state)
        # Simulate the complete dependency group without mutating the stored selection.
        proposals = [p.model_copy(update={"status": "accept"})
                     if p.id in group and p.status != "custom" else p for p in state.proposals]
        trial = state.model_copy(update={"proposals": proposals})
        digests = {}
        merged, _ = _evaluate(trial, originals, review_ids=group, digests=digests)

        # Compare global diagnostics against the same selection without this group.
        def key(check):
            return check.code, check.message, check.details.get("count")

        baseline = set()
        if any(c.status == "BLOCK" and not c.proposal_id for c in merged.checks):
            outside = state.model_copy(update={"proposals": [p for p in state.proposals if p.id not in group]})
            try:
                patch = apply_patches(_patch_state(outside, "accepted"), originals, compute_reverse=False)
            except PatchError:
                trial.proposals = [p for p in proposals if p.id in group]
                merged, _ = _evaluate(trial, originals, review_ids=group, digests=digests)
            else:
                previous = validate_merged(outside, originals, patch.merged, selected_ids=patch.selected_ids)
                baseline = {key(c) for c in previous.checks if c.status == "BLOCK"}

        candidate = _proposal(trial, pid)
        signable = {c.code for c in candidate.guard_checks if c.status == "BLOCK" and c.code in _SIGNABLE}
        hard = set()
        for check in merged.checks:
            if check.status != "BLOCK":
                continue
            owners = set(check.details.get("proposal_ids", ()))
            if check.proposal_id:
                owners.add(check.proposal_id)
            if check.details.get("kind") in {"conflicts_with", "ordering"}:
                owners.add(check.details.get("target_proposal_id"))
            if owners and owners.isdisjoint(group):
                continue
            if not owners and key(check) in baseline:
                continue
            if check.code not in _SIGNABLE or not check.proposal_id:
                hard.add(check.code)
        return {
            "proposal_id": pid, "project_version": state.project.version,
            "dependency_ids": sorted(group - {pid}), "missing_dependencies": missing,
            "signable_codes": sorted(signable), "hard_blockers": sorted(hard),
            "can_sign": bool(signable) and not hard and not missing,
            "can_sign_with_dependencies": bool(signable) and not hard,
        }, digests.get(pid)

    def get_signoff_preflight(self, project_id: str, proposal_id: str) -> dict[str, Any]:
        return self._signoff_trial(self._current(project_id, None), proposal_id)[0]

    def acknowledge_proposal(
        self, project_id: str, proposal_id: str, reason: str, *,
        codes: Iterable[str] | None = None, expected_version: int | None = None,
        accept_dependencies: list[str] | None = None,
    ) -> ProjectState:
        """Record a review, optionally accepting its dependency group in one revision."""
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("Author review requires a reason")
        state = self._current(project_id, expected_version)
        p = _proposal(state, proposal_id)
        preflight, digest = self._signoff_trial(state, proposal_id)
        requested_deps = set(accept_dependencies or ())
        if requested_deps.difference(preflight["dependency_ids"]):
            raise ValueError("Unrelated dependency requested")
        if missing := set(preflight["missing_dependencies"]) - requested_deps:
            raise ValueError(f"Missing dependency: {sorted(missing)}")
        if hard := preflight["hard_blockers"]:
            raise ValueError(f"Cannot acknowledge hard checks: {hard}")
        if requested_deps:
            for item in state.proposals:
                if (item.id == proposal_id or item.id in requested_deps) and item.status != "custom":
                    self._set_decision(item, "accept")
        risks = set(preflight["signable_codes"])
        requested = risks if codes is None else {codes} if isinstance(codes, str) else set(codes)
        if not digest or not requested or not requested <= (risks & _SIGNABLE):
            raise ValueError("Only active scientific BLOCK codes can be acknowledged")
        if p.author_signoff and p.author_signoff.pair_sha256 == digest:
            requested = requested | set(p.author_signoff.codes)
        p.author_signoff = AuthorSignOff(pair_sha256=digest, codes=sorted(requested), reason=reason.strip())
        return self._commit(state, "acknowledge", proposal_id, rationale=reason.strip(),
                            proposal_ids=[proposal_id, *sorted(requested_deps)])

    def edit_proposal(
        self, project_id: str, proposal_id: str, new_text: str | None = None, *,
        custom_ops: Iterable[PatchOp] | None = None, expected_version: int | None = None,
        rationale: str = "", edit_instruction: str = "",
    ) -> ProjectState:
        if (new_text is None) == (custom_ops is None):
            raise ValueError("Provide either new_text or custom_ops")
        state = self._current(project_id, expected_version)
        p = _proposal(state, proposal_id)
        if p.is_blocking:
            raise PatchError("blocked_severity", p.id)
        prior = p.custom_ops if p.status == "custom" else p.suggested_ops
        if custom_ops is not None:
            ops = [PatchOp.model_validate(op) for op in custom_ops]
            if not ops:
                raise ValueError("A custom edit requires an operation")
            # Anchor identity survives a UI round trip without trusting a
            # client to identify which prior operation owns the provenance.
            for i, op in enumerate(ops):
                matches = [base for base in prior if base.op == op.op and base.anchor == op.anchor]
                if len(matches) == 1:
                    base = matches[0]
                    ops[i] = op.model_copy(update={
                        key: getattr(base, key) for key in ("op_id", "rationale_id", "claim_ids", "role")
                        if getattr(base, key)
                    })
        else:
            if (p.kind == "merge" and sum(op.op == "replace" for op in prior) == 1
                    and all(op.op in {"replace", "delete"} for op in prior)):
                ops = [op.model_copy(update={"new_text": new_text}) if op.op == "replace" else op
                       for op in prior]
            elif len(prior) == 1 and prior[0].op == "insert":
                ops = [prior[0].model_copy(update={"new_text": new_text})]
            elif len(prior) == 1 and prior[0].op == "delete" and prior[0].target_anchor:
                parent = prior[0]
                ops = [parent.model_copy(update={"target_anchor": None}),
                       parent.model_copy(update={"op": "insert", "anchor": parent.target_anchor,
                                                 "target_anchor": None, "new_text": new_text,
                                                 "op_id": f"{parent.op_id}:insert" if parent.op_id else ""})]
            elif len(prior) == 2 and {op.op for op in prior} == {"insert", "delete"}:
                ops = [op if op.op == "delete" else op.model_copy(update={"new_text": new_text})
                       for op in prior]
            elif len(prior) == 1:
                ops = [prior[0].model_copy(update={"op": "replace", "new_text": new_text})]
            elif not prior and len(p.source_anchors) == 1:
                ops = [PatchOp(op="replace", anchor=p.source_anchors[0], new_text=new_text)]
            else:
                raise ValueError("Ambiguous edit: supply explicit custom_ops for this proposal")
        if rationale or edit_instruction:
            ops = [op.model_copy(update={"rationale": rationale or op.rationale,
                                         "edit_instruction": edit_instruction or op.edit_instruction})
                   if op.op != "delete" else op for op in ops]
        # Check the prior custom operation's metadata before replacing its payload.
        try:
            validate_payload(p, ops)
        except PatchError as exc:
            # The diagnostic pass reports polarity changes for a legacy empty
            # replacement. The merge still refuses to produce executable bytes.
            if exc.code != "empty_replacement":
                raise
        invalidate_downstream(state, {proposal_id})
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
            p.author_decision = "pending"
            p.approval_status = "proposed"
            p.custom_ops.clear()
            p.author_signoff = None
        return self._commit(state, "restore")

    def _restore_artifacts(self, store: ProjectStore, state: ProjectState,
                           previous: ProjectState | None = None) -> None:
        """Rebuild compatibility files from the digests named by this revision."""
        from .storage.snapshot import layout_page_valid

        if previous is None:
            prewarm_layout(store, state)
            with self._lock, layout_transition(store, state, state) as protect_layout, store.atomic() as head:
                if head.project.version != state.project.version:
                    raise VersionConflict(state.project.version, head.project.version)
                if head.project.id != state.project.id or head.project_revision_id != state.project_revision_id:
                    raise ValueError("Layout belongs to a different project revision")
                protect_layout()
                self._restore_artifacts(store, state, state)
            return
        digests = layout_digests(state)
        with TemporaryDirectory(dir=store.project_dir) as tmp:
            staged = Path(tmp)
            for side, digest in digests.items():
                if digest in (state.companion_pdf_sha256, state.revised_pdf_sha256):
                    name = "original" if side == "before" else "revised"
                    (staged / "pdf").mkdir(exist_ok=True)
                    (staged / "pdf" / f"{name}.pdf").write_bytes(store.read_object(digest))
                folder = store.project_dir / "artifacts" / "by-sha256" / digest
                images = [folder / f"{side}_p{p.page:03d}.png" for p in state.pdf_pages if p.side == side]
                for image in images:
                    _check_artifact_path(image)
                if images and all(img.is_file() for img in images):
                    (staged / "render").mkdir(exist_ok=True)
                    for image in images:
                        dest = staged / "render" / image.name
                        shutil.copyfile(image, dest)
                        if not layout_page_valid(store, state, dest, side):
                            raise ValueError("Page cache changed during layout publication")
                elif images:
                    raise ValueError("Page cache changed during layout publication")
            self._publish_pdf(staged, store.project_dir)
        if previous:
            if previous.companion_pdf_sha256 and not state.companion_pdf_sha256:
                target = store.project_dir / "artifacts/pdf/original.pdf"
                _check_artifact_path(target)
                target.unlink(missing_ok=True)
            self._discard_obsolete_pages(store.project_dir, previous.pdf_pages, state)

    def _navigate(self, project_id: str, expected_version: int | None, *, redo: bool) -> ProjectState:
        from .storage.sidecars import sidecar_transition

        with self._lock:
            previous = self._current(project_id, expected_version)
            store = self._store(project_id)
            target = store.peek(redo=redo)
            if target is None:
                return self._with_ledger(previous)
            if target.project.version != previous.project.version:
                raise VersionConflict(previous.project.version, target.project.version)
            if (previous.companion_pdf_sha256 != target.companion_pdf_sha256
                    or previous.revised_pdf_sha256 != target.revised_pdf_sha256):
                prewarm_layout(store, target)

            def publish(saved):
                sidecars(saved)
                if (previous.companion_pdf_sha256 != saved.companion_pdf_sha256
                        or previous.revised_pdf_sha256 != saved.revised_pdf_sha256):
                    protect_layout()
                    self._restore_artifacts(store, saved, previous)
                _publish_evidence(store, saved, previous)

            with (layout_transition(store, previous, target) as protect_layout,
                  sidecar_transition(store, previous, action="redo" if redo else "undo") as sidecars):
                state = (store.redo if redo else store.undo)(
                    expected_version=previous.project.version, before_commit=publish,
                )
            return self._with_ledger(state)

    def undo(self, project_id: str, *, expected_version: int | None = None) -> ProjectState:
        return self._navigate(project_id, expected_version, redo=False)

    def redo(self, project_id: str, *, expected_version: int | None = None) -> ProjectState:
        return self._navigate(project_id, expected_version, redo=True)

    def get_merged_view(
        self, project_id: str, mode: Mode = "accepted", *, shared_policy: SharedPolicy = "reject",
    ) -> MergedView:
        from .trace import record_activity

        state = self._current(project_id, None)
        projection, originals = _patch_state(state, mode), self._originals(state)
        patch = _merge_for_review(projection, originals, mode=mode, shared_policy=shared_policy, compute_reverse=False)
        view = project_merged_view(projection, originals, patch, mode=mode)
        record_activity(state.project.project_dir, state, station="preview", payload=view, compile_tree=patch.merged)
        return view

    render_merged_preview = get_merged_view

    def review_snapshot(self, project_id: str, mode: Mode) -> tuple[ProjectState, MergedView, MaterializedRevision]:
        """Project and reparse the same immutable merge for the review ZIP."""
        from .v8.materialize import _materialize_snapshot

        state = self.get_state(project_id)
        originals = self._originals(state)
        report, patch = _evaluate(state, originals, mode=mode, compute_reverse=True)
        if patch is None:
            check = report.checks[0]
            raise PatchError(check.code, check.message)
        for proposal in state.proposals:
            if proposal.id in patch.selected_ids and proposal.guard_status == "BLOCK":
                raise PatchError("blocked_guard", proposal.id)
        revision = _materialize_snapshot(state, originals, patch, report, mode=mode,
                                         shared_policy="reject", compile_pdf=False)
        state.validation = revision.validation
        if state.revised_pdf_sha256 and state.rendered_input_sha256 != _render_digest(patch):
            state.revised_pdf_stale = True
        return state, project_merged_view(state, originals, patch, mode=mode), revision

    def validate_project(
        self, project_id: str, *, mode: Mode = "accepted", shared_policy: SharedPolicy = "reject",
        expected_plan: ExpositionPlan | CompiledPlanResult | None = None, compile_pdf: bool = False,
    ) -> ValidationReport:
        return self.assess_candidate(project_id, mode=mode, shared_policy=shared_policy,
                                     expected_plan=expected_plan, compile_pdf=compile_pdf).validation

    def materialize_and_reingest(
        self, project_id: str, *, mode: Mode = "accepted", compile_pdf: bool = False,
        expected_plan: ExpositionPlan | CompiledPlanResult | None = None, shared_policy: SharedPolicy = "reject",
    ) -> MaterializedRevision:
        from .v8.materialize import materialize_and_reingest

        return materialize_and_reingest(self, project_id, mode=mode, compile_pdf=compile_pdf,
                                       expected_plan=expected_plan, shared_policy=shared_policy)

    def export_project(
        self, project_id: str, output_dir: str | Path, *, compile_tex: bool = False,
        shared_policy: SharedPolicy = "reject", expected_version: int | None = None,
        export_kind: Literal["auto", "verified", "draft"] = "auto",
        export_mode: Literal["anonymous", "private_audit"] = "anonymous", include_report: bool = False,
        release_certificate: ReleaseCertificate | None = None,
        gate3_report: dict[str, Any] | None = None,
        expected_plan: ExpositionPlan | CompiledPlanResult | None = None,
    ) -> ExportResult:
        """Publish only the exact revision validated here, never a pending preview."""
        from .citation import tree_citation_audit
        from .patch.export import _verify_anonymous_members
        from .release.anonymity import validate_export_mode
        from .release.package import EXPORT_MANIFEST, finalize_export_tree
        from .trace import record_activity
        from .v8.materialize import _reviewed_pdf

        validate_export_mode(export_mode)
        if export_kind not in {"auto", "verified", "draft"}:
            raise ValueError("Expected auto, verified or draft")
        review = self._assess_snapshot(
            project_id, expected_version=expected_version, compile_pdf=compile_tex, shared_policy=shared_policy,
            expected_plan=expected_plan, gate3_report=gate3_report, check_certificate=export_kind != "draft",
            release_certificate=release_certificate if export_kind != "draft" else None,
        )
        state, originals, result = review.state, review.originals, review.patch
        revision, release_certificate = review.revision, review.certificate
        a, reason = review.assessment, review.release_failure
        validation, digest = a.validation, a.candidate_hash
        if not a.draft_eligible or (export_kind == "verified" and reason):
            if validation.status != "BLOCK":
                why = a.blocking_reasons[0].code if not a.draft_eligible else reason
                validation = _combine([validation, _blocked(PatchError("release_refused", why))])
            return ExportResult(
                success=False, output_dir=str(output_dir), validation=validation, candidate_hash=digest,
                export_mode=export_mode, analysis_binding=a.analysis_binding,
                compiler_status=revision.compiler_status if revision else "not_requested",
                compiler_log=revision.compiler_log if revision and export_mode == "private_audit" else "",
            )
        draft = export_kind == "draft" or bool(reason)
        kind = "draft" if draft else "verified"
        manifest = {
            "export_kind": kind, "candidate_hash": digest, "unverified_draft": draft,
            "export_mode": export_mode, "analysis_binding": a.analysis_binding,
            "original_binding": bind_state(state), "signoffs_top": state.signoffs_top,
            "companion_assessment": state.companion_assessment,
            "fingerprint": revision.fingerprint.model_dump(), "guard_status": validation.status,
            "claim_audit_certified": revision.claim_audit.certified,
            "certificate": None if draft else release_certificate.model_dump(mode="json"),
        }
        # Never compile a second PDF after checking the attestation. Even build
        # timestamps can change its hash. Publish the warning and source together.
        target = _destination(output_dir)
        with TemporaryDirectory(dir=target.parent) as temp:
            tree = Path(temp) / "release"
            output = export_files(state, originals, result, tree, validation=validation,
                                  export_mode=export_mode, finalize=False)
            output.analysis_binding = a.analysis_binding
            output.output_dir = str(target)
            if not output.success:
                return output
            output.export_kind, output.candidate_hash = kind, digest
            private = export_mode == "private_audit"
            public_members = {Path(path) for path in output.files}
            if private:
                output.diff_path, output.reverse_path = str(target / "changes.diff"), str(target / "reverse.json")
            output.compiler_status = revision.compiler_status
            output.compiler_log = revision.compiler_log if private else ""
            output.warnings.extend(w for w in [*state.warnings, *revision.warnings] if w not in output.warnings)
            if revision.compiled_pdf is not None:
                rel = _pdf_path(Path(state.project.entrypoint), (Path(f.path) for f in state.files))
                _write(tree / rel, revision.compiled_pdf)
                if sha256((tree / rel).read_bytes()).hexdigest() != revision.compiled_pdf_sha256:
                    raise OSError("Staged PDF differs from the evaluated artifact")
                output.compiled_pdf_path = str(target / rel)
                output.compiled_pdf_sha256 = revision.compiled_pdf_sha256
                public_members.add(rel)
            if draft:
                warning = "UNVERIFIED DRAFT. This manuscript has no verified release clearance."
                if reason and private:
                    warning += f" Reason: {reason}"
                _write(tree / "UNVERIFIED_DRAFT_WARNING.txt", (warning + "\n").encode())
                public_members.add(Path("UNVERIFIED_DRAFT_WARNING.txt"))
                output.warnings.append(warning)
            for label, source in (("original", originals), ("revised", result.merged)) if private else ():
                files = by_path(state, source)
                audit = tree_citation_audit(
                    files, state.project.entrypoint, encodings={f.path: f.encoding for f in state.files},
                )
                audit["analysis_binding"] = bind_tree(files)
                manifest.setdefault("citation_audits", {})[label] = audit
            if include_report and private:
                from .server.app import render_standalone_html_report

                st = state.model_dump(mode="json")
                view = project_merged_view(state, originals, result, mode="accepted").model_dump(mode="json")
                html = render_standalone_html_report(st, view, {"analysis_binding": a.analysis_binding})
                _write(tree / "paperstudio_report.html", html.encode("utf-8"))
            if not private:
                manifest = {key: manifest[key] for key in (
                    "export_kind", "candidate_hash", "unverified_draft", "export_mode", "signoffs_top",
                    "guard_status", "claim_audit_certified",
                )}
            _write(tree / "release_manifest.json", json.dumps(manifest, indent=2).encode())
            finalize_export_tree(tree, export_mode=export_mode, project_dir=state.project.project_dir)
            if not private:
                _verify_anonymous_members(tree, public_members | {Path("release_manifest.json"), Path(EXPORT_MANIFEST)})
            with self._lock:
                self._current(project_id, state.project.version)
                if not draft and not _evidence_current(review):
                    failure = _blocked(PatchError("release_refused", "release_evidence_changed"))
                    return ExportResult(success=False, output_dir=str(target), validation=failure)
                if not draft and compile_tex and _reviewed_pdf(self, state, shared_policy, digest) != revision.compiled_pdf:
                    failure = _blocked(PatchError("release_refused", "reviewed_pdf_changed"))
                    return ExportResult(success=False, output_dir=str(target), validation=failure)
                _publish(tree, target)
            record_activity(state.project.project_dir, state, station="export", payload=output,
                            compile_tree=result.merged)
            return output

    restore_export = staticmethod(restore_export)
