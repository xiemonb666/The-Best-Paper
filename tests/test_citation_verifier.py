"""Local object integrity and mock-only registry checks."""

import hashlib
from pathlib import Path

import httpx
import pytest

from paperstudio.citation import load_citation_audit, save_citation_audit, verify_project_citations
from paperstudio.models import SourceFile
from paperstudio.service import PaperStudioService


def _state(tmp_path, body, *bibliographies):
    path = tmp_path / "paper.md"
    path.write_text(body, encoding="utf-8")
    service = PaperStudioService()
    project = service.open_project(path, project_dir=tmp_path / "test.paperproject")
    state = service.get_state(project.id)
    for i, bib in enumerate(bibliographies):
        data = bib.encode()
        sha = hashlib.sha256(data).hexdigest()
        folder = Path(project.project_dir) / ("objects" if i % 2 else "objects/sha256")
        folder.mkdir(exist_ok=True, parents=True)
        (folder / sha).write_bytes(data)
        state.files.append(SourceFile(path=f"subdir/{i}.bib", sha256=sha, size_bytes=len(data)))
    return state


def test_local_bib_objects_and_artifact(tmp_path):
    state = _state(tmp_path, r"Read \citep*[see][p. 2]{one, two, unknown}, \citet{one}. \nocite{skip}",
                   r'''@string{venue = "Test"}
                   @comment{ignore @article{fake, year=2025}}
                   @inproceedings{one, title="A {Nested {GPU}} Result",
                     author={M{\"u}ller, Ana and Yu, Li}, booktitle=venue # " Conf", year=2024,
                     doi={https://doi.org/10.1234/EXAMPLE}}
                   @misc{unused, title={Placeholder}, year={2099}, note={arXiv:2310.01234v2}}''',
                   r'''@article(two, title={A nested GPU result}, doi="10.1234/example",
                            url={https://arxiv.org/pdf/2201.02345.pdf})''')
    report = verify_project_citations(state)
    assert report.mode == "offline" and report.total_bib_entries == report.total_cited_keys == 3
    assert report.undefined_keys == ["unknown"] and report.unused_keys == ["unused"]
    assert report.duplicate_keys == [["one", "two"]]
    one, unused, two, unknown = report.entries
    assert one.cite_count == 2 and one.raw_venue == "Test Conf"
    assert one.raw_title == "A {Nested {GPU}} Result" and one.raw_authors.startswith(r'M{\"u}ller')
    assert one.local_issues == ["duplicate_entry"]
    assert {"missing_year", "missing_venue", "missing_author"} <= set(two.local_issues)
    assert {"suspicious_placeholder", "future_year"} <= set(unused.local_issues)
    assert (two.raw_arxiv, unused.raw_arxiv) == ("2201.02345", "2310.01234v2")
    assert unknown.verification_status == "UNDEFINED_KEY" and unknown.local_issues == ["undefined_in_bib"]
    root = Path(state.project.project_dir)
    assert load_citation_audit(root) is None
    assert save_citation_audit(root, report) == root / "artifacts/citation_audit.json"
    assert load_citation_audit(root) == report
    (root / "objects" / state.files[-1].sha256).write_bytes(b"@misc{fake, year=2000}")
    damaged = verify_project_citations(state)
    assert damaged.warnings and damaged.undefined_keys == ["two", "unknown"]


def _record(year=2024, surname="Müller", title="How Networks Learn"):
    return {"title": [title], "author": [{"family": surname, "given": "Ana"}],
            "published": {"date-parts": [[year]]}, "URL": "https://doi.org/10.1234/test"}


def _bib(key="ref", extra=""):
    return (r'@article{' + key + r', author={M{\"u}ller, Ana}, title={How {Networks} Learn}, '
            'year=2024, journal="Letters", ' + extra + "}")


def test_doi_arxiv_openalex_and_budget(tmp_path):
    state = _state(tmp_path, r"\cite{doi,pre,oa,skip}", _bib("unused") +
                   _bib("doi", 'doi="10.1234/test"') + _bib("pre", "eprint={2401.12345}") +
                   _bib("oa") + _bib("skip"))
    seen = []

    def handler(request):
        assert request.headers["User-Agent"] == "PaperStudio/4.0 (scientific-citation-audit)"
        seen.append(request.url.host)
        if request.url.host == "api.crossref.org":
            assert request.url.path == "/works/10.1234/test"
            return httpx.Response(200, json={"message": _record(2021, "Taylor")})
        if request.url.host == "export.arxiv.org":
            assert request.url.params["id_list"] == "2401.12345"
            return httpx.Response(200, text="""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
                <id>https://arxiv.org/abs/2401.12345</id><title>How Networks Learn</title>
                <author><name>Ana Müller</name></author><published>2023-01-01</published></entry></feed>""")
        assert request.url.host == "api.openalex.org" and request.url.params["per-page"] == "3"
        return httpx.Response(200, json={"results": [{"display_name": "How Networks Learn",
            "publication_year": 2024, "authorships": [{"author": {"display_name": "Ana Müller"}}]}]})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        report = verify_project_citations(state, online=True, max_online=3, http_client=client)
        assert not client.is_closed
    unused, doi, pre, oa, skip = report.entries
    assert len(seen) == 3 and report.verified_count == 2 and report.mismatch_count == 1
    assert doi.verification_status == "METADATA_MISMATCH" and len(doi.mismatches) == 2
    assert "2021" in doi.explanation and "Taylor" in doi.explanation
    assert pre.matched_source == "arxiv" and "1 年" in pre.explanation
    assert oa.matched_source == "openalex" and oa.title_similarity == 1
    assert unused.verification_status == skip.verification_status == "UNVERIFIED_OFFLINE"


@pytest.mark.parametrize(("result", "status"), [
    ("empty", "SUSPECT_HALLUCINATION"), ("weak", "SUSPECT_HALLUCINATION"),
    ("moderate", "METADATA_MISMATCH"), ("strong", "VERIFIED"),
    ("http", "LOOKUP_ERROR"), ("timeout", "LOOKUP_ERROR"), ("invalid", "LOOKUP_ERROR"),
])
def test_search_fallback_never_confuses_errors_with_absence(tmp_path, result, status):
    state = _state(tmp_path, r"\cite{ref}", _bib())

    def handler(request):
        if request.url.host == "api.openalex.org":
            return httpx.Response(200, json={"results": []})
        assert request.url.host == "api.crossref.org" and request.url.params["rows"] == "3"
        assert "muller" in request.url.params["query.bibliographic"]
        if result == "http":
            return httpx.Response(503)
        if result == "timeout":
            raise httpx.ReadTimeout("timeout")
        if result == "invalid":
            return httpx.Response(200, json={})
        titles = {"weak": "Unrelated", "moderate": "How Networks Fail", "strong": "How Networks Learn"}
        items = [] if result == "empty" else [_record(title=titles[result])]
        return httpx.Response(200, json={"message": {"items": items}})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        report = verify_project_citations(state, online=True, http_client=client)
    assert report.entries[0].verification_status == status
    assert report.suspect_hallucination_count == int(status == "SUSPECT_HALLUCINATION")


def test_reject_atom_dtd(tmp_path):
    state = _state(tmp_path, r"\cite{ref}", _bib(extra="eprint={2401.11111}"))
    transport = httpx.MockTransport(lambda _: httpx.Response(200, text='<!DOCTYPE feed><feed/>'))
    with httpx.Client(transport=transport) as client:
        report = verify_project_citations(state, online=True, http_client=client)
    assert report.entries[0].verification_status == "LOOKUP_ERROR"


def test_imported_tex_bib_and_comments(tmp_path):
    source = tmp_path / "main.tex"
    source.write_text(r"""\documentclass{article}
\begin{document}
\section{Evidence}
See \cite*{ref}, \citeauthor{ref} and \parencite[Sec. 2]{ref}. % \cite{comment}
\excite{not-a-key}
\bibliography{library}
\end{document}""", encoding="utf-8")
    bib = tmp_path / "library.bib"
    bib.write_text(_bib(extra='url="https://doi.org/10.1234/test"'), encoding="utf-8")
    service = PaperStudioService()
    project = service.open_project(source, project_dir=tmp_path / "real.paperproject")
    bib.unlink()
    report = verify_project_citations(service.get_state(project.id))
    assert report.total_bib_entries == 1 and report.undefined_keys == []
    assert report.entries[0].cite_count == 3 and report.entries[0].raw_doi == "10.1234/test"
