"""Exercise the citation audit on imported projects and wire-format registry responses."""

import httpx
import pytest

from paperstudio.citation import citation_spans, verify_project_citations
from paperstudio.guard import validate_structure
from paperstudio.guard._syntax import scan, visible
from paperstudio.service import PaperStudioService


def _project(tmp_path, body, bib="", *, markdown=False):
    source = tmp_path / ("paper.md" if markdown else "paper.tex")
    if bib:
        (tmp_path / "refs.bib").write_text(bib, encoding="utf-8")
        if markdown:
            body = "---\nbibliography: refs.bib\n---\n" + body
        else:
            body += "\n" + r"\bibliography{refs}"
    if not markdown:
        body = "\\begin{document}\n" + body + "\n\\end{document}"
    source.write_text(body, encoding="utf-8")
    service = PaperStudioService()
    project = service.open_project(source, project_dir=tmp_path / "test.paperproject")
    return service.get_state(project.id)


def test_venue_fields_depend_on_bibtex_type(tmp_path):
    cases = [
        ("techreport", "institution"), ("phdthesis", "school"), ("mastersthesis", "school"),
        *((kind, field) for kind in ("misc", "unpublished")
          for field in ("eprint", "archivePrefix", "howpublished", "note")),
    ]
    bib = "\n".join(
        f"@{kind}{{r{i}, author={{A. Li}}, title={{Work {i}}}, year=2024, {field}={{venue {i}}}}}"
        for i, (kind, field) in enumerate(cases)
    )
    bib += "\n@article{article, author={A. Li}, title={Article}, year=2024, note={draft}}"
    keys = [f"r{i}" for i in range(len(cases))] + ["article"]
    state = _project(tmp_path, "\\cite{" + ",".join(keys) + "}", bib)
    report = verify_project_citations(state)
    assert not report.warnings and not report.undefined_keys
    assert len(report.entries) == len(keys)
    for i, entry in enumerate(report.entries[:-1]):
        assert entry.local_issues == [] and entry.raw_venue == f"venue {i}"
    assert report.entries[-1].local_issues == ["missing_venue"]


def test_title_collisions_require_identity_evidence(tmp_path):
    state = _project(tmp_path, r"\cite{HL26, Li26, copy, preprint, unrelated}", """
        @article{HL26, title={Identical title}, author={Hall, Al and Lee, Mei}, doi={10.1111/abc}}
        @article{Li26, title={Identical title}, author={Li, Ana}, doi={10.1111/xyz}}
        @article{copy, title={Newer title}, doi={https://doi.org/10.1111/ABC}}
        @misc{preprint, title={Identical title}, author={Mei Lee and Bob Wu}}
        @misc{unrelated, title={Identical title}, author={J. Baker}}
        @article{distinct1, title={Dataset}, author={Ana Li}, doi={10.1111/a}}
        @article{distinct2, title={Dataset}, author={Ana Li}, doi={10.1111/b}}
    """)
    report = verify_project_citations(state)
    assert sorted(report.duplicate_keys) == [["HL26", "copy"], ["HL26", "preprint"]]
    assert {e.key for e in report.entries if "duplicate_entry" in e.local_issues} == {
        "HL26", "copy", "preprint",
    }


def test_key_collision_is_reported_separately(tmp_path):
    state = _project(tmp_path, r"\cite{k}", """
        @misc{k, title={First}, author={Ana Li}}
        @misc{k, title={Second}, author={Ben Hall}}
    """)
    entries = verify_project_citations(state).entries
    assert len(entries) == 2
    assert all("duplicate_key" in e.local_issues and "duplicate_entry" not in e.local_issues for e in entries)


def test_duplicate_groups_do_not_merge_conflicting_dois_via_an_undated_copy(tmp_path):
    state = _project(tmp_path, r"\cite{a,b,x,y}", """
        @misc{a, title={Dataset}, author={Amy Lee}, doi={10.1234/a}}
        @misc{b, title={Dataset}, author={Amy Lee}, doi={10.1234/b}}
        @misc{x, title={Dataset}, author={Lee, A.}}
        @misc{y, title={Dataset}, author={Amy Lee}}
        @misc{p, title={Other}, author={Al Li and others}}
        @misc{q, title={Other}, author={Bea Wu and others}}
    """)
    report = verify_project_citations(state)
    assert report.duplicate_keys == [["a", "x", "y"], ["b", "x", "y"]]


def test_inline_bibliography_and_verbatim_share_guard_syntax(tmp_path):
    body = r"""See \citep[see][p. 4]{known} or \Textcite{known}.
    \verb|\cite{fake}| \verb*+\bibitem{other}+ \excite{wrong} % \cite{comment}
    \begin{verbatim}\bibitem{fake} \cite{hidden}\end{verbatim}
    \begin{thebibliography}{99}
    \bibitem[Author et al.(2024)]{known} Author et al. Work.
    \bibitem{unused} Another work.
    \end{thebibliography}"""
    state = _project(tmp_path, body)
    report = verify_project_citations(state, online=True, max_online=0)
    assert report.total_bib_entries == 2
    assert report.undefined_keys == [] and report.unused_keys == ["unused"]
    assert not report.warnings
    assert report.entries[0].entry_type == "bibitem" and report.entries[0].cite_count == 2
    assert report.entries[0].local_issues == []
    syntax = scan(visible(body, markdown=False)[0])
    assert syntax.bibitems == {"known", "unused"} and syntax.cites == {"known": 2}
    data = {state.files[0].id: body.encode()}
    assert validate_structure(state, data, data).status == "PASS"
    changed = {state.files[0].id: body.replace(r"\bibitem[Author et al.(2024)]{known}", "").encode()}
    assert validate_structure(state, data, changed).status == "BLOCK"


def test_pandoc_cites_offsets_mixed_with_tex_code_links_and_comments(tmp_path):
    body = (
        "阅读 95% [see @key:1, p. 2; -@key-2]. " + r"\cite{key:1}" + " [@missing]\n"
        r"\verb|[@hidden]| [@notcite](https://example.test) [a@b.com] <!-- [@comment] -->"
        "\n~~~tex\n[@fence]\n~~~\n\x60[@inline]\x60"
    )
    spans = list(citation_spans(body, latex=False))
    assert [(body[a:b], keys) for a, b, keys in spans] == [
        ("[see @key:1, p. 2; -@key-2]", ["key:1", "key-2"]),
        (r"\cite{key:1}", ["key:1"]), ("[@missing]", ["missing"]),
    ]
    syntax = scan(visible(body, markdown=True)[0], markdown=True)
    assert syntax.cites == {"key:1": 2, "key-2": 1, "missing": 1}
    state = _project(tmp_path, body, "@misc{key:1, title={One}}\n@misc{key-2, title={Two}}", markdown=True)
    report = verify_project_citations(state)
    assert report.undefined_keys == ["missing"]
    assert {e.key: e.cite_count for e in report.entries} == syntax.cites


def test_math_spans_keep_offsets_around_opaque_text():
    text = r"α \verb|$fake$| $x$ and \(y\) and \begin{align*}x=y\end{align*}."
    result = scan(visible(text, markdown=False)[0])
    assert [text[a:b] for a, b in result.math_spans] == result.math == ["x", "y", "x=y"]


def test_wrapped_and_repeated_input_citations_share_the_guard_inventory(tmp_path):
    (tmp_path / "shared.tex").write_bytes(rb"See \cite{X}. \verb|\cite{hidden}|")
    (tmp_path / "refs.tex").write_bytes(rb"\bibitem{X} A real inline entry.")
    state = _project(tmp_path, r"""
    \begin{center}\input{shared}\input{shared}\end{center}
    % \input{ignored}
    \begin{thebibliography}{1}\input{refs}\end{thebibliography}""")
    (tmp_path / "shared.tex").unlink()
    (tmp_path / "refs.tex").unlink()
    report = verify_project_citations(state)
    assert state.validation.status == "PASS"
    assert not report.warnings and not report.undefined_keys
    assert [(e.key, e.entry_type, e.cite_count) for e in report.entries] == [("X", "bibitem", 2)]


_TITLE = "Convergence of Adaptive Learning from Sparse Data in Deep Networks"
_AUTHORS = "Zhou, Ana and M. Pérez"


def _bib(key="ref", title=_TITLE, doi="10.1111/test"):
    return (f"@article{{{key}, title={{{title}}}, author={{{_AUTHORS}}}, year=2024, "
            f"journal={{Letters}}, doi={{{doi}}}}}")


def _crossref(title=_TITLE, authors=("Ana Zhou", "Mei Perez")):
    return {"title": [title], "published": {"date-parts": [[2024]]},
            "author": [{"given": name.split()[0], "family": name.split()[1]} for name in authors]}


def _online(state, handler, limit=50):
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        return verify_project_citations(state, online=True, http_client=client, max_online=limit)


@pytest.mark.parametrize(("record", "expected"), [
    (_crossref(), "VERIFIED"),
    (_crossref(authors=("Ana Zhou",)), "METADATA_MISMATCH"),
    (_crossref(authors=("Ana Zhou", "Mei Garcia")), "METADATA_MISMATCH"),
    (_crossref(authors=("Ana Zhou", "Jane Perez")), "METADATA_MISMATCH"),
    (_crossref(authors=("Ana Zhou", "Mei Perez", "Jo Li")), "METADATA_MISMATCH"),
    (_crossref(authors=("Mei Perez", "Ana Zhou")), "METADATA_MISMATCH"),
    (_crossref("Non-" + _TITLE), "METADATA_MISMATCH"),
    (_crossref("Non" + _TITLE), "METADATA_MISMATCH"),
    (_crossref(_TITLE.replace("Sparse Data", "Data Sparse")), "METADATA_MISMATCH"),
])
def test_online_title_polarity_order_and_all_authors(tmp_path, record, expected):
    state = _project(tmp_path, r"\cite{ref}", _bib())
    report = _online(state, lambda req: httpx.Response(200, json={"message": record}))
    assert report.entries[0].verification_status == expected
    assert bool(report.entries[0].mismatches) == (expected != "VERIFIED")


def test_search_prefers_full_author_match_over_wrong_coauthor(tmp_path):
    state = _project(tmp_path, r"\cite{ref}", _bib(doi=""))

    def handler(request):
        assert request.url.host == "api.openalex.org"
        return httpx.Response(200, json={"results": [
            {"title": _TITLE, "publication_year": 2024, "id": "https://openalex.org/" + key,
             "authorships": [{"author": {"display_name": n}} for n in ("Ana Zhou", coauthor)]}
            for key, coauthor in (("wrong", "Mei Garcia"), ("right", "Mei Perez"))
        ]})

    report = _online(state, handler)
    assert report.entries[0].matched_url == "https://openalex.org/right"
    assert report.verified_count == 1


@pytest.mark.parametrize(("outcome", "status"), [
    ("absent", "NO_CONFIDENT_MATCH"),
    ("found", "METADATA_MISMATCH"),
    ("error", "LOOKUP_ERROR"),
])
def test_doi_404_falls_back_to_title_without_verifying_bad_identifier(tmp_path, outcome, status, monkeypatch):
    monkeypatch.setattr("paperstudio.citation.verifier._arxiv_next", 0)
    state = _project(tmp_path, r"\cite{ref}", _bib(doi="10.1111/fake"))
    urls = []

    def handler(request):
        urls.append(request.url.path)
        if request.url.path == "/works/10.1111/fake":
            return httpx.Response(404)
        if request.url.host == "api.openalex.org":
            assert request.url.params["filter"] == "title.search:" + _TITLE
            return httpx.Response(200, json={"results": []})
        if request.url.host == "export.arxiv.org":
            return httpx.Response(200, text="<feed/>")
        assert request.url.host == "api.crossref.org" and request.url.path == "/works"
        if outcome == "error":
            return httpx.Response(503, headers={"Retry-After": "0"})
        items = [_crossref()] if outcome == "found" else []
        return httpx.Response(200, json={"message": {"items": items}})

    report = _online(state, handler)
    assert urls == (["/works/10.1111/fake", "/works"] + ["/works"] * (3 if outcome == "error" else 1)
                    + ([] if outcome == "found" else ["/api/query"]))
    assert report.entries[0].verification_status == status
    assert "404" in report.entries[0].mismatches[0]


@pytest.mark.parametrize("limit", [0, 1, 2])
def test_cap_counts_only_online_candidates(tmp_path, limit):
    state = _project(tmp_path, r"\cite{a,b,undefined}", _bib("a") + _bib("b") + _bib("unused"))
    calls = []

    def handler(request):
        calls.append(request.url)
        return httpx.Response(200, json={"message": _crossref()})

    report = _online(state, handler, limit)
    assert report.verified_count == len(calls) == limit
    assert any("truncated_at_cap" in w for w in report.warnings) == (limit < 2)
    assert report.unverified_count == 3 - limit
    assert report.undefined_keys == ["undefined"]
