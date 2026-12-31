"""Coordinate-anchored, versioned evidence. Page numbers are one-based PDF pages."""

from __future__ import annotations

from collections import Counter
from enum import StrEnum
import re
import unicodedata
from typing import Any, Annotated, Iterable, Self

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, computed_field, model_validator

PIPELINE_VERSION = "docgraph-15.0"
BBox = tuple[FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat]
Fingerprint = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class WorkVersionIdentity(BaseModel):
    model_config = ConfigDict(frozen=True)
    work_id: str = Field(min_length=1)
    version_id: str = Field(min_length=1)
    artifact_sha256: Fingerprint
    source_role: str = Field(min_length=1)
    compilable_status: str = "unknown"
    origin: str | None = None


class Anchor(BaseModel):
    page: int = Field(ge=1)
    bbox: BBox
    object_id: str | None = None
    artifact_sha256: Fingerprint | None = None

    @model_validator(mode="after")
    def ordered_box(self) -> Self:
        left, top, right, bottom = self.bbox
        if left > right or top > bottom:
            raise ValueError("inverted bounding box")
        return self

    @computed_field
    @property
    def href(self) -> str:
        """PDF fragment with the exact rectangle for the viewer."""
        x, y, *_ = self.bbox
        box = ",".join(f"{n:g}" for n in self.bbox)
        return f"#page={self.page}&zoom=150,{x:g},{y:g}&bbox={box}"


class MeasurementStatus(StrEnum):
    MEASURED = "MEASURED"
    VERIFIED_ABSENT = "VERIFIED_ABSENT"
    STRUCTURALLY_NA = "STRUCTURALLY_NA"
    EXTRACTION_FAILED = "EXTRACTION_FAILED"
    EVIDENCE_CONFLICT = "EVIDENCE_CONFLICT"


_AVAILABLE = {MeasurementStatus.MEASURED, MeasurementStatus.VERIFIED_ABSENT}


class FieldMeasurement(BaseModel):
    """One result or an aggregate. The denominator includes conflict and failure."""

    status: MeasurementStatus
    value: Any = None
    total_n: int = Field(default=1, ge=0)
    applicable_n: int | None = Field(default=None, ge=0)
    measurable_n: int | None = Field(default=None, ge=0)
    missing_breakdown: dict[MeasurementStatus, Annotated[int, Field(ge=0)]] = Field(default_factory=dict)
    anchors: list[Anchor] = Field(default_factory=list)
    reason: str | None = None
    evidence: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def reconcile(self) -> Self:
        state = self.status
        if state == MeasurementStatus.VERIFIED_ABSENT:
            if self.value is None:
                self.value = 0
            if self.value != 0:
                raise ValueError("verified absence must be recorded as zero")
        elif state == MeasurementStatus.MEASURED:
            if self.value is None or (self.value == 0 and not isinstance(self.value, bool)):
                raise ValueError("use VERIFIED_ABSENT for zero occurrences or a missing status for unknown")
        elif self.value is not None:
            raise ValueError("unavailable measurements must not carry an observed value")
        if not self.missing_breakdown and state not in _AVAILABLE and self.total_n:
            self.missing_breakdown = {state: self.total_n}
        if _AVAILABLE.intersection(self.missing_breakdown):
            raise ValueError("missing_breakdown contains a measured status")
        applicable = self.total_n - self.missing_breakdown.get(MeasurementStatus.STRUCTURALLY_NA, 0)
        measurable = self.total_n - sum(self.missing_breakdown.values())
        if not 0 <= measurable <= applicable <= self.total_n:
            raise ValueError("invalid missing counts")
        if self.applicable_n not in (None, applicable) or self.measurable_n not in (None, measurable):
            raise ValueError("coverage and missing counts disagree")
        if (state in _AVAILABLE) != bool(measurable):
            raise ValueError("measurement status and measurable count disagree")
        self.applicable_n, self.measurable_n = applicable, measurable
        return self

    @computed_field
    @property
    def coverage(self) -> float | None:
        return (self.measurable_n or 0) / self.applicable_n if self.applicable_n else None

    @classmethod
    def summarize(cls, rows: Iterable[FieldMeasurement]) -> FieldMeasurement:
        rows = list(rows)
        missing = Counter()
        for item in rows:
            missing.update(item.missing_breakdown)
        values = [item.value for item in rows if item.status in _AVAILABLE]
        if values:
            status = MeasurementStatus.MEASURED
        elif missing[MeasurementStatus.EVIDENCE_CONFLICT]:
            status = MeasurementStatus.EVIDENCE_CONFLICT
        elif missing[MeasurementStatus.EXTRACTION_FAILED]:
            status = MeasurementStatus.EXTRACTION_FAILED
        else:
            status = MeasurementStatus.STRUCTURALLY_NA
        return cls(status=status, value=values or None, total_n=sum(r.total_n for r in rows),
                   missing_breakdown=dict(missing), anchors=[a for r in rows for a in r.anchors])


def normalize_with_map(raw: str) -> tuple[str, list[int]]:
    """Map each normalized character to its original codepoint, including ligatures."""
    text, offsets = [], []
    for i, char in enumerate(raw):
        if char in "\u00ad\u200b":
            continue
        if char.isspace():
            if text and text[-1] != " ":
                text.append(" ")
                offsets.append(i)
            continue
        # Global NFKC would silently turn superscripts into ordinary digits.
        expanded = unicodedata.normalize("NFKC", char) if "\ufb00" <= char <= "\ufb06" else char
        text.extend(expanded)
        offsets.extend([i] * len(expanded))
    if text and text[-1] == " ":
        text.pop()
        offsets.pop()
    return "".join(text), offsets


class DocumentObject(BaseModel):
    object_id: str = Field(min_length=1)
    parent_id: str | None = None
    child_ids: list[str] = Field(default_factory=list)
    page: int = Field(ge=1)
    column: int = Field(default=0, ge=0)
    bbox: BBox
    polygon: list[tuple[float, float]] = Field(default_factory=list)
    source_char_span: tuple[int, int] | None = None
    glyph_order: list[int] = Field(default_factory=list)
    raw_text: str
    normalized_text: str = ""
    norm_ops_inverse_map: list[int] = Field(default_factory=list)
    role: str
    reading_order_rank: int = 0
    first_ref_id: str | None = None
    back_ref_ids: list[str] = Field(default_factory=list)
    formula_tree: dict[str, Any] | None = None
    table_topology: dict[str, Any] | None = None
    pipeline_version: str = PIPELINE_VERSION
    conflict_evidence: list[str] = Field(default_factory=list)
    applicable_fields: list[str] = Field(default_factory=list)
    review_reason: str | None = None
    owner: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def coordinates(self) -> Self:
        x0, y0, x1, y1 = self.bbox
        if x0 > x1 or y0 > y1:
            raise ValueError("inverted object bounds")
        if not self.polygon:
            self.polygon = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        if not self.norm_ops_inverse_map:
            normalized, offsets = normalize_with_map(self.raw_text)
            if not self.normalized_text or self.normalized_text == normalized:
                self.normalized_text, self.norm_ops_inverse_map = normalized, offsets
            elif self.normalized_text == self.raw_text:
                self.norm_ops_inverse_map = list(range(len(self.raw_text)))
            else:
                raise ValueError("custom normalization needs an inverse map")
        if len(self.norm_ops_inverse_map) != len(self.normalized_text) or any(
            i < 0 or i >= len(self.raw_text) for i in self.norm_ops_inverse_map
        ):
            raise ValueError("normalization map must point inside raw_text")
        return self

    def anchor(self, artifact_sha256: str | None = None) -> Anchor:
        return Anchor(page=self.page, bbox=self.bbox, object_id=self.object_id,
                      artifact_sha256=artifact_sha256)


_DISCARD_CHECKS = {
    "figure": r"\b(?:fig(?:ure)?|table|alg(?:orithm)?)\.?\s*[A-Za-z]?\d",
    "equation": r"(?:[=∫∑√≤≥≈±^]|\\(?:frac|sqrt|begin\{equation))",
    "quantifier": r"∀|∃|\b(?:all|each|every|any|exists?|at (?:least|most)|exactly|only if)\b",
    "citation": r"\[\d+(?:\s*[-,–]\s*\d+)*\]|\\cite\w*\{|(?:et al\.?[, ]+|\()(?:19|20)\d\d",
    "number": r"\d",
    "possible_continuation": r"\w[-‐]\s*$|^(?-i:[a-z])\w*\s+\w+",
}


class DiscardRegion(DocumentObject):
    reason: str
    quarantine: bool = False
    flags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def detect_risk(self) -> Self:
        flags = [key for key, pattern in _DISCARD_CHECKS.items() if re.search(pattern, self.normalized_text, re.I)]
        if self.metadata.get("cross_page"):
            flags.append("cross_page")
        self.flags = list(dict.fromkeys(self.flags + flags))
        self.quarantine = self.quarantine or bool(self.flags)
        if self.quarantine and not self.review_reason:
            self.review_reason = ", ".join(self.flags) or self.reason
        return self


class DocumentGraph(BaseModel):
    identity: WorkVersionIdentity
    route: str
    pages: list[dict[str, Any]] = Field(default_factory=list)
    objects: list[DocumentObject] = Field(default_factory=list)
    discards: list[DiscardRegion] = Field(default_factory=list)
    bookmarks: list[dict[str, Any]] = Field(default_factory=list)
    links: list[dict[str, Any]] = Field(default_factory=list)
    source_evidence: dict[str, Any] = Field(default_factory=dict)
    measurements: dict[str, FieldMeasurement] = Field(default_factory=dict)
    diagnostics: list[str] = Field(default_factory=list)
    joined_words: list[dict[str, Any]] = Field(default_factory=list)
    pending_review: list[dict[str, Any]] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    def resolve(self, object_id: str) -> Anchor:
        for obj in (*self.objects, *self.discards):
            if obj.object_id == object_id:
                return obj.anchor(self.identity.artifact_sha256)
        raise KeyError(object_id)
