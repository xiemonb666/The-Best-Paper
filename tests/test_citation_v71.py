"""Offline regression cases for v7.1 citation identity and registry fallbacks."""

import re
from types import SimpleNamespace

import httpx
import pytest

from paperstudio.citation import verifier as v


def test_string_redefinition_preserves_earlier_entries_and_cycles_are_bounded():
    warnings = []
    refs = '''@string{conf="Old"} @article{a, journal=conf}
              @string{conf=conf # " Series"} @article{b, journal=conf}
              @string{recursive=recursive} @article{c, title=recursive}'''
    a, b, c = list(v._parse_bib(refs, "refs.bib", warnings))
    assert a[2]["journal"] == "Old" and b[2]["journal"] == "Old Series"
    assert "title" not in c[2] and any("cyclic" in warning for warning in warnings)


@pytest.mark.parametrize(("fields", "expected"), [
    ({"eprint": "2401.01234", "archiveprefix": "arXiv"}, "2401.01234"),
    ({"eprint": "2401.01234", "archiveprefix": "HAL"}, ""),
    ({"eprint": "2401.01234", "eprinttype": "pubmed"}, ""),
    ({"eprint": "hep-th/9901001v3"}, "hep-th/9901001v3"),
    ({"eprint": "cs.LG/0601001"}, "cs.LG/0601001"),
    ({"url": "https://arxiv.org/pdf/2401.01234v2.pdf?download=1"}, "2401.01234v2"),
    ({"note": "Available as arXiv:0704.0001."}, "0704.0001"),
    ({"journal": "arXiv preprint arXiv:2401.01234"}, "2401.01234"),
    ({"booktitle": "Proceedings (arXiv:2401.01234v1)"}, "2401.01234v1"),
    ({"howpublished": r"\url{https://arxiv.org/abs/2401.01234}"}, "2401.01234"),
    ({"eprint": "2024.01234"}, ""),
    ({"eprint": "10.1234/2401.01234"}, ""),
    ({"eprint": "2401.012345"}, ""),
    ({"journal": "arXiv:2401.01234v0"}, ""),
    ({"note": "arXiv:2401.01234abc"}, ""),
    ({"note": "Journal 2401.01234"}, ""),
    ({"url": "https://notarxiv.org/abs/2401.01234"}, ""),
])
def test_identifier_grammar_and_venue(fields, expected):
    entry = v._entry("misc", "sample", fields, 1)
    assert entry.raw_arxiv == expected
    if "url" in fields and expected:
        assert entry.raw_venue == "arXiv" and "missing_venue" not in entry.local_issues


@pytest.mark.parametrize(("bib", "registry"), [
    (r"Garc{\'{\i}}a, Ana", "Ana García"),
    (r"S{\o}ren, {\L}ukasz", "Łukasz Søren"),
    (r"S\o ren, \L ukasz", "Łukasz Søren"),
    (r"Wei{\ss}, {\AE}gir", "Ægir Weiß"),
    ("Doe, Jr., John", "John Doe Jr."),
    ("Smith-Jones, Jean-Paul", "J.-P. Smith Jones"),
    ("de la Cruz, Juan", "Juan de la Cruz"),
    ("García Márquez, Gabriel", "Gabriel Garcia Marquez"),
    ("{Research and Development Institute}", "Research and Development Institute"),
    ("Miller, A. and others", "Ana Miller and Jon Bell and Mei Zhou"),
])
def test_author_variants_match_in_both_directions(bib, registry):
    assert v._authors_match(bib, registry)
    assert v._authors_match(registry, bib)


@pytest.mark.parametrize(("bib", "registry"), [
    ("Miller, Ana and others", "Jon Bell and Ana Miller"),
    ("Miller, Ana and others", "Ana Miller"),
    ("Smith-Jones, Jean-Paul", "J.-P. Jones"),
    ("de la Cruz, Juan", "Juan Cruz"),
    ("{National Health Group}", "Natural Health Group"),
    ("Miller, Ana and Kim, Bob", "Ana Miller and Jay Kim"),
])
def test_no_author_false_certification(bib, registry):
    assert not v._authors_match(bib, registry)


@pytest.fixture
def clock(monkeypatch):
    delays = []
    monkeypatch.setattr(v, "time", SimpleNamespace(
        monotonic=lambda: sum(delays), time=lambda: 0, sleep=delays.append,
    ))
    monkeypatch.setattr(v, "_arxiv_next", 0.0)
    return delays


def _verify(handler, **fields):
    entry = v._entry("article", "ref", {
        "title": "Non-Convex {Learning}", "author": "Jane Lee", "year": "2024",
        "journal": "Letters", **fields,
    }, 1)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        v._lookup(entry, client, timeout=1)
    assert entry.reason_codes
    assert not re.search(r"[\u4e00-\u9fff]", entry.explanation + "".join(entry.mismatches))
    return entry


def _oa(title="Nonconvex Learning", key="A", name="Jane Lee"):
    return {"id": key, "title": title, "publication_year": 2024,
            "authorships": [{"author": {"display_name": name}}]}


_ATOM = """<feed xmlns="http://www.w3.org/2005/Atom">
    <entry><title>Error</title></entry><entry><id>https://arxiv.org/abs/2401.12345</id>
      <title>Nonconvex Learning</title>
      <author><name>Jane Lee</name></author><published>2024-01-02</published>
    </entry></feed>"""


def test_doi_then_arxiv_id_before_any_title_search(clock):
    calls = []

    def handler(req):
        calls.append(req.url.host)
        if req.url.host == "api.crossref.org":
            return httpx.Response(404)
        assert req.url.params["id_list"] == "2401.12345"
        return httpx.Response(200, text=_ATOM)

    result = _verify(handler, doi="10.0000/test", journal="arXiv preprint arXiv:2401.12345")
    assert calls == ["api.crossref.org", "export.arxiv.org"]
    assert result.matched_source == "arxiv" and result.verification_status == "METADATA_MISMATCH"
    assert result.reason_codes == ["doi_not_found"]


def test_provider_failures_and_bad_records_do_not_mask_a_good_atom_entry(clock):
    calls = []

    def handler(req):
        calls.append(req.url.host)
        if "id_list" in req.url.params:
            return httpx.Response(200, text="<feed/>")
        if req.url.host == "api.openalex.org":
            raise httpx.ReadTimeout("simulated failure")
        if req.url.host == "api.crossref.org":
            return httpx.Response(200, json={"message": {"items": [None, {}, {"title": []}]}})
        assert req.url.params["search_query"] == 'ti:"Non-Convex Learning"'
        return httpx.Response(200, text=_ATOM)

    result = _verify(handler, eprint="2401.99999")
    assert result.matched_source == "arxiv"
    assert calls == ["export.arxiv.org", "api.openalex.org", "api.crossref.org", "export.arxiv.org"]
    assert clock == [3.0]
    assert {"arxiv_id_not_found", "openalex_lookup_error", "crossref_lookup_error"} <= set(result.reason_codes)


@pytest.mark.parametrize("provider", ["openalex", "crossref"])
def test_one_malformed_record_does_not_poison_provider(provider, clock):
    def handler(req):
        if req.url.host == "api.openalex.org":
            if provider != "openalex":
                return httpx.Response(500)
            return httpx.Response(200, json={"results": [None, {"title": "!!!"}, {}, _oa()]})
        assert req.url.host == "api.crossref.org"
        valid = {"title": ["Nonconvex Learning"], "author": [{"family": "Lee", "given": "Jane"}],
                 "published": {"date-parts": [[2024]]}}
        return httpx.Response(200, json={"message": {"items": [{}, {"title": []}, valid]}})

    result = _verify(handler)
    assert result.verification_status == "VERIFIED" and result.matched_source == provider


def test_ambiguous_distinct_matches_and_duplicate_response(clock):
    def lookup(second):
        return _verify(lambda req: httpx.Response(200, json={"results": [_oa(), _oa(key=second)]}))

    assert lookup("A").verification_status == "VERIFIED"
    assert lookup("B").verification_status == "AMBIGUOUS_MATCH"


def test_no_reverse_false_certification_or_hallucination_on_search_miss(clock):
    def handler(req):
        if req.url.host == "api.openalex.org":
            return httpx.Response(200, json={"results": [_oa(title="Cars and Dogs")]})
        if req.url.host == "api.crossref.org":
            return httpx.Response(200, json={"message": {"items": []}})
        return httpx.Response(200, text="<feed/>")

    partial = _verify(handler, title="Cats and Dogs")
    assert partial.verification_status == "METADATA_MISMATCH"
    assert "title_mismatch" in partial.reason_codes
    assert _verify(handler, title="Forest Ecology").verification_status == "NO_CONFIDENT_MATCH"
    prefix = "A Long Investigation into the Dynamics of "
    assert not v._title_score(prefix + "Cats and Dogs", prefix + "Cars and Dogs")[0]
    assert not v._title_score("Convex Learning", "Non-Convex Learning")[0]


def test_resolved_identifier_with_unrelated_work_and_authors_is_flagged(clock):
    unrelated = {"title": ["Arctic Bird Migration"], "author": [{"family": "Feld", "given": "Jo"}],
                 "issued": {"date-parts": [[1990]]}}
    result = _verify(lambda req: httpx.Response(200, json={"message": unrelated}), doi="10.1234/example")
    assert result.verification_status == "SUSPECT_HALLUCINATION"
    assert "identifier_contradiction" in result.reason_codes


def test_retry_after_http_date_seconds_and_bounded_exhaustion(clock):
    attempts = []

    def handler(req):
        attempts.append(req.url.host)
        if req.url.host == "api.openalex.org":
            return httpx.Response(429, headers={"Retry-After": "2"})
        assert req.url.host == "api.crossref.org"
        if len(attempts) == 4:
            return httpx.Response(503, headers={"Retry-After": "Thu, 01 Jan 1970 00:00:07 GMT"})
        valid = {"title": ["Nonconvex Learning"], "author": [{"family": "Lee", "given": "Jane"}],
                 "issued": {"date-parts": [[2024]]}}
        return httpx.Response(200, json={"message": {"items": [valid]}})

    assert _verify(handler).verification_status == "VERIFIED"
    assert clock == [2.0, 2.0, 7.0] and len(attempts) == 5
