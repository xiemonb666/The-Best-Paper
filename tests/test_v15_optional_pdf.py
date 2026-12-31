"""Exercise the base installation even when all native PDF extras are installed."""

import json
import sys
from types import SimpleNamespace

import pytest
from pypdf import PdfWriter

from paperstudio.docgraph import blind_adapter, extract_document, scanned_ocr
from paperstudio.forensics.coverage import audit_pdf_forensics
from paperstudio.forensics.equations import grade_pdf_equations
from paperstudio.forensics.manifest import build_source_manifest
from paperstudio.ingest import ingest
from paperstudio.ingest.optional_pdf import (
    OptionalPDFError, require_cv2, require_numpy, require_pymupdf,
)
from paperstudio.layout.geometry import audit_embedded_pdf_layout
from paperstudio.layout.reading_order import audit_pdf_reading_order
from paperstudio.manuscript.inventory import build_pdf_page_inventory
from paperstudio.manuscript.mode_b import stitch_preserved_appendix_pdf
from paperstudio.release.evidence import anonymity_evidence
from paperstudio.venue.anonymity import audit_double_blind_anonymity, pdf_ghost_text_leaks
from paperstudio.venue.page_budget import measure_compiled_page_budget
from paperstudio.venue.typography import audit_pdf_typography

HINT = "Install optional PDF support with: pip install 'paperstudio[pdf]'"


@pytest.fixture
def base_install(monkeypatch, tmp_path):
    for name in ("pymupdf", "fitz", "numpy", "cv2"):
        monkeypatch.setitem(sys.modules, name, None)
    pdf = tmp_path / "blind" / "generated.pdf"
    pdf.parent.mkdir()
    writer = PdfWriter()
    writer.add_blank_page(width=108, height=144)
    with pdf.open("wb") as stream:
        writer.write(stream)
    return pdf


@pytest.mark.parametrize("operation", [
    audit_pdf_forensics, grade_pdf_equations, build_source_manifest,
    audit_embedded_pdf_layout, audit_pdf_reading_order, build_pdf_page_inventory,
    measure_compiled_page_budget, pdf_ghost_text_leaks, extract_document,
    lambda p: audit_pdf_typography(pdf_path=p),
    lambda p: audit_double_blind_anonymity(supplement_pdf_paths=[p]),
    lambda p: anonymity_evidence(p.read_bytes(), supplements={}, author_names=[]),
    lambda p: stitch_preserved_appendix_pdf(p, p, p.with_name("out.pdf"), 1),
    lambda p: blind_adapter.predict_pdf(p.read_bytes()),
])
def test_renderer_required(base_install, operation):
    original = base_install.read_bytes()
    with pytest.raises(RuntimeError) as caught:
        operation(base_install)
    assert str(caught.value) == HINT
    assert base_install.read_bytes() == original
    assert not base_install.with_name("out.pdf").exists()


def test_fallbacks_keep_their_limits_visible(base_install):
    result = ingest(base_install)
    assert any("pypdf text-only fallback" in warning for warning in result.warnings)
    assert not result.nodes
    assert not audit_double_blind_anonymity(source_texts={"a.tex": "Title"}).pdf_metadata_checked
    assert audit_pdf_typography(compile_log="No errors").median_body_font_pt is None
    assert measure_compiled_page_budget(base_install.with_name("missing.pdf")).status == "UNKNOWN"


def test_blind_batch_records_abstention(base_install, tmp_path):
    answers, evidence = tmp_path / "answers.json", tmp_path / "audit.json"
    blind_adapter.run(base_install.parent, answers, evidence)
    record = json.loads(evidence.read_text(encoding="utf-8"))[base_install.name]
    fields = json.loads(answers.read_text(encoding="utf-8"))[base_install.name]
    assert record["status"] == "EXTRACTION_FAILED" and record["reason"] == HINT
    assert fields and fields == dict.fromkeys(record["abstentions"])


@pytest.mark.parametrize(("name", "load"), [("numpy", require_numpy), ("cv2", require_cv2)])
def test_image_backend_missing_independently(monkeypatch, name, load):
    monkeypatch.setitem(sys.modules, name, None)
    with pytest.raises(OptionalPDFError) as caught:
        load()
    assert str(caught.value) == HINT
    assert isinstance(caught.value.__cause__, ImportError)


def test_missing_opencv_preserves_native_text_and_marks_panels_unknown(monkeypatch):
    pdf = pytest.importorskip("pymupdf")
    with pdf.open() as doc:
        page = doc.new_page()
        page.insert_text((72, 200), "Unaffected native paragraph.")
        data = doc.tobytes()
    monkeypatch.setitem(sys.modules, "cv2", None)
    graph = extract_document(data, panels=True)
    assert any("Unaffected native paragraph." in obj.raw_text for obj in graph.objects)
    assert graph.pages[0]["panels"] is None
    assert any(HINT in message for message in graph.diagnostics)


def test_legacy_renderer_must_have_a_pdf_api(monkeypatch):
    monkeypatch.setitem(sys.modules, "pymupdf", None)
    monkeypatch.setitem(sys.modules, "fitz", SimpleNamespace())
    with pytest.raises(OptionalPDFError):
        require_pymupdf()
    legacy = SimpleNamespace(open=lambda: None)
    monkeypatch.setitem(sys.modules, "fitz", legacy)
    assert require_pymupdf() is legacy


def test_missing_numpy_preserves_ocr_unavailable_status(monkeypatch):
    monkeypatch.setitem(sys.modules, "numpy", None)
    monkeypatch.setattr(scanned_ocr, "_engine", lambda: ("synthetic", None))
    monkeypatch.setattr(scanned_ocr, "_image_boxes", lambda *_: [(0, 0, 100, 100)])
    page = SimpleNamespace(rotation=0, get_image_info=lambda: [{}], get_text=lambda _: [])
    result = scanned_ocr.scan_page(page)
    assert result["status"] == "unavailable"
    assert result["regions"][0]["reason"] == HINT
    assert result["lines"] == []
