"""Artifact-bound, replayable evidence for the release gates."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from types import MappingProxyType
from typing import Annotated, Any, Literal, Self, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from paperstudio.ingest.optional_pdf import require_pymupdf
from paperstudio.venue.page_budget import PageBudgetReport
from paperstudio.venue.policy import VenuePolicy
from paperstudio.manuscript.inventory import ConservationReport
from paperstudio.manuscript.regions import EdgeKind, ManuscriptGraph

from .anonymity import redact_metadata

GateId = Literal["G0", "G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9", "G10", "G11", "G12"]
GateStatus = Literal["PASS", "FAIL", "UNKNOWN", "NOT_APPLICABLE", "STALE"]
DeliveryIdentity = Literal["EDITORIAL_DRAFT", "VERIFIED_SOURCE", "SUBMISSION_READY"]
GATE_IDS: tuple[GateId, ...] = get_args(GateId)
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def canonical_json(value: Any) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _pdf_module():
    return require_pymupdf()


def _freeze(value: Any) -> Any:
    """Detach nested JSON from callers, including dictionaries inside lists."""
    if isinstance(value, Mapping):
        if any(not isinstance(key, str) for key in value):
            raise ValueError("Evidence requires string keys")
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    raise ValueError("Evidence requires JSON values")


def _plain(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_plain(item) for item in value]
    return value


class GateEvidence(BaseModel):
    """A content digest detects changes. Provenance identifies the producing check."""

    model_config = ConfigDict(frozen=True, extra="forbid", revalidate_instances="always")

    gate_id: GateId
    status: GateStatus
    artifact_sha256: Sha256
    measurements: Mapping[str, Any] = Field(default_factory=dict, validate_default=True)
    provenance: str | Mapping[str, Any] = ""
    failure_reasons: tuple[str, ...] = ()
    verified_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    evidence_digest: str = ""

    @field_validator("measurements", "provenance")
    @classmethod
    def _freeze_fields(cls, value: Any) -> Any:
        return _freeze(value)

    @field_serializer("measurements", "provenance")
    def _serialize_fields(self, value: Any) -> Any:
        return _plain(value)

    @model_validator(mode="after")
    def _bind_digest(self) -> Self:
        payload = self.model_dump(mode="json", exclude={"evidence_digest"})
        expected = sha256_bytes(canonical_json(payload))
        if self.evidence_digest and self.evidence_digest != expected:
            raise ValueError(f"{self.gate_id} evidence digest mismatch")
        object.__setattr__(self, "evidence_digest", expected)
        return self

    def as_stale(self) -> Self:
        if self.status == "STALE":
            return self
        data = self.model_dump(mode="json", exclude={"evidence_digest"})
        return type(self).model_validate({**data, "status": "STALE"})

    def __deepcopy__(self, memo: dict[int, Any] | None = None) -> Self:
        # MappingProxyType itself cannot be deep-copied by Python.
        return type(self).model_validate_json(self.model_dump_json())

    @classmethod
    def from_conservation_report(cls, report: ConservationReport, *, artifact_sha256: str) -> Self:
        """Preserve all four measurements and bind them to the inspected PDF."""
        if not isinstance(report, ConservationReport):
            raise TypeError("G1 requires a ConservationReport")
        status = report.gate_status
        if report.delivery_pdf_sha256 and report.delivery_pdf_sha256 != artifact_sha256:
            status = "STALE"
        return cls(
            gate_id="G1",
            status=status,
            artifact_sha256=report.delivery_pdf_sha256 or artifact_sha256,
            measurements={
                "source_pdf_sha256": report.source_pdf_sha256,
                "source_coverage": report.source_coverage,
                "editorial_coverage": report.editorial_coverage,
                "scientific_coverage": report.scientific_coverage,
                "rendered_coverage": report.rendered_coverage,
            },
            provenance="paperstudio.manuscript.verify_source_to_delivery_conservation",
            failure_reasons=report.issues,
        )

    @classmethod
    def from_page_budget_report(cls, report: PageBudgetReport, *, artifact_sha256: str) -> Self:
        """Bind portable spatial evidence to the PDF before computing either digest."""
        if not isinstance(report, PageBudgetReport):
            raise TypeError("G7 requires a PageBudgetReport")
        # Legacy reports may repeat the filename in diagnostics. Use the same
        # projection for the nested report and the gate's own failure reasons.
        raw = report.model_dump(mode="json", exclude={"pdf_path"})
        # A caller-supplied filename can coincide with a schema key. Project
        # the field values together so redaction cannot remove required keys.
        values = redact_metadata(list(raw.values()), sensitive_terms=(report.pdf_path,))
        payload = dict(zip(raw, values, strict=True))
        status = report.status if report.pdf_sha256 == artifact_sha256 else "STALE"
        # G5 also uses region text to detect undeclared figures. If a preview
        # was withheld, a claimed pass cannot establish full coverage.
        if status == "PASS" and payload.get("regions") != raw["regions"]:
            status = "UNKNOWN"
        return cls(
            gate_id="G7",
            status=status,
            artifact_sha256=report.pdf_sha256 or artifact_sha256,
            measurements={
                "page_budget_report": payload,
                "report_digest": sha256_bytes(canonical_json(payload)),
            },
            provenance="paperstudio.venue.page_budget.measure_compiled_page_budget",
            failure_reasons=tuple(payload["failure_reasons"]),
        )


class EvidenceManifest(BaseModel):
    """A snapshot of the release inputs, with gates keyed by their own identifiers."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    target_artifact_sha256: Sha256
    source_snapshot_sha256: Sha256
    gates: dict[GateId, GateEvidence] = Field(default_factory=dict)
    venue_policy: VenuePolicy | None = None
    figure_count: int | None = Field(default=None, ge=0, strict=True)

    @field_validator("gates")
    @classmethod
    def _check_ids(cls, gates: dict[GateId, GateEvidence]) -> dict[GateId, GateEvidence]:
        if any(key != evidence.gate_id for key, evidence in gates.items()):
            raise ValueError("Gate key does not match its evidence")
        return gates

    def invalidate_stale(self, current_artifact_sha256: str) -> Self:
        self.target_artifact_sha256 = current_artifact_sha256
        self.gates = {
            key: item if item.artifact_sha256 == current_artifact_sha256 else item.as_stale()
            for key, item in self.gates.items()
        }
        return self


def proof_dependency_evidence(
    artifact_sha256: str,
    *,
    source: ManuscriptGraph,
    delivery: ManuscriptGraph,
) -> GateEvidence:
    """Track premise and qualification loss even if both endpoints were deleted."""

    def obligations(graph):
        def identity(key):
            node = graph.nodes[key]
            # Parser-generated IDs can differ between ingestion runs.
            return node.kind, tuple(sorted(node.labels)) or (" ".join(node.text.split()),)

        required = Counter(
            (edge.kind.value, identity(edge.source), identity(edge.target))
            for edge in graph.edges
            if edge.kind
            in {EdgeKind.ASSUMES, EdgeKind.DEPENDS_ON, EdgeKind.PROVES, EdgeKind.QUALIFIES}
        )
        required.update(
            ("premise", identity(key))
            for key, node in graph.nodes.items()
            if node.kind in {"assumption", "limitation", "limitations"}
        )
        return required

    original, current = obligations(source), obligations(delivery)
    missing = original - current
    failures = []
    if missing:
        failures.append(f"Lost {missing.total()} proof dependencies or premises")
    if not delivery.check_proof_dag_acyclic():
        failures.append("Cyclic proof dependencies")
    if delivery.ambiguous_labels or delivery.unresolved_refs:
        failures.append("Ambiguous labels or unresolved references")
    return GateEvidence(
        gate_id="G2",
        status="FAIL" if failures else "PASS",
        artifact_sha256=artifact_sha256,
        provenance="paperstudio.release.proof_dependency_evidence",
        measurements={
            "source_obligations": original.total(),
            "delivery_obligations": current.total(),
            "missing_obligations": missing.total(),
            "missing_digest": sha256_bytes(canonical_json(sorted(missing.elements()))),
        },
        failure_reasons=tuple(failures),
    )


def asset_integrity_evidence(
    artifact_sha256: str,
    *,
    expected_sha256: Mapping[str, str],
    assets: Mapping[str, bytes],
) -> GateEvidence:
    """Compare all assets with the reviewed snapshot, including additions and deletions."""
    observed = {name: sha256_bytes(content) for name, content in assets.items()}
    drift = sorted(
        name
        for name in set(expected_sha256) | set(observed)
        if expected_sha256.get(name) != observed.get(name)
    )
    return GateEvidence(
        gate_id="G11",
        artifact_sha256=artifact_sha256,
        status="FAIL" if drift else "PASS",
        measurements={"expected_sha256": expected_sha256, "observed_sha256": observed},
        provenance="paperstudio.release.asset_integrity_evidence",
        failure_reasons=tuple(f"Asset changed: {name}" for name in drift),
    )


def anonymity_evidence(
    pdf_bytes: bytes, *, supplements: Mapping[str, bytes], author_names: Sequence[str]
) -> GateEvidence:
    """Inspect author names and metadata in the main PDF and every supplied supplement."""
    fitz = _pdf_module()
    names = {" ".join(name.casefold().split()) for name in author_names if name.strip()}
    failures = []
    unreadable = []
    for label, content in [("main PDF", pdf_bytes), *supplements.items()]:
        try:
            with fitz.open(stream=content, filetype="pdf") as document:
                metadata = document.metadata or {}
                author = (metadata.get("author") or "").strip()
                if author and not re.fullmatch(r"anonymous(?: authors?)?", author, re.I):
                    failures.append(f"{label}: /Author metadata")
                texts = [str(value or "") for value in metadata.values()]
                texts.append(document.get_xml_metadata() or "")
                texts.extend(page.get_text() for page in document)
                normalized = " ".join(" ".join(texts).casefold().split())
                if any(
                    re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", normalized)
                    for name in names
                ):
                    failures.append(f"{label}: author name exposed")
        except (RuntimeError, ValueError, TypeError):
            unreadable.append(f"{label}: unreadable PDF")
    return GateEvidence(
        gate_id="G9",
        artifact_sha256=sha256_bytes(pdf_bytes),
        status="FAIL" if failures else "UNKNOWN" if unreadable or not names else "PASS",
        measurements={
            "author_count": len(names),
            "supplements": {name: sha256_bytes(data) for name, data in supplements.items()},
        },
        provenance="paperstudio.release.anonymity_evidence",
        failure_reasons=tuple(failures + unreadable),
    )


_BOUNDARY = re.compile(
    r"(?:\d+\.?\s*)?(References|Bibliography|Conclusions?|Acknowledg(?:e)?ments?|"
    r"Appendix(?:\s+.*)?|Appendices|Supplementary Material|Ethics Statement|"
    r"Impact Statement|AI Disclosure(?:\s+Statement)?|Broader Impact|Limitations|"
    r"Reproducibility Statement)",
    re.I,
)

_UNRESOLVED_PLACEHOLDER_RE = re.compile(
    r"\[\s*(?:AI-DISCLOSURE-PENDING|AUTHOR-[A-Z0-9_-]*REQUIRED|TODO|TBD|PENDING|"
    r"PLACEHOLDER|INSERT\b[^\]]*)\s*\]|\b(?:TO\s+BE\s+FILLED|PENDING\s+AUTHOR)\b",
    re.I,
)
_INTERNAL_TEXT_RE = re.compile(
    r"\b(?:Paper\s+Studio(?:\s+v\d+(?:\.\d+)*)?|benchmark\s+test\s+revision|"
    r"(?:Antigravity\s+(?:and|&)\s+Codex|Codex\s+(?:and|&)\s+Antigravity)"
    r"(?:\s+agents?)?)\b",
    re.I,
)


def _submission_text_issues(lines: Sequence[str]) -> tuple[str, ...]:
    """Scan every section, including optional disclosures and repeated headings."""
    prose = " ".join(line for line in lines if not re.fullmatch(r"\d{3,4}", line))
    text = unicodedata.normalize("NFKC", prose).replace("\u00ad", "")
    # Preserve a marker's hyphen across line wraps, but join soft word breaks
    # in ordinary prose such as "bench-\nmark test revision".
    markers = re.sub(r"\s*[-\u2010\u2011]\s*", "-", text)
    issues = []
    if match := _UNRESOLVED_PLACEHOLDER_RE.search(markers):
        issues.append(f"unresolved placeholder marker ({match[0]})")
    if match := _INTERNAL_TEXT_RE.search(re.sub(r"(?<=\w)[-\u2010]\s+(?=\w)", "", text)):
        issues.append(f"internal benchmark/tooling text ({match[0]})")
    return tuple(issues)


def required_sections_evidence(pdf_bytes: bytes, venue_policy: VenuePolicy) -> GateEvidence:
    """Count only body words up to the next section, excluding headings and references."""
    fitz = _pdf_module()
    with fitz.open(stream=pdf_bytes, filetype="pdf") as document:
        lines = [line.strip() for page in document for line in page.get_text().splitlines()]
    headings = {}
    for index, line in enumerate(lines):
        match = _BOUNDARY.fullmatch(line)
        if match:
            name = match[1].upper()
            headings[index] = {
                "BIBLIOGRAPHY": "REFERENCES",
                "CONCLUSIONS": "CONCLUSION",
            }.get(name, name)
        for spec in venue_policy.required_sections:
            if any(re.fullmatch(pattern, line, re.I) for pattern in spec.section_patterns):
                headings[index] = spec.name.upper()

    scan_issues = _submission_text_issues(lines)
    failures = list(scan_issues)
    if not any(lines):
        failures.append("No extractable submission text")
    counts = {}
    for spec in venue_policy.required_sections:
        if not spec.required:
            continue
        start = next((n for n, name in headings.items() if name == spec.name.upper()), None)
        if start is None:
            failures.append(f"{spec.name}: missing")
            continue
        end = next((n for n in headings if n > start), len(lines))
        body_text = " ".join(lines[start + 1 : end])
        words = re.findall(r"[^\W\d_]+", body_text)
        counts[spec.name] = len(words)
        if len(words) < max(1, spec.min_words):
            failures.append(f"{spec.name}: insufficient body text ({len(words)} words)")
        for n, name in headings.items():
            if (name == spec.must_appear_before and n < start) or (
                name == spec.must_appear_after and n > start
            ):
                failures.append(f"{spec.name}: incorrect position relative to {name}")
    return GateEvidence(
        gate_id="G8",
        artifact_sha256=sha256_bytes(pdf_bytes),
        status="FAIL" if failures else "PASS",
        measurements={
            "policy_id": venue_policy.policy_id,
            "section_words": counts,
            "submission_text_sha256": sha256_bytes(canonical_json(lines)),
            "submission_text_issues": scan_issues,
        },
        provenance="paperstudio.release.required_sections_evidence",
        failure_reasons=tuple(failures),
    )
