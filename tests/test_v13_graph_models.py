from __future__ import annotations

import pytest
from pydantic import ValidationError

from paperstudio.docgraph import (
    Anchor, DiscardRegion, DocumentObject, FieldMeasurement, MeasurementStatus,
)
from paperstudio.editorial.v8_engine import rank_tournament_routes_constrained


def test_five_states_have_distinct_denominators_and_traceable_absence():
    anchor = Anchor(page=3, bbox=(18, 33, 170, 55))
    rows = [FieldMeasurement(status=state, value=4 if state == "MEASURED" else None,
                             anchors=[anchor]) for state in MeasurementStatus]
    assert [r.value for r in rows] == [4, 0, None, None, None]
    summary = FieldMeasurement.summarize(rows)
    assert (summary.total_n, summary.applicable_n, summary.measurable_n) == (5, 4, 2)
    assert summary.coverage == 0.5
    assert summary.missing_breakdown == {
        "EVIDENCE_CONFLICT": 1, "STRUCTURALLY_NA": 1, "EXTRACTION_FAILED": 1,
    }
    assert summary.anchors[0].href == "#page=3&zoom=150,18,33&bbox=18,33,170,55"
    assert FieldMeasurement.summarize([]).coverage is None
    with pytest.raises(ValidationError):
        FieldMeasurement(status="EXTRACTION_FAILED", value=0)
    with pytest.raises(ValidationError):
        FieldMeasurement(status="MEASURED", value=0)
    with pytest.raises(ValidationError):
        FieldMeasurement(status="MEASURED", value=3, total_n=2, measurable_n=1)


def test_normalization_is_reversible_without_erasing_math():
    row = DocumentObject(object_id="sample", page=1, bbox=(0, 0, 80, 10), role="body",
                         raw_text="  ﬁrst\u2009 \nx² − y\u00ad")
    assert row.normalized_text == "first x² − y"
    assert row.norm_ops_inverse_map[:2] == [2, 2]
    assert "".join(row.raw_text[i] for i in row.norm_ops_inverse_map) == "ﬁﬁrst\u2009x² − y"
    assert len(row.polygon) == 4


@pytest.mark.parametrize("text,flag", [
    ("Fig. 8 is different", "figure"), ("x ≥ y", "equation"), ("For every pair", "quantifier"),
    ("See [4, 12]", "citation"), ("increased sharply", "possible_continuation"),
    ("experi-", "possible_continuation"), ("Running title", None),
])
def test_risky_discards_require_review(text, flag):
    obj = DiscardRegion(object_id="ignored", page=1, bbox=(0, 0, 80, 10),
                        role="footer", raw_text=text, reason="margin")
    assert obj.quarantine == (flag is not None)
    if flag:
        assert flag in obj.flags
        assert obj.review_reason


def test_no_aesthetic_compensation_or_weighted_reward():
    def candidate(key, transfer, boundary, voice):
        return {"route_id": key, "feasible": True, "scores": {
            "understanding": 7, "transfer": transfer, "boundary_retention": boundary,
            "lunch_retelling": 6, "curiosity_pull": 5, "author_voice": voice, "visual_clarity": voice,
        }}
    original = candidate("R0_original", 8, 8, 2)
    for new in (candidate("rewrite", 9, 7, 10), candidate("pretty", 8, 8, 10)):
        result = rank_tournament_routes_constrained([original, new])
        assert result["recommended_route_id"] is None
        assert len(result["frontier"]) == 2
        assert all("constrained_score" not in r for r in result["admissible_routes"])
