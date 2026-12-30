"""The release authority. Never infer scientific quality from PDF compliance."""

from __future__ import annotations

import re
from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, ValidationError

from paperstudio.venue.page_budget import PageBudgetReport

from .evidence import (
    GATE_IDS,
    DeliveryIdentity,
    EvidenceManifest,
    GateEvidence,
    GateId,
    GateStatus,
    _pdf_module,
    canonical_json,
    sha256_bytes,
)

_SOURCE_GATES: tuple[GateId, ...] = ("G0", "G1", "G2", "G3", "G4", "G11")
_SUBMISSION_GATES = GATE_IDS[:-1]


class ReleaseEvaluation(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    delivery_identity: DeliveryIdentity
    manifest_sha256: str
    final_pdf_sha256: str
    gate_statuses: dict[GateId, GateStatus]
    blocking_gates: tuple[GateId, ...]
    stale_gates: tuple[GateId, ...]
    optimization_verified: bool


def _page_budget_status(item: GateEvidence, manifest: EvidenceManifest) -> GateStatus:
    """Replay hard physical limits from the report, including late floats."""
    if item.provenance != "paperstudio.venue.page_budget.measure_compiled_page_budget":
        return "UNKNOWN"
    measurements = item.model_dump(mode="json")["measurements"]
    payload = measurements.get("page_budget_report")
    if not isinstance(payload, dict) or measurements.get("report_digest") != sha256_bytes(
        canonical_json(payload)
    ):
        return "UNKNOWN"
    try:
        report = PageBudgetReport.model_validate(payload)
    except ValidationError:
        return "UNKNOWN"
    if report.pdf_sha256 != item.artifact_sha256:
        return "STALE"
    policy = manifest.venue_policy
    if policy and (
        report.policy_id != policy.policy_id or report.main_page_limit != policy.main_page_limit
    ):
        return "STALE"
    if (
        report.status != "PASS"
        or report.failure_reasons
        or report.overflow_regions
        or report.overflow_pages
    ):
        return "FAIL"
    counted = sorted({r.page for r in report.regions if r.counted})
    if (
        not report.policy_id
        or not counted
        or counted != report.counted_pages
        or counted[-1] != report.last_counted_physical_page
        or any(r.page < 1 or r.page > report.total_pages for r in report.regions)
    ):
        return "UNKNOWN"
    if policy:
        if any(r.counted != (r.region_kind in policy.counted_regions) for r in report.regions):
            return "FAIL"
        if (
            policy.total_page_hard_limit is not None
            and report.total_pages > policy.total_page_hard_limit
        ):
            return "FAIL"
    if report.main_page_limit is not None:
        return "FAIL" if counted[-1] > report.main_page_limit else "PASS"
    return "PASS" if policy and policy.total_page_hard_limit is not None else "UNKNOWN"


def _visual_status(item: GateEvidence, manifest: EvidenceManifest) -> GateStatus:
    measurements = item.measurements
    count = measurements.get("figure_count", manifest.figure_count)
    if type(count) is not int or count < 0:
        return "UNKNOWN"
    if manifest.figure_count is not None and count != manifest.figure_count:
        return "FAIL"
    # Even a caller-provided zero cannot override figures seen by the PDF inspector.
    budget = manifest.gates.get("G7")
    if count == 0 and budget and budget.artifact_sha256 == item.artifact_sha256:
        payload = budget.measurements.get("page_budget_report")
        regions = payload.get("regions") if isinstance(payload, Mapping) else None
        if isinstance(regions, tuple) and any(
            isinstance(region, Mapping)
            and (
                region.get("region_kind") == "MAIN_FIGURE"
                or region.get("evidence") == "figure_caption"
                or re.match(
                    r"^\s*fig(?:ure)?\.?\s+(?:[A-Z]\.?)?\d+\s*[.:|—–\-]",
                    str(region.get("text_preview", "")),
                    re.I,
                )
            )
            for region in regions
        ):
            return "FAIL"
    reports = measurements.get("visual_reports", ())
    if not isinstance(reports, tuple) or len(reports) < count:
        return "UNKNOWN"
    integrity = manifest.gates.get("G11")
    observed = integrity.measurements.get("observed_sha256") if integrity else None
    for report in reports:
        if not isinstance(report, Mapping) or report.get("status") != "PASS":
            return "FAIL"
        if isinstance(observed, Mapping) and "asset_sha256" in report:
            if report["asset_sha256"] not in observed.values():
                return "STALE"
    return "PASS"


def _checked_status(item: GateEvidence, manifest: EvidenceManifest) -> GateStatus:
    policy = manifest.venue_policy
    if item.status == "NOT_APPLICABLE":
        if policy and item.provenance:
            if item.gate_id == "G9" and not policy.double_blind_required:
                return "NOT_APPLICABLE"
            if item.gate_id == "G8" and not any(s.required for s in policy.required_sections):
                return "NOT_APPLICABLE"
        return "UNKNOWN"
    if item.status != "PASS":
        return item.status
    if item.failure_reasons:
        return "FAIL"
    if (
        not item.measurements
        or not item.provenance
        or (isinstance(item.provenance, str) and not item.provenance.strip())
    ):
        return "UNKNOWN"
    if item.gate_id == "G1":
        fields = (
            "source_coverage",
            "editorial_coverage",
            "scientific_coverage",
            "rendered_coverage",
        )
        if any(key in item.measurements for key in fields):
            for key in fields:
                value = item.measurements.get(key)
                if type(value) not in (float, int) or value != 1:
                    return "FAIL"
    if item.gate_id == "G5":
        return _visual_status(item, manifest)
    if item.gate_id == "G7":
        return _page_budget_status(item, manifest)
    if item.gate_id == "G8" and policy:
        if item.measurements.get("policy_id") != policy.policy_id:
            return "STALE"
        counts = item.measurements.get("section_words")
        for spec in policy.required_sections:
            if spec.required:
                count = counts.get(spec.name) if isinstance(counts, Mapping) else None
                if type(count) is not int or count < max(1, spec.min_words):
                    return "FAIL"
    if item.gate_id == "G11" and "expected_sha256" in item.measurements:
        if item.measurements["expected_sha256"] != item.measurements.get("observed_sha256"):
            return "FAIL"
    return "PASS"


class ReleaseEvaluator:
    """Decide identity using evidence bound to the final PDF or the source snapshot."""

    def evaluate(
        self, manifest: EvidenceManifest, *, final_pdf_bytes: bytes | None = None
    ) -> ReleaseEvaluation:
        if final_pdf_bytes:
            fitz = _pdf_module()
            try:
                with fitz.open(stream=final_pdf_bytes, filetype="pdf") as document:
                    if not document.is_pdf or not document.page_count or document.needs_pass:
                        raise ValueError("Final PDF is empty, invalid or encrypted")
            except (RuntimeError, ValueError, TypeError):
                # An unreadable artifact provides no usable PDF evidence. Keep
                # source-only certification possible, but never bind bad bytes.
                return self.evaluate_digest(manifest, "")
        digest = sha256_bytes(final_pdf_bytes) if final_pdf_bytes else ""
        return self.evaluate_digest(manifest, digest)

    def evaluate_digest(
        self, manifest: EvidenceManifest, final_pdf_sha256: str
    ) -> ReleaseEvaluation:
        """Replay a decision offline. Artifact verification must supply the actual bytes."""
        if final_pdf_sha256 and not re.fullmatch("[0-9a-f]{64}", final_pdf_sha256):
            raise ValueError("Invalid final PDF digest")
        # Revalidate untrusted mutable gate dictionaries and unvalidated model copies.
        manifest = EvidenceManifest.model_validate_json(manifest.model_dump_json(warnings="error"))
        current = final_pdf_sha256 or manifest.source_snapshot_sha256
        statuses: dict[GateId, GateStatus] = {}
        stale: list[GateId] = []
        for key in GATE_IDS:
            item = manifest.gates.get(key)
            status = _checked_status(item, manifest) if item else "UNKNOWN"
            if item and (item.artifact_sha256 != current or status == "STALE"):
                stale.append(key)
                status = "STALE"
            if key == "G6" and (
                not final_pdf_sha256
                or manifest.target_artifact_sha256 != final_pdf_sha256
                or status == "STALE"
                or item is None
                or item.measurements.get("compiler_status") != "compiled"
            ):
                status = "FAIL"
            if (
                key == "G11"
                and item
                and final_pdf_sha256
                and manifest.target_artifact_sha256 != final_pdf_sha256
                and item.artifact_sha256 == manifest.target_artifact_sha256
            ):
                # Replaying a prior manifest against different observed bytes
                # is a concrete integrity failure as well as stale evidence.
                status = "FAIL"
            statuses[key] = status
        blocking = tuple(
            key for key in _SUBMISSION_GATES if statuses[key] not in ("PASS", "NOT_APPLICABLE")
        )
        identity: DeliveryIdentity = "EDITORIAL_DRAFT"
        if not blocking:
            identity = "SUBMISSION_READY"
        elif all(
            (item := manifest.gates.get(key)) is not None
            and item.artifact_sha256 == manifest.source_snapshot_sha256
            and _checked_status(item, manifest) == "PASS"
            for key in _SOURCE_GATES
        ):
            identity = "VERIFIED_SOURCE"
        return ReleaseEvaluation(
            delivery_identity=identity,
            final_pdf_sha256=final_pdf_sha256,
            manifest_sha256=sha256_bytes(canonical_json(manifest.model_dump(mode="json"))),
            gate_statuses=statuses,
            blocking_gates=blocking,
            stale_gates=tuple(stale),
            optimization_verified=statuses["G12"] == "PASS",
        )
