"""Registry regressions use only synthetic records and an in-memory transport."""

import httpx
import pytest

from paperstudio.citation import verifier
from paperstudio.service import PaperStudioService


def _record(title):
    return {"title": title, "publication_year": 2024,
            "authorships": [{"author": {"display_name": "Pia Elm"}}]}


@pytest.mark.parametrize(("title", "query"), [
    ("Gulls, boats: A survey", "Gulls boats A survey"),
    ("One:Two,Three", "One Two Three"),
    ("Foxes, publication_year:1901", "Foxes publication_year 1901"),
    ("Rare coastal birds", "Rare coastal birds"),
])
def test_openalex_filter_separators_are_removed_only_from_query(title, query):
    entry = verifier._entry("article", "birds", {"title": title, "author": "Pia Elm", "year": "2024"}, 1)

    def handler(request):
        assert request.url.host == "api.openalex.org"
        assert request.url.params["filter"] == "title.search:" + query
        return httpx.Response(200, json={"results": [_record(title)]})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        verifier._lookup(entry, client, timeout=1)
    assert entry.raw_title == entry.matched_title == title
    assert entry.verification_status == "VERIFIED"


def test_crossref_fallback_retains_openalex_reserved_characters():
    title = "Species, seasons: A field guide"
    entry = verifier._entry("book", "guide", {"title": title, "author": "Pia Elm", "year": "2024"}, 1)

    def handler(request):
        if request.url.host == "api.openalex.org":
            return httpx.Response(200, json={"results": []})
        assert request.url.host == "api.crossref.org" and request.url.params["query.title"] == title
        item = {"title": [title], "published": {"date-parts": [[2024]]},
                "author": [{"given": "Pia", "family": "Elm"}]}
        return httpx.Response(200, json={"message": {"items": [item]}})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        verifier._lookup(entry, client, timeout=1)
    assert entry.matched_source == "crossref" and entry.verification_status == "VERIFIED"


@pytest.mark.parametrize(("fields", "expected"), [
    ("date={2024-02-29}", "2024"), ("date={2024-02}", "2024"), ("date={2024}", "2024"),
    ("year=2024, date={2021-03-04}", "2024"), ("year=2024", "2024"),
    ("date={2023-02-29}", ""), ("date={forthcoming}", ""), ("urldate={2024-01-01}", ""),
])
def test_biblatex_publication_date_in_registry_match(fields, expected):
    bib = "@article{bird, title={Coastal birds}, author={Pia Elm}, journal={Notes}, " + fields + "}"
    kind, key, parsed = next(verifier._parse_bib(bib, "fixture.bib", []))
    entry = verifier._entry(kind, key, parsed, 1)
    assert entry.raw_year == expected
    assert ("missing_year" in entry.local_issues) == (not expected)
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json={"results": [_record("Coastal birds")]}))
    with httpx.Client(transport=transport) as client:
        verifier._lookup(entry, client, timeout=1)
    assert entry.verification_status == ("VERIFIED" if expected else "METADATA_MISMATCH")


@pytest.mark.parametrize("redirect", [None, 301, 307])
@pytest.mark.parametrize("injected", [True, False])
def test_registry_redirects_with_owned_and_injected_clients(tmp_path, monkeypatch, redirect, injected):
    source = tmp_path / "paper.tex"
    source.write_bytes(rb"\begin{document}\cite{bird}\bibliography{refs}\end{document}")
    (tmp_path / "refs.bib").write_bytes(
        b"@article{bird,title={Coastal birds},author={Pia Elm},journal={Notes},date={2024-02-29}}"
    )
    service = PaperStudioService()
    project = service.open_project(source, project_dir=tmp_path / "test.paperproject")
    state = service.get_state(project.id)
    paths = []

    def handler(request):
        paths.append(request.url.path)
        assert request.url.host == "api.openalex.org"
        if redirect and request.url.path == "/works":
            return httpx.Response(redirect, headers={"Location": "/new-works"})
        return httpx.Response(200, json={"results": [_record("Coastal birds")]})

    transport = httpx.MockTransport(handler)
    if injected:
        with httpx.Client(transport=transport) as client:
            report = verifier.verify_project_citations(state, online=True, http_client=client)
            assert not client.is_closed
    else:
        make_client = httpx.Client

        def local_client(**options):
            assert options["follow_redirects"] is True
            return make_client(transport=transport, **options)

        monkeypatch.setattr(verifier.httpx, "Client", local_client)
        report = verifier.verify_project_citations(state, online=True)
    assert paths == (["/works", "/new-works"] if redirect else ["/works"])
    assert report.verified_count == 1
    assert report.citation_layers["text_support"]["value"] is None
