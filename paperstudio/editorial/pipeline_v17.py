"""Per-analysis provenance, coverage and validation for the editorial pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from paperstudio.models import Claim, ClaimRelation, StructuralNode
from paperstudio.providers.base import is_truncated


def anchored_claims(items, nodes: dict[str, StructuralNode], *, boundary: str):
    """Partition before building any ledger, including the ledger used in later prompts."""
    accepted = []
    quarantined = []
    for item in items:
        node = nodes.get(item.node_id)
        if node is None or not item.statement.strip():
            quarantined.append({
                **item.model_dump(mode="json"),
                "reason": "unknown_or_unsubmitted_node_id" if node is None else "empty_statement",
            })
            continue
        suffix = f" [{boundary}: {item.must_preserve_boundary}]" if item.must_preserve_boundary else ""
        claim = Claim(
            text=item.statement + suffix,
            relations=[ClaimRelation(**r.model_dump(), evidence_anchor=node.anchor) for r in item.relations],
            anchors=[node.anchor], evidence_source="model", verified=False,
        )
        accepted.append((item, claim))
    return accepted, quarantined


def save_claims(service, state, accepted, *, preserve: bool):
    """A partial extraction may add evidence but cannot retire the previous ledger."""
    # Equal wording can describe distinct metric bindings or evidence spans.
    # Never reuse a verified author's ID for a model interpretation.
    previous = {c.model_dump_json(exclude={"id"}): c for c in state.claims} if preserve else {}
    additions = []
    bound = []
    for item, claim in accepted:
        key = claim.model_dump_json(exclude={"id"})
        if key not in previous:
            additions.append(claim)
            previous[key] = claim
        bound.append((item, previous[key]))
    if additions:
        state = service.add_claims(
            state.project.id, additions, replace=not preserve, expected_version=state.project.version,
        )
    return state, bound


@dataclass
class AnalysisProgress:
    """Track one invocation only. A retry cannot erase an optional-stage failure."""

    eligible: list[str]
    submitted: set[str] = field(default_factory=set)
    evaluated: set[str] = field(default_factory=set)
    failures: list[dict[str, Any]] = field(default_factory=list)
    quarantine: list[dict[str, Any]] = field(default_factory=list)

    def review(self, submitted: Iterable[str], reported: Iterable[str]) -> None:
        sent = set(submitted)
        self.submitted.update(sent)
        self.evaluated.update(sent.intersection(reported))

    def failure(self, task: str, exc: Exception) -> None:
        reason = getattr(exc, "finish_reason", None)
        code = getattr(exc, "code", None) or str(exc)
        truncated = is_truncated(reason, code)
        self.failures.append({
            "stage": task, "status": "incomplete_truncated" if truncated else "partial",
            "finish_reason": "length" if truncated else reason,
        })

    def apply(self, outcome, gateway=None) -> None:
        """Project the same terminal facts onto the API object and persisted trace."""
        runs = list(getattr(gateway, "invocation_runs", ()))
        outcome.model_run_ids = [r.id for r in runs]
        outcome.submitted_units = [n for n in self.eligible if n in self.submitted]
        evaluated = self.evaluated.difference(outcome.coherence_audit.get("uncovered_units") or ())
        outcome.evaluated_units = [n for n in self.eligible if n in evaluated]
        outcome.uncovered_units = [n for n in self.eligible if n not in evaluated]
        outcome.quarantined_claims = self.quarantine
        # A handled provider failure may only be visible in the gateway ledger.
        stages = [f["stage"] for f in self.failures if f["status"] == "incomplete_truncated"]
        stages.extend(r.task for r in runs if is_truncated(r.finish_reason, r.error))
        outcome.truncated_stages = list(dict.fromkeys([*outcome.truncated_stages, *stages]))
        trace = outcome.pipeline_trace
        outcome.truncation_occurred = bool(
            outcome.truncated_stages or outcome.truncation_occurred or trace.get("truncation_occurred")
            or "incomplete_truncated" in (outcome.execution_status, trace.get("execution_status"))
            or is_truncated(outcome.finish_reason) or is_truncated(trace.get("finish_reason"))
        )
        if outcome.truncation_occurred:
            outcome.execution_status = "incomplete_truncated"
            outcome.finish_reason = "length"
        elif outcome.execution_status == "complete" and (outcome.uncovered_units or self.failures or self.quarantine):
            outcome.execution_status = "partial"
        if outcome.uncovered_units:
            outcome.warnings.append(f"Review coverage incomplete: {len(outcome.uncovered_units)} uncovered node(s).")

        statuses = {r.status for r in runs}
        if outcome.execution_status != "complete" and (runs or outcome.provider_tier != "LOCAL_OFFLINE"):
            outcome.execution_source = "partial_incomplete"
        elif "cached" in statuses:
            outcome.execution_source = "mixed_live_and_cache" if "success" in statuses else "cached_response"
        elif "success" in statuses:
            outcome.execution_source = "live_model_call"
        elif outcome.provider_tier != "LOCAL_OFFLINE":
            # A caller-provided gateway may have no event ledger. Do not invent live calls.
            outcome.execution_source = "partial_incomplete"

        trace.update(
            run_id=outcome.run_id, model_run_ids=outcome.model_run_ids,
            execution_status=outcome.execution_status, execution_source=outcome.execution_source,
            submitted_units=outcome.submitted_units, evaluated_units=outcome.evaluated_units,
            uncovered_units=outcome.uncovered_units, quarantined_claims=self.quarantine,
            truncated_stages=outcome.truncated_stages, finish_reason=outcome.finish_reason,
            truncation_occurred=outcome.truncation_occurred, incomplete_stages=self.failures,
        )
        for failure in self.failures:
            trace.setdefault("stages", []).append(dict(failure))
