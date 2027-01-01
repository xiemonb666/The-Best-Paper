"""Check shipped bytes independently of the benchmark loader's normalization."""

import hashlib
import json
import re
from pathlib import Path

import pytest


DATA = Path(__file__).resolve().parents[1] / "paperstudio" / "corpus" / "data"


def test_published_pins_cover_every_bundled_catalog_as_lf_bytes():
    snapshot = json.loads((DATA / "best_paper_empirical_laws.json").read_bytes())
    pins = snapshot["provenance"]["catalog_sha256"]
    catalogs = {
        path.stem: path for path in DATA.glob("*.json")
        if path.stem.startswith(("exemplars_", "curation_rejections"))
    }
    assert pins.keys() == catalogs.keys()
    for name, path in catalogs.items():
        raw = path.read_bytes()
        assert b"\r" not in raw, name
        assert hashlib.sha256(raw).hexdigest() == pins[name], name


def test_corpus_json_contains_no_email_addresses_or_clipped_contacts():
    # PDF excerpts can end before the top-level domain. Keep metric notation such as Recall@5.
    contact = re.compile(r"mailto:|[\w}]@\s*(?:[a-z]{2}|[\w-]+\.[a-z])", re.I)
    for path in DATA.rglob("*.json"):
        decoded = json.dumps(json.loads(path.read_bytes()), ensure_ascii=False)
        assert not contact.search(decoded), path.name


def test_excerpt_export_checks_for_contacts_before_clipping():
    pytest.importorskip("pymupdf")
    pytest.importorskip("scipy")
    from scripts.rebuild_corpus_v14 import _provenance_excerpt

    assert _provenance_excerpt("A finding. {first,second}@example.org") is None
    assert _provenance_excerpt("A finding. " * 21 + "author@example.org") is None
    assert _provenance_excerpt("Extracted contact name@domain") is None
    metrics = "We compare Pass@k and Recall@10. " * 10
    assert _provenance_excerpt(metrics) == metrics[:240]
