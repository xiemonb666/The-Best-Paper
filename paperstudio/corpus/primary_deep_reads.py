"""Paper Studio v15 (§4) — Primary-Source Four-Test Classic Deep Reading Registry.

Strictly separates:
- Collected corpus statistics (`COLLECTED_STATS_ONLY` / `SHA_IDENTITY_ONLY`)
- True primary-source 4-test deep readings (`PRIMARY_PAGE_VERIFIED_4TESTS`) verified on
  rendered `page_image` + `page_text` layers with:
  - Test A: Page-exact forensics (PDF page vs printed page, extraction traps, edition drift)
  - Test B: Reconstructed reader belief update + explicit separation of `explicitly_stated`,
    `derived_by_us`, and `editorial_hypothesis` (including where blind transplanting fails!)
  - Test C: Three robustness perturbations (assumption flip classified as `HOLDS` /
    `REFUTED_BY_COUNTEREXAMPLE` / `PROOF_BREAKS_CONCLUSION_OPEN`; structural binding swap
    cascade; equal-length artifact/metaphor ablation)
  - Test D: Confounder-matched comparison against same-domain ordinary strong controls.
"""

from __future__ import annotations

import json
import re
import unicodedata
from importlib.resources import files
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from pydantic import AfterValidator, Field, StringConstraints, ValidationError, model_validator

from paperstudio.models import Schema

REGISTRY_FILENAME = "primary_deep_reads_v15.json"
EditionKey = tuple[str, int]


def _require_visible_evidence(text: str) -> str:
    # Hangul fillers and the braille blank count as letters or symbols in Unicode.
    blanks = "\u115f\u1160\u3164\uffa0\u2800"
    if not any(unicodedata.category(ch)[0] in "LNPS" and ch not in blanks for ch in text):
        raise ValueError("evidence must contain a visible character")
    return text


EvidenceText = Annotated[
    str, StringConstraints(strict=True, strip_whitespace=True, min_length=1), AfterValidator(_require_visible_evidence)
]
EvidenceList = Annotated[list[EvidenceText], Field(strict=True, min_length=1)]


def edition_key(pdf_sha256: object, pdf_pages: object) -> EditionKey | None:
    """Identify exact PDF editions without coercing placeholders or numeric strings."""
    if not isinstance(pdf_sha256, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", pdf_sha256):
        return None
    if type(pdf_pages) is not int or pdf_pages <= 0:
        return None
    return pdf_sha256.lower(), pdf_pages


PerturbationVerdict = Literal[
    "HOLDS",
    "REFUTED_BY_COUNTEREXAMPLE",
    "PROOF_BREAKS_CONCLUSION_OPEN",
]


class PerturbationRecord(Schema):
    assumption_or_binding: EvidenceText
    verdict: PerturbationVerdict
    construction_or_derivation: EvidenceText
    affected_locations: list[EvidenceText] = Field(default_factory=list)


class AblationRecord(Schema):
    removed_artifact: EvidenceText
    equal_length_plain_alternative: EvidenceText
    degrades_prediction: EvidenceText
    intact_prediction: EvidenceText
    plain_candidate_condition: EvidenceText


class PrimaryDeepReadRecord(Schema):
    paper_id: EvidenceText
    role: Literal["landmark_classic", "confounder_matched_control"]
    matched_peer_id: EvidenceText
    citation: str
    edition_verified: str
    pdf_sha256: str = ""
    pdf_pages: int | None = Field(default=None, strict=True, gt=0)
    printed_page_map: str
    deep_read_status: Literal["PRIMARY_PAGE_VERIFIED_4TESTS", "COLLECTED_STATS_ONLY"] = "COLLECTED_STATS_ONLY"
    # Test A
    key_object_locators: EvidenceList
    verified_extraction_traps: list[str] = Field(default_factory=list)
    verified_original_defects: list[str] = Field(default_factory=list)
    # Test B (strictly separated provenance layers)
    prior_reader_judgment: str
    pivotal_evidence: EvidenceText
    decisive_operation: str
    condition_flips: list[str] = Field(default_factory=list)
    takeaway_48h: str
    explicitly_stated_limits: list[str] = Field(default_factory=list)
    derived_by_us_critiques: list[str] = Field(default_factory=list)
    editorial_transplant_hazards: list[str] = Field(default_factory=list)
    # Test C
    assumption_perturbation: PerturbationRecord
    binding_swap_cascade: EvidenceList
    artifact_ablation: AblationRecord
    # Test D
    confounder_control_notes: EvidenceText
    transferable_without_novelty: EvidenceList

    @model_validator(mode="after")
    def require_edition_and_distinct_peer(self) -> Self:
        # Preserve historical notes, but self-comparison cannot establish a matched control.
        if self.matched_peer_id == self.paper_id or edition_key(self.pdf_sha256, self.pdf_pages) is None:
            self.deep_read_status = "COLLECTED_STATS_ONLY"
        return self


class PrimaryDeepReadRegistry(Schema):
    schema_version: str = "15.0"
    methodology_note: str = ""
    records: list[PrimaryDeepReadRecord] = Field(default_factory=list)

    def verified_editions(self) -> dict[EditionKey, PrimaryDeepReadRecord]:
        return {
            key: record
            for record in self.records
            if record.deep_read_status == "PRIMARY_PAGE_VERIFIED_4TESTS"
            and (key := edition_key(record.pdf_sha256, record.pdf_pages)) is not None
        }


def load_primary_deep_reads(path: str | Path | None = None) -> PrimaryDeepReadRegistry:
    """Load a fresh registry. Missing files and malformed rows cannot confer verification."""
    source = Path(path) if path is not None else files(__package__).joinpath("data", REGISTRY_FILENAME)
    try:
        raw = json.loads(source.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or not isinstance(raw.get("records"), list):
            return PrimaryDeepReadRegistry()
        rows = raw.pop("records")
        registry = PrimaryDeepReadRegistry.model_validate(raw)
    except (OSError, ValueError, RecursionError):
        return PrimaryDeepReadRegistry()
    for row in rows:
        try:
            registry.records.append(PrimaryDeepReadRecord.model_validate(row))
        except ValidationError:
            # Quarantine a broken evidence object without discarding independent readings.
            continue
    return registry


def summarize_primary_deep_reads(path: str | Path | None = None) -> dict[str, Any]:
    reg = load_primary_deep_reads(path)
    verified = reg.verified_editions().values()
    landmarks = [r for r in verified if r.role == "landmark_classic"]
    controls = [r for r in verified if r.role == "confounder_matched_control"]
    verdicts: dict[str, int] = {}
    for r in verified:
        v = r.assumption_perturbation.verdict
        verdicts[v] = verdicts.get(v, 0) + 1
    return {
        "schema_version": reg.schema_version,
        "total_deep_read_4tests": len(verified),
        "landmarks_n": len(landmarks),
        "confounder_matched_controls_n": len(controls),
        "perturbation_verdicts": verdicts,
        "paper_ids": [r.paper_id for r in verified],
        "unverified_paper_ids": [r.paper_id for r in reg.records if r.deep_read_status != "PRIMARY_PAGE_VERIFIED_4TESTS"],
    }
