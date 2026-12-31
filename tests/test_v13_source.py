"""Route 1 must preserve PDF evidence even when supplied a plausible sibling draft."""

import hashlib

import pytest

from paperstudio.docgraph import DocumentGraph, DocumentObject, WorkVersionIdentity
from paperstudio.docgraph.source import attach_source


def _graph(*rows):
    return DocumentGraph(
        identity=WorkVersionIdentity(work_id="work", version_id="submitted", artifact_sha256="d" * 64,
                                     source_role="pdf"),
        route="native_pdf",
        pages=[dict(height=800), dict(height=800)],
        objects=[DocumentObject(object_id=f"o{i}", role=role, raw_text=text,
                                page=page, bbox=(30, y, 250, y + 15))
                 for i, (role, text, page, y) in enumerate(rows)],
    )


def test_active_tex_graph_preserves_offsets_and_never_executes(tmp_path):
    entry = tmp_path / "main.tex"
    entry.write_text(r"""\documentclass{article}
\newcommand{\unused}{\input{unreachable}}
\includeonly{part}
\begin{document}
\verb|\input{unreachable}|
% \include{unreachable}
\begin{verbatim}\input{unreachable}\end{verbatim}
\iffalse\input{unreachable}\else\include{part}\fi
\include{unreachable}
\end{document}\input{unreachable}""", encoding="utf-8")
    (tmp_path / "unreachable.tex").write_bytes(b"\xff")
    (tmp_path / "part.tex").write_text(r"\section[Short]{A \emph{robust} result}\input more", encoding="utf-8")
    more = "\ufeff% λ\r\nCosts fall by 12.5 percent.\r\n" + r"\endinput\input{unreachable}"
    (tmp_path / "more.tex").write_bytes(more.encode())
    graph = _graph(("heading", "1 A robust result", 1, 60), ("body", "Costs fall by 12.5 percent.", 1, 90))
    graph.bookmarks = [dict(page=1, title="A robust result")]
    identity = graph.identity
    attach_source(graph, entry)
    e = graph.source_evidence
    assert e["status"] == "MEASURED"
    assert e["reachable_files"] == ["main.tex", "part.tex", "more.tex"]
    assert [edge["command"] for edge in e["edges"]] == ["include", "input"]
    assert e["identity"]["compilable_status"] == "unknown"
    assert e["file_hashes"]["more.tex"] == hashlib.sha256(more.encode()).hexdigest()
    assert graph.identity == identity and graph.route == "latex_pdf"
    assert graph.metadata["pdf_route"] == "native_pdf"
    assert e["bookmark_checks"][0]["status"] == "MEASURED"
    body = graph.objects[1]
    assert body.metadata["tex_source"]["file"] == "more.tex"
    assert more[slice(*body.source_char_span)] == body.raw_text
    assert e["matches"][1]["bbox"] == body.bbox
    assert graph.model_dump_json()


def test_repeated_include_cycle_escape_and_missing_are_not_silent(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (tmp_path / "private.tex").write_bytes(b"\xff")
    (root / "main.tex").write_text(
        r"\input{piece}\input{piece}\input{missing}\input{../private}\input{\dynamic}", encoding="utf-8")
    (root / "piece.tex").write_text(r"Repeated prose.\input{main}", encoding="utf-8")
    graph = _graph(("body", "Repeated prose.", 1, 90), ("body", "Repeated prose.", 2, 90))
    attach_source(graph, root)
    e = graph.source_evidence
    assert e["occurrences"] == ["main.tex", "piece.tex", "piece.tex"]
    assert len(e["diagnostics"]) == 5
    assert e["status"] == "EXTRACTION_FAILED"
    assert all(obj.source_char_span is None for obj in graph.objects)


def test_source_changes_revoke_old_spans_and_preserve_pdf(tmp_path):
    entry = tmp_path / "main.tex"
    entry.write_text(r"\section{Overview}The loss was 15 percent.", encoding="utf-8")
    graph = _graph(("heading", "1 Overview", 1, 50), ("body", "The loss was 15 percent.", 1, 95))
    attach_source(graph, entry)
    assert all(o.source_char_span for o in graph.objects)
    entry.write_text(r"\section{Overview}The loss was 51 percent.", encoding="utf-8")
    attach_source(graph, entry)
    assert graph.source_evidence["status"] == "EVIDENCE_CONFLICT"
    assert graph.source_evidence["identity"]["version_id"] != graph.identity.version_id
    assert all(o.source_char_span is None for o in graph.objects)
    assert "source_text_mismatch" in graph.objects[1].conflict_evidence
    assert graph.objects[1].raw_text == "The loss was 15 percent."
    entry.write_text(r"\section{Overview}The loss was 15 percent.", encoding="utf-8")
    attach_source(graph, entry)
    assert not graph.objects[1].conflict_evidence and not graph.objects[1].review_reason
    assert graph.metadata["pdf_route"] == "native_pdf"


@pytest.mark.parametrize("issue", ["bookmark_page_mismatch", "bookmark_title_contamination",
                                   "link_target_page_mismatch", "link_target_position_mismatch",
                                   "citation_key_mismatch", None])
def test_bookmark_and_link_evidence_is_checked_at_the_origin(tmp_path, issue):
    entry = tmp_path / "main.tex"
    entry.write_text(r"""\section{Results}\label{sec:r}
See Section~\ref{sec:r} and the baseline~\cite{work}.""", encoding="utf-8")
    graph = _graph(("heading", "1 Results", 1, 50), ("body", "See Section 1 and the baseline [2].", 2, 90))
    graph.bookmarks = [dict(page=2 if issue == "bookmark_page_mismatch" else 1,
                            title="Results + x" if issue == "bookmark_title_contamination" else "Results")]
    graph.links = [
        dict(page=2, bbox=[50, 94, 56, 100], dest="section.1", point_frame="pdf_bottom_left",
             point=[30, 520 if issue == "link_target_position_mismatch" else 752],
             target_page=2 if issue == "link_target_page_mismatch" else 1),
        dict(page=2, bbox=[220, 94, 226, 100], dest="cite.other" if issue == "citation_key_mismatch"
             else "cite.work"),
    ]
    attach_source(graph, entry)
    if issue:
        assert graph.source_evidence["status"] == "EVIDENCE_CONFLICT"
        assert any(issue in obj.conflict_evidence for obj in graph.objects)
    else:
        assert graph.source_evidence["status"] == "MEASURED"
        assert all(link["status"] == "MEASURED" for link in graph.source_evidence["link_checks"])
        assert graph.source_evidence["link_checks"][0]["target_object_id"] == "o0"


def test_mathematical_and_float_binding_mutations(tmp_path):
    entry = tmp_path / "main.tex"
    entry.write_text(r"""\begin{figure}\caption[Short]{Exact cost $\sqrt{x}$ for each pair.}\end{figure}
\begin{figure}\caption{The total cost of two batches.}\end{figure}""", encoding="utf-8")
    graph = _graph(("caption", "Figure 1. Exact cost x√ for each pair.", 1, 60),
                   ("caption", "Figure 2. The total cost of two batches.", 1, 160))
    attach_source(graph, entry)
    assert graph.source_evidence["status"] == "EVIDENCE_CONFLICT"
    assert any("radical" in s for s in graph.objects[0].conflict_evidence)
    assert graph.source_evidence["matches"][0]["math_check"]["raw_tokens"]
    swapped = _graph(("caption", "Figure 1. The total cost of two batches.", 1, 60),
                     ("caption", "Figure 2. Exact cost √x for each pair.", 1, 160))
    attach_source(swapped, entry)
    assert all("source_text_mismatch" in o.conflict_evidence for o in swapped.objects)


def test_missing_math_baseline_and_extra_pdf_content_prevent_version_merge(tmp_path):
    entry = tmp_path / "main.tex"
    entry.write_text(r"\[x^2=9\]", encoding="utf-8")
    graph = _graph(("equation", "x2=9", 1, 80))
    attach_source(graph, entry)
    assert graph.source_evidence["unverified_math"] == ["o0"]
    assert graph.measurements["source_alignment"].status == "EXTRACTION_FAILED"
    assert graph.objects[0].source_char_span is None
    entry.write_text("Shared statement.", encoding="utf-8")
    graph = _graph(("body", "Shared statement.", 1, 80), ("body", "Additional result.", 2, 60))
    attach_source(graph, entry)
    assert graph.source_evidence["unmatched_pdf"] == ["o1"]
    assert graph.source_evidence["version_alignment"] == "unverified"


def test_reordered_headings_cannot_pass_as_an_equal_bag_of_words(tmp_path):
    entry = tmp_path / "main.tex"
    entry.write_text(r"\section{Conclusions}\section{Method}The method uses two controls.", encoding="utf-8")
    graph = _graph(("heading", "1 Method", 1, 50), ("body", "The method uses two controls.", 1, 70),
                   ("heading", "2 Conclusions", 2, 50))
    attach_source(graph, entry)
    assert graph.source_evidence["status"] == "EVIDENCE_CONFLICT"
    assert "heading_order_mismatch" in graph.objects[0].conflict_evidence


def test_native_pdf_and_reachable_source_end_to_end(tmp_path):
    fitz = pytest.importorskip("pymupdf")
    from paperstudio.docgraph import extract_document

    pdf = tmp_path / "submission.pdf"
    with fitz.open() as doc:
        page = doc.new_page()
        page.insert_text((72, 105), "Our randomized protocol uses two controls.", fontsize=11)
        page.insert_text((72, 74), "1 Results", fontsize=15)
        doc.set_toc([[1, "Results", 1]])
        doc.save(pdf)
    entry = tmp_path / "main.tex"
    entry.write_text(r"\begin{document}\section{Results}\input{findings}\end{document}", encoding="utf-8")
    (tmp_path / "findings.tex").write_text("Our randomized protocol uses two controls.", encoding="utf-8")
    graph = extract_document(pdf, tex_path=entry)
    assert graph.route == "latex_pdf"
    assert graph.source_evidence["status"] == "MEASURED"
    heading, body = graph.objects
    assert body.metadata["source"] == "native"
    assert body.metadata["tex_source"]["file"] == "findings.tex"
    assert graph.source_evidence["bookmark_checks"][0]["status"] == "MEASURED"
    assert heading.bbox[1] < body.bbox[1] and heading.source_char_span is not None
