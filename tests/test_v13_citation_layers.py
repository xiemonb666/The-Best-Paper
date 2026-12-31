"""Independent synthetic citation evidence, including the project object store."""

import hashlib

import httpx
import pytest

from paperstudio.citation import load_citation_audit, measure_citation_layers, verify_project_citations
from paperstudio.service import PaperStudioService
from paperstudio.v9.baseline_audit import audit_manuscript_baseline


def _pdf(lines, targets=(), *, reverse=False):
    fitz = pytest.importorskip("pymupdf")
    with fitz.open() as doc:
        page = doc.new_page()
        rows = list(enumerate(lines))
        for i, text in reversed(rows) if reverse else rows:
            page.insert_text((50, 70 + 26 * i), text)
        # Independent named GoTo annotations, including wrapped fragments
        # sharing the same destination and non-citation cross-references.
        annots = []
        for i, name in enumerate(targets):
            xref = doc.get_new_xref()
            doc.update_object(xref, f"<< /Type/Annot /Subtype/Link /Rect [{50+i*15} 770 {60+i*15} 790]"
                                    f" /A << /S/GoTo /D ({name}) >> >>")
            annots.append(f"{xref} 0 R")
        doc.xref_set_key(page.xref, "Annots", "[" + " ".join(annots) + "]")
        return doc.tobytes()


@pytest.mark.parametrize("reverse", [False, True])
def test_pdf_fragment_multiplicity_and_references_are_independent(tmp_path, reverse):
    data = _pdf(["This follows [1, 2].", "References", "[1] First article.",
                 "A long continuation.", "[2] Second article.", "Appendix A", "More evidence [1]."],
                ["cite.x", "cite.x", "figure.1", "cite.y"], reverse=reverse)
    path = tmp_path / "test.pdf"
    path.write_bytes(data)
    layers = audit_manuscript_baseline("", pdf_path=path).citation_layers
    links = layers["in_text_links"]
    assert links["status"] == "MEASURED"
    assert links["value"]["pdf_link_fragments"] == 3
    assert links["value"]["citation_destinations"] == 2
    assert links["value"]["textual_citations"] == 2
    assert links["value"]["commands"] is None
    assert links["evidence"]["destination_fragments"] == {"x": 2, "y": 1}
    refs = layers["bibliography"]
    assert refs["value"]["entries"] == 2
    assert refs["evidence"]["parsed_references"] == [
        "[1] First article. A long continuation.", "[2] Second article.",
    ]
    for anchor in links["anchors"] + refs["anchors"]:
        assert anchor["href"].startswith("#page=1&")
        assert anchor["artifact_sha256"] == hashlib.sha256(data).hexdigest()
    for name in ("external_metadata", "text_support"):
        assert layers[name]["status"] == "EXTRACTION_FAILED"
        assert layers[name]["value"] is None and layers[name]["reason"]
        assert layers[name]["measurable_n"] == 0


def test_project_verifier_ignores_comparison_and_never_queries_pdf_text(tmp_path):
    manuscript, compare = tmp_path / "main.pdf", tmp_path / "other.pdf"
    manuscript.write_bytes(_pdf(["Ward (2024) showed this.", "References",
                                 "Ward, J. An example.", "2024. doi: 10.1234/example."], ["cite.ward"]))
    compare.write_bytes(_pdf(["Other [1, 2]", "References", "[1] Example.", "[2] Another."],
                             ["cite.other", "cite.extra"]))
    service = PaperStudioService()
    project = service.open_project(manuscript, project_dir=tmp_path / "audit.paperproject", compare_path=compare)
    state = service.get_state(project.id)
    manuscript.unlink()  # Verifier must read the immutable object, never the original path.
    with httpx.Client(transport=httpx.MockTransport(lambda request: pytest.fail("Unexpected registry request"))) as client:
        report = verify_project_citations(state, online=True, http_client=client)
    assert report.total_bib_entries == report.total_cited_keys == 1
    assert "2024. doi:" in report.entries[0].raw_reference
    assert report.citation_layers["in_text_links"]["evidence"]["destination_fragments"] == {"ward": 1}
    assert report.verified_count == 0 and report.warnings
    assert report.citation_layers["text_support"]["value"] is None


def test_text_only_pdf_without_annotations_does_not_invent_key_count(tmp_path):
    manuscript = tmp_path / "plain.pdf"
    manuscript.write_bytes(_pdf(["A result [1].", "References", "[1] Ward. A result."]))
    service = PaperStudioService()
    project = service.open_project(manuscript, project_dir=tmp_path / "audit.paperproject")
    report = verify_project_citations(service.get_state(project.id))
    assert report.total_cited_keys is None and report.warnings
    assert report.total_bib_entries == 1
    assert report.citation_layers["in_text_links"]["value"]["textual_citations"] == 1


def test_absence_requires_readable_evidence():
    layers = measure_citation_layers(pdf_data=_pdf(["This is a standalone note."]))
    for name in ("in_text_links", "bibliography"):
        assert layers[name]["status"] == "VERIFIED_ABSENT"
        assert layers[name]["value"] == 0
    assert layers["text_support"]["status"] == "STRUCTURALLY_NA"
    assert layers["text_support"]["applicable_n"] == 0
    for data in (_pdf([]), b"%PDF-1.7 broken"):
        layers = measure_citation_layers(pdf_data=data)
        for name in ("in_text_links", "bibliography"):
            assert layers[name]["status"] == "EXTRACTION_FAILED"
            assert layers[name]["value"] is None and layers[name]["reason"]


def test_mismatched_evidence_preserves_both_observations():
    data = _pdf(["We cite two articles.", "References", "[1] One article."], ["cite.a", "cite.b"])
    layers = measure_citation_layers(pdf_data=data, source_text=r"See \cite{x}.")
    assert layers["in_text_links"]["status"] == "EVIDENCE_CONFLICT"
    assert layers["in_text_links"]["evidence"]["source_keys"] == {"x": 1}
    assert layers["bibliography"]["status"] == "EVIDENCE_CONFLICT"
    assert layers["bibliography"]["evidence"]["parsed_references"] == ["[1] One article."]
    assert layers["bibliography"]["value"] is None


def test_source_counters_exclude_nocite_and_comments():
    source = r"""See \citep[compare]{x, y} and \citet{x}. \nocite{*}
% \cite{hidden}
\begin{thebibliography}{9}
\bibitem{x} X, 2020.
\bibitem{y} Y, 2021.
\end{thebibliography}"""
    report = audit_manuscript_baseline(source, verify_assets_and_citations=True)
    assert report.unresolved_citations == []
    counts = report.citation_layers["in_text_links"]["value"]
    assert (counts["commands"], counts["key_mentions"], counts["keys"]) == (2, 3, 2)
    assert counts["pdf_link_fragments"] is None
    assert report.citation_layers["bibliography"]["value"]["entries"] == 2


def test_required_pypdf_backend_retains_named_destinations(monkeypatch):
    from paperstudio.ingest import pdf

    data = _pdf(["See [1].", "References", "[1] One article."], ["cite.a"])
    monkeypatch.setattr(pdf, "_pymupdf", lambda: None)
    layers = measure_citation_layers(pdf_data=data)
    assert layers["in_text_links"]["value"]["citation_destinations"] == 1
    assert layers["bibliography"]["value"]["entries"] == 1


@pytest.mark.parametrize("fallback", [False, True])
def test_hanging_indent_and_larger_appendix_heading(monkeypatch, fallback):
    from paperstudio.ingest import pdf

    fitz = pytest.importorskip("pymupdf")
    with fitz.open() as doc:
        page = doc.new_page()
        for i, (x, size, text) in reversed(list(enumerate([
            (50, 10, "The first theorem follows Ward (2023)."),
            (50, 13, "References"),
            (50, 10, "Ward, J., Clark, A. and"),
            (62, 10, "Jones, Q. An article with a wrapped author list."),
            (62, 10, "Proceedings, 2023."),
            (50, 13, "A. Additional proofs"),
            (50, 10, "A second use of Ward (2023) appears here."),
        ]))):
            page.insert_text((x, 80 + 22*i), text, fontsize=size)
        data = doc.tobytes()
    if fallback:
        monkeypatch.setattr(pdf, "_pymupdf", lambda: None)
    layers = measure_citation_layers(pdf_data=data)
    assert layers["in_text_links"]["value"]["textual_citations"] == 2
    assert layers["bibliography"]["value"]["entries"] == 1
    bib = layers["bibliography"]
    assert bib["evidence"]["text_origins_only"] == fallback
    assert "Jones, Q." in bib["evidence"]["parsed_references"][0]
    assert "proofs" not in bib["evidence"]["parsed_references"][0]
    assert bib["anchors"][0]["page"] == 1


def test_unlinked_author_year_crosses_physical_line_without_double_count():
    data = _pdf(["Follow Ward et al.", "(2024).", "References", "Ward, A. An example, 2024."])
    layers = measure_citation_layers(pdf_data=data)
    assert layers["in_text_links"]["value"]["textual_citations"] == 1
    assert layers["in_text_links"]["value"]["pdf_link_fragments"] == 0
    assert layers["bibliography"]["value"]["entries"] == 1


def test_legacy_cache_does_not_resurrect_unverified_zero(tmp_path):
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir()
    (artifacts / "citation_audit.json").write_text('{"total_bib_entries":0,"total_cited_keys":0}')
    assert load_citation_audit(tmp_path) is None


@pytest.mark.parametrize("year,expected", [(2024, "MEASURED"), (1990, "EVIDENCE_CONFLICT")])
def test_registry_result_cannot_certify_text_support(tmp_path, year, expected):
    source = tmp_path / "source"
    source.mkdir()
    (source / "main.tex").write_text(
        r"\documentclass{article}\begin{document}See \cite{x}.\bibliography{refs}\end{document}"
    )
    (source / "refs.bib").write_text(
        "@article{x, author={Ward, John}, title={How Samples Interact},"
        "year={2024}, journal={Methods}, doi={10.1234/ex}}"
    )
    service = PaperStudioService()
    project = service.open_project(source, project_dir=tmp_path / "audit.paperproject")

    def lookup(request):
        assert request.url.path == "/works/10.1234/ex"
        return httpx.Response(200, json={"message": {
            "title": ["How Samples Interact"], "author": [{"family": "Ward", "given": "John"}],
            "published": {"date-parts": [[year]]},
        }})

    with httpx.Client(transport=httpx.MockTransport(lookup)) as client:
        report = verify_project_citations(service.get_state(project.id), online=True, http_client=client)
    assert report.citation_layers["external_metadata"]["status"] == expected
    assert report.citation_layers["text_support"]["status"] == "EXTRACTION_FAILED"
