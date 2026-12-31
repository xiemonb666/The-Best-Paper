"""Versioned v13 knowledge files. Only official rules carry normative authority.

Each file is named <table>.json and contains {"table": ..., "schema_version":
"13.0", "rows": [...]}. An empty table is an explicit observation of no records.
Missing or invalid files raise an error, never an implicit empty data set.
"""

from __future__ import annotations

import json
from importlib.resources import files
from pathlib import Path
from typing import Annotated, Generic, Literal, Self, TypeVar

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, model_validator

from paperstudio.evaluation.channels import ComparisonOutcome

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Count = Annotated[int, Field(ge=0)]
MissingReason = Literal["STRUCTURALLY_NA", "EXTRACTION_FAILED", "EVIDENCE_CONFLICT"]


class _Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, allow_inf_nan=False)


class _Row(_Contract):
    id: Text
    source: Text
    details: dict[str, JsonValue] = Field(default_factory=dict)


class OfficialVenueRule(_Row):
    """The locator identifies the clause in the venue's own policy for this edition."""

    venue: Text
    year: int = Field(ge=1)
    rule: Text
    locator: Text


class DescriptiveStyleStat(_Row):
    """Coverage of numeric observations. An absent event has no numeric offset."""

    metric: Text
    cohort: Text
    unit: Text
    value: int | float | None
    total_n: Count
    applicable_n: Count
    measurable_n: Count
    missing_breakdown: dict[MissingReason, Count]

    @property
    def coverage(self) -> float | None:
        return self.measurable_n / self.applicable_n if self.applicable_n else None

    @property
    def verified_absent_n(self) -> int:
        count = self.details.get("verified_absent_n", 0)
        if type(count) is not int or count < 0:
            raise ValueError("verified_absent_n must be a nonnegative integer")
        return count

    @property
    def resolved_n(self) -> int:
        return self.measurable_n + self.verified_absent_n

    @model_validator(mode="after")
    def _check_coverage(self) -> Self:
        missing = self.missing_breakdown
        if self.total_n != self.applicable_n + missing.get("STRUCTURALLY_NA", 0):
            raise ValueError("total_n must reconcile with applicable_n and STRUCTURALLY_NA")
        unresolved = missing.get("EXTRACTION_FAILED", 0) + missing.get("EVIDENCE_CONFLICT", 0)
        if self.applicable_n != self.resolved_n + unresolved:
            raise ValueError("applicable_n must reconcile with numeric, absent, failed and conflicting observations")
        if self.measurable_n == 0 and self.value is not None:
            raise ValueError("A statistic with no measurable observations must have value=null")
        return self


class MechanismHypothesis(_Row):
    """A falsifiable conjecture anchored to a specific source passage."""

    hypothesis: Text
    locator: Text
    counterexample: Text
    failure_mode: Text
    deletion_test: Text


_NON_HUMAN_MARKERS = (
    "internal_simulation_only",
    "human_unverified",
    "llm_simulation",
    "model_simulation",
    "simulated_reader",
    "synthetic_reader",
)


class ReaderTestedIntervention(_Row):
    """Explicit human evidence only. Simulation and planned tests belong elsewhere."""

    intervention: Text
    reader_group: Text
    readers_n: int = Field(gt=0)
    status: Literal["HUMAN_VERIFIED"]
    outcome: ComparisonOutcome
    evidence: Text

    @model_validator(mode="after")
    def _forbid_simulated_evidence(self) -> Self:
        blob = " ".join(
            [
                self.intervention,
                self.reader_group,
                self.evidence,
                self.source,
                json.dumps(self.details, sort_keys=True),
            ]
        ).casefold()
        for marker in _NON_HUMAN_MARKERS:
            if marker in blob:
                raise ValueError(
                    f"Simulated or unverified marker {marker!r} is forbidden in HUMAN_VERIFIED reader_tested_interventions"
                )
        if self.details.get("is_simulated") is True or self.details.get("human_verified") is False:
            raise ValueError("Simulated or unverified intervention cannot self-declare HUMAN_VERIFIED")
        return self


Row = TypeVar("Row", bound=_Row)


class _Table(_Contract, Generic[Row]):
    schema_version: Literal["13.0"]
    rows: list[Row]

    @model_validator(mode="after")
    def _unique_ids(self) -> Self:
        if len({row.id for row in self.rows}) != len(self.rows):
            raise ValueError("Duplicate row id within knowledge table")
        return self


class OfficialVenueRules(_Table[OfficialVenueRule]):
    table: Literal["official_venue_rules"]
    verified_date_utc: Text | None = None
    policy_separation_note: Text | None = None


class DescriptiveStyleStats(_Table[DescriptiveStyleStat]):
    table: Literal["descriptive_style_stats"]
    generated_utc: Text | None = None
    descriptive_only_guard: Text | None = None


class MechanismHypotheses(_Table[MechanismHypothesis]):
    table: Literal["mechanism_hypotheses"]
    evidence_level: Text | None = None
    promotion_guard: Text | None = None


class ReaderTestedInterventions(_Table[ReaderTestedIntervention]):
    table: Literal["reader_tested_interventions"]
    status: Literal["HUMAN_UNVERIFIED", "HUMAN_VERIFIED"] | None = None
    honesty_policy: Text | None = None

    @model_validator(mode="after")
    def _consistent_status(self) -> Self:
        if self.status is not None and self.status != self.human_status:
            raise ValueError("Human evidence status contradicts the intervention ledger")
        return self

    @property
    def human_status(self) -> str:
        return "HUMAN_VERIFIED" if self.rows else "HUMAN_UNVERIFIED"


class KnowledgeTables(_Contract):
    official_venue_rules: OfficialVenueRules
    descriptive_style_stats: DescriptiveStyleStats
    mechanism_hypotheses: MechanismHypotheses
    reader_tested_interventions: ReaderTestedInterventions


_TABLES = {
    "official_venue_rules": OfficialVenueRules,
    "descriptive_style_stats": DescriptiveStyleStats,
    "mechanism_hypotheses": MechanismHypotheses,
    "reader_tested_interventions": ReaderTestedInterventions,
}


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def load_knowledge_table(name: str, directory: str | Path | None = None) -> _Table:
    """Load one table independently. The requested name fixes both filename and schema."""
    if name not in _TABLES:
        raise ValueError(f"Unknown knowledge table {name!r}")
    root = Path(directory) if directory is not None else files(__package__).joinpath("data")
    path = root.joinpath(f"{name}.json")
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_object)
        return _TABLES[name].model_validate(payload)
    except ValueError as exc:
        raise ValueError(f"Invalid knowledge table {path}: {exc}") from exc


def load_knowledge_tables(directory: str | Path | None = None) -> KnowledgeTables:
    """Load all four files without substituting legacy corpus or simulated observations."""
    return KnowledgeTables.model_validate(
        {name: load_knowledge_table(name, directory) for name in _TABLES}
    )
