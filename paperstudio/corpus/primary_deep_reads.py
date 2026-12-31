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
from functools import lru_cache
from importlib.resources import files
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from paperstudio.models import Schema

PerturbationVerdict = Literal[
    "HOLDS",
    "REFUTED_BY_COUNTEREXAMPLE",
    "PROOF_BREAKS_CONCLUSION_OPEN",
]


class PerturbationRecord(Schema):
    assumption_or_binding: str
    verdict: PerturbationVerdict
    construction_or_derivation: str
    affected_locations: list[str] = Field(default_factory=list)


class AblationRecord(Schema):
    removed_artifact: str
    equal_length_plain_alternative: str
    degrades_prediction: str
    intact_prediction: str
    plain_candidate_condition: str


class PrimaryDeepReadRecord(Schema):
    paper_id: str
    role: Literal["landmark_classic", "confounder_matched_control"]
    matched_peer_id: str
    citation: str
    edition_verified: str
    pdf_sha256: str = ""
    pdf_pages: int
    printed_page_map: str
    deep_read_status: Literal["PRIMARY_PAGE_VERIFIED_4TESTS"] = "PRIMARY_PAGE_VERIFIED_4TESTS"
    # Test A
    key_object_locators: list[str] = Field(default_factory=list)
    verified_extraction_traps: list[str] = Field(default_factory=list)
    verified_original_defects: list[str] = Field(default_factory=list)
    # Test B (strictly separated provenance layers)
    prior_reader_judgment: str
    pivotal_evidence: str
    decisive_operation: str
    condition_flips: list[str] = Field(default_factory=list)
    takeaway_48h: str
    explicitly_stated_limits: list[str] = Field(default_factory=list)
    derived_by_us_critiques: list[str] = Field(default_factory=list)
    editorial_transplant_hazards: list[str] = Field(default_factory=list)
    # Test C
    assumption_perturbation: PerturbationRecord
    binding_swap_cascade: list[str] = Field(default_factory=list)
    artifact_ablation: AblationRecord
    # Test D
    confounder_control_notes: str = ""
    transferable_without_novelty: list[str] = Field(default_factory=list)


class PrimaryDeepReadRegistry(Schema):
    schema_version: str = "15.0"
    methodology_note: str
    records: list[PrimaryDeepReadRecord] = Field(default_factory=list)


@lru_cache(maxsize=1)
def load_primary_deep_reads(path: str | Path | None = None) -> PrimaryDeepReadRegistry:
    raw = (
        Path(path).read_text(encoding="utf-8")
        if path is not None
        else files(__package__).joinpath("data", "primary_deep_reads_v15.json").read_text(encoding="utf-8")
    )
    return PrimaryDeepReadRegistry.model_validate(json.loads(raw))


def summarize_primary_deep_reads() -> dict[str, Any]:
    reg = load_primary_deep_reads()
    landmarks = [r for r in reg.records if r.role == "landmark_classic"]
    controls = [r for r in reg.records if r.role == "confounder_matched_control"]
    verdicts: dict[str, int] = {}
    for r in reg.records:
        v = r.assumption_perturbation.verdict
        verdicts[v] = verdicts.get(v, 0) + 1
    return {
        "schema_version": reg.schema_version,
        "total_deep_read_4tests": len(reg.records),
        "landmarks_n": len(landmarks),
        "confounder_matched_controls_n": len(controls),
        "perturbation_verdicts": verdicts,
        "paper_ids": [r.paper_id for r in reg.records],
    }
