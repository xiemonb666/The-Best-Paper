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
    required_sections_evidence,
    sha256_bytes,
)

_SOURCE_GATES: tuple[GateId, ...] = ("G0", "G1", "G2", "G3", "G4", "G11")
_SUBMISSION_GATES = GATE_IDS[:-1]
_REPORT_PRODUCERS = {
    "G1": "paperstudio.manuscript.verify_source_to_delivery_conservation",
    "G2": "paperstudio.release.proof_dependency_evidence",
    "G7": "paperstudio.venue.page_budget.measure_compiled_page_budget",
    "G8": "paperstudio.release.required_sections_evidence",
    "G9": "paperstudio.release.anonymity_evidence",
    "G11": "paperstudio.release.asset_integrity_evidence",
}
_DIGEST = re.compile(r"[0-9a-f]{64}")
_PLACEHOLDER_PRODUCER = re.compile(
    r"\b(?:unknown|none|null|todo|tbd|placeholder|dummy|fake|forged|mock|stub|"
    r"unverified|pending|self|rubber\W*stamp)\b|^(?:n/?a|ok|pass|true|yes|caller|manual)$",
    re.I,
)


class ReleaseEvaluation(BaseModel):
    """Submission identity depends only on G0–G11.

    optimization_verified is a v11 compatibility flag for an independently
    supplied positive delta on a ready artifact. It confers no G12 pass and
    establishes neither human preference nor overall writing quality.
    """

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
    if item.provenance != _REPORT_PRODUCERS["G7"]:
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
    reports = measurements.get("visual_reports")
    if not isinstance(reports, tuple) or len(reports) != count:
        return "UNKNOWN"
    integrity = manifest.gates.get("G11")
    observed = integrity.measurements.get("observed_sha256") if integrity else None
    for report in reports:
        if (
            not isinstance(report, Mapping)
            or report.get("status") != "PASS"
            or report.get("blocking_reasons")
            or report.get("failure_reasons")
        ):
            return "FAIL"
        # Preserve compact external attestations. A native report that explicitly
        # leaves an essential submission check unverified cannot certify the PDF.
        if "axes" in report:
            axes = report["axes"]
            required = ("syntax_verified", "provenance_verified", "scientific_verified",
                        "geometry_verified", "compiled_render_verified")
            if not isinstance(axes, Mapping) or any(axes.get(k) is not True for k in required):
                return "UNKNOWN"
        if "asset_sha256" in report:
            if not _valid_digest(report["asset_sha256"]) or not isinstance(observed, Mapping):
                return "UNKNOWN"
            if report["asset_sha256"] not in observed.values():
                return "STALE"
    return "PASS"


def _producer_name(item: GateEvidence) -> str:
    producer = item.provenance
    if isinstance(producer, Mapping):
        producer = next(
            (producer[k] for k in ("checker", "producer", "tool", "source") if k in producer),
            None,
        )
    if not isinstance(producer, str) or not re.search(r"[^\W\d_]{2}", producer):
        return ""
    producer = producer.strip()
    return "" if _PLACEHOLDER_PRODUCER.search(producer.replace("_", " ")) else producer


def _valid_digest(value: object) -> bool:
    return isinstance(value, str) and _DIGEST.fullmatch(value) is not None


def _digest_map(value: object) -> bool:
    return isinstance(value, Mapping) and all(
        name.strip() and _valid_digest(digest) for name, digest in value.items()
    )


def _external_check_count(item: GateEvidence) -> bool:
    """The legacy attestation format carries a count, not a native audit report."""
    data = item.measurements
    return (
        set(data) == {"checked"}
        and type(data["checked"]) is int
        and data["checked"] > 0
        and _producer_name(item) not in _REPORT_PRODUCERS.values()
    )


def _section_status(item: GateEvidence, manifest: EvidenceManifest) -> GateStatus:
    policy = manifest.venue_policy
    data = item.measurements
    if not policy or item.provenance != _REPORT_PRODUCERS["G8"]:
        return "UNKNOWN"
    if data.get("policy_id") != policy.policy_id:
        return "STALE"
    if data.get("submission_text_issues"):
        return "FAIL"
    counts = data.get("section_words")
    if (
        data.get("submission_text_issues") != ()
        or not _valid_digest(data.get("submission_text_sha256"))
        or not isinstance(counts, Mapping)
        or set(data)
        != {"policy_id", "section_words", "submission_text_sha256", "submission_text_issues"}
    ):
        return "UNKNOWN"
    for spec in policy.required_sections:
        if spec.required:
            count = counts.get(spec.name)
            if type(count) is not int or count < max(1, spec.min_words):
                return "FAIL"
            if item.status == "NOT_APPLICABLE":
                return "UNKNOWN"
    return item.status


def _checked_status(
    item: GateEvidence, manifest: EvidenceManifest, *, source_only: bool = False
) -> GateStatus:
    if item.status not in ("PASS", "NOT_APPLICABLE"):
        return item.status
    if item.failure_reasons:
        return "FAIL"
    data = item.measurements
    if not data or not _producer_name(item):
        return "UNKNOWN"
    if item.gate_id == "G8":
        return _section_status(item, manifest)
    if item.status == "NOT_APPLICABLE":
        policy = manifest.venue_policy
        if (
            item.gate_id == "G9"
            and policy
            and not policy.double_blind_required
            and _external_check_count(item)
        ):
            return "NOT_APPLICABLE"
        return "UNKNOWN"

    # Legacy external audits report the number of successful checks. A bare
    # assertion or a boolean cannot stand in for a count or for a PDF report.
    if item.gate_id in ("G0", "G2", "G3", "G4", "G10") or (
        source_only and item.gate_id in ("G1", "G11")
    ):
        if _external_check_count(item):
            return "PASS"
        if item.gate_id not in ("G1", "G2", "G11"):
            return "UNKNOWN"
    if item.gate_id == "G1":
        fields = (
            "source_coverage",
            "editorial_coverage",
            "scientific_coverage",
            "rendered_coverage",
        )
        for key in fields:
            value = data.get(key)
            if type(value) not in (float, int) or value != 1:
                return "FAIL"
        if (
            item.provenance != _REPORT_PRODUCERS["G1"]
            or not _valid_digest(data.get("source_pdf_sha256"))
        ):
            return "UNKNOWN"
        return "PASS"
    if item.gate_id == "G2":
        if item.provenance != _REPORT_PRODUCERS["G2"]:
            return "UNKNOWN"
        for key in ("source_obligations", "delivery_obligations", "missing_obligations"):
            if type(data.get(key)) is not int or data[key] < 0:
                return "UNKNOWN"
        if (
            data["missing_obligations"]
            or data["delivery_obligations"] < data["source_obligations"]
            or data.get("missing_digest") != sha256_bytes(canonical_json([]))
        ):
            return "FAIL"
        return "PASS"
    if item.gate_id == "G5":
        return _visual_status(item, manifest)
    if item.gate_id == "G6":
        return "PASS" if data.get("compiler_status") == "compiled" else "FAIL"
    if item.gate_id == "G7":
        return _page_budget_status(item, manifest)
    if item.gate_id == "G9":
        count = data.get("author_count")
        if (
            item.provenance != _REPORT_PRODUCERS["G9"]
            or set(data) != {"author_count", "supplements"}
            or type(count) is not int
            or count <= 0
            or not _digest_map(data.get("supplements"))
        ):
            return "UNKNOWN"
        return "PASS"
    if item.gate_id == "G11":
        expected, observed = data.get("expected_sha256"), data.get("observed_sha256")
        if (
            item.provenance != _REPORT_PRODUCERS["G11"]
            or not _digest_map(expected)
            or not _digest_map(observed)
        ):
            return "UNKNOWN"
        return "PASS" if expected == observed else "FAIL"
    # G12 is retained for certificate replay. No scalar or caller-supplied
    # preference can authorize a quality pass.
    return "UNKNOWN"


def _legacy_delta_recorded(manifest: EvidenceManifest, digest: str) -> bool:
    """Read only the exact legacy single-measurement format on the current PDF."""
    item = manifest.gates.get("G12")
    if (
        not item or item.status != "PASS" or item.failure_reasons
        or not digest or item.artifact_sha256 != digest or not _producer_name(item)
        or set(item.measurements) != {"calibrated_improvement"}
    ):
        return False
    delta = item.measurements["calibrated_improvement"]
    return type(delta) in (int, float) and delta > 0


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
        return self._evaluate(manifest, digest, final_pdf_bytes)

    def evaluate_digest(
        self, manifest: EvidenceManifest, final_pdf_sha256: str
    ) -> ReleaseEvaluation:
        """Replay a decision offline. Artifact verification must supply the actual bytes."""
        return self._evaluate(manifest, final_pdf_sha256, None)

    def _evaluate(
        self, manifest: EvidenceManifest, final_pdf_sha256: str, final_pdf_bytes: bytes | None
    ) -> ReleaseEvaluation:
        if final_pdf_sha256 and not _valid_digest(final_pdf_sha256):
            raise ValueError("Invalid final PDF digest")
        # Revalidate untrusted mutable gate dictionaries and unvalidated model copies.
        manifest = EvidenceManifest.model_validate_json(manifest.model_dump_json(warnings="error"))
        current = final_pdf_sha256 or manifest.source_snapshot_sha256
        statuses: dict[GateId, GateStatus] = {}
        stale: list[GateId] = []
        for key in GATE_IDS:
            item = manifest.gates.get(key)
            status = (
                _checked_status(item, manifest, source_only=not final_pdf_sha256)
                if item
                else "UNKNOWN"
            )
            # Recompute G8 even for a claimed waiver. A rehashed manifest can
            # otherwise transplant clean counts onto a PDF containing a leak.
            if (
                key == "G8"
                and final_pdf_bytes
                and manifest.venue_policy
                and item
                and item.artifact_sha256 == current
                and status in ("PASS", "NOT_APPLICABLE")
            ):
                observed = required_sections_evidence(final_pdf_bytes, manifest.venue_policy)
                if observed.status != "PASS" or observed.measurements != item.measurements:
                    status = "FAIL"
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
            and _checked_status(item, manifest, source_only=True) == "PASS"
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
            optimization_verified=not blocking and _legacy_delta_recorded(manifest, final_pdf_sha256),
        )
