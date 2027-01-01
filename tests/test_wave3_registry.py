"""A matching PDF alone cannot substitute for the comparison and swap tests."""

import json

import pytest

from paperstudio.corpus.primary_deep_reads import (
    REGISTRY_FILENAME,
    load_primary_deep_reads,
    summarize_primary_deep_reads,
)
from paperstudio.corpus.store import ExemplarCorpus


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("matched_peer_id", None),
        ("matched_peer_id", " \t "),
        ("matched_peer_id", " candidate "),
        ("confounder_control_notes", None),
        ("confounder_control_notes", "\n "),
        *[
            (field, value)
            for field in ("binding_swap_cascade", "transferable_without_novelty")
            for value in (None, [], [" \t"], ["evidence", " "], "unchecked", [42])
        ],
    ],
)
def test_incomplete_four_test_evidence_revokes_only_its_edition(tmp_path, field, value):
    first, second, *_ = load_primary_deep_reads().verified_editions().values()
    candidate = first.model_dump()
    candidate.update(paper_id="candidate", matched_peer_id="peer")
    entry = {
        "id": candidate["paper_id"],
        "title": "Candidate paper",
        "pdf_sha256": candidate["pdf_sha256"],
        "pdf_pages": candidate["pdf_pages"],
    }
    (tmp_path / "exemplars_v4.json").write_text(json.dumps([entry]), encoding="utf-8")
    registry = tmp_path / REGISTRY_FILENAME

    def save():
        registry.write_text(json.dumps({"records": [candidate, second.model_dump()]}), encoding="utf-8")

    save()
    corpus = ExemplarCorpus(tmp_path)
    assert corpus.stats()["primary_4test_catalog_matched_count"] == 1
    if value is None:
        del candidate[field]
    else:
        candidate[field] = value
    save()
    assert summarize_primary_deep_reads(registry)["paper_ids"] == [second.paper_id]
    assert corpus.stats()["primary_4test_catalog_matched_count"] == 0
    record = corpus.get("candidate")
    assert record.deep_read_status != "PRIMARY_PAGE_VERIFIED_4TESTS"
    assert "primary_deep_read_v15" not in record.details
