"""Synthetic paths and PDFs only. Check privacy before and after certification."""

import json
from hashlib import sha256

import pytest
from pypdf import PdfWriter

from paperstudio.release import (
    EvidenceManifest,
    ExportLeak,
    GateEvidence,
    ReleaseEvaluator,
    deliver_release_bundle,
    issue_release_certificate,
    source_snapshot_sha256,
    verify_certificate_against_artifact,
    verify_export_tree,
)
from paperstudio.release.evidence import canonical_json
from paperstudio.venue.page_budget import CompiledPageRegion, PageBudgetReport, measure_compiled_page_budget
from paperstudio.venue.registry import resolve_venue_policy


def _certificate(files, gate, pdf=None):
    manifest = EvidenceManifest(
        target_artifact_sha256=gate.artifact_sha256,
        source_snapshot_sha256=source_snapshot_sha256(files),
        gates={gate.gate_id: gate},
    )
    decision = ReleaseEvaluator().evaluate(manifest, final_pdf_bytes=pdf)
    return issue_release_certificate(manifest, decision)


def test_missing_report_is_portable(tmp_path):
    missing = measure_compiled_page_budget(tmp_path / "synthetic-owner.pdf")
    assert missing.status == "UNKNOWN" and "not found" in missing.failure_reasons[0]
    assert not missing.pdf_path and "synthetic-owner" not in missing.model_dump_json()
    gate = GateEvidence.from_page_budget_report(missing, artifact_sha256="1" * 64)
    assert gate.status == "STALE" and "synthetic-owner" not in gate.model_dump_json()


def test_empty_pdf_does_not_store_the_input_path(tmp_path):
    pytest.importorskip("pymupdf")
    path = tmp_path / "synthetic-owner.pdf"
    PdfWriter().write(path)
    report = measure_compiled_page_budget(path)
    assert report.status == "FAIL" and "0 pages" in report.failure_reasons[0]
    assert not report.pdf_path and "synthetic-owner" not in report.model_dump_json()
    assert report.pdf_sha256 == sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize("location", [
    "Z:" + r"\Users\synthetic-owner\local doc.pdf",
    "\\\\" + r"synthetic-owner\share\paper.pdf",
    "/" + "home/synthetic-owner/paper.pdf",
    "file://" + "/" + "tmp/synthetic-owner/paper.pdf",
    "relative/synthetic-owner.pdf",
])
def test_legacy_fields_and_duplicated_failures_are_sanitized_before_digest(location):
    report = PageBudgetReport(
        pdf_path=location,
        pdf_sha256="a" * 64,
        status="FAIL",
        failure_reasons=[f"Cannot read {location}", "Overflow on page nine."],
        warnings=[f"Input was {location}"],
    )
    gate = GateEvidence.from_page_budget_report(report, artifact_sha256=report.pdf_sha256)
    assert report.pdf_path == location and location in report.failure_reasons[0]
    assert gate.status == "FAIL" and "synthetic-owner" not in gate.model_dump_json()
    assert gate.failure_reasons[1] == "Overflow on page nine."
    evidence = gate.model_dump(mode="json")["measurements"]
    payload = evidence["page_budget_report"]
    assert "pdf_path" not in payload
    assert tuple(payload["failure_reasons"]) == gate.failure_reasons
    assert sha256(canonical_json(payload)).hexdigest() == evidence["report_digest"]
    assert GateEvidence.model_validate_json(gate.model_dump_json()) == gate


def test_withheld_figure_preview_cannot_silently_pass_or_override_stale_status():
    region = CompiledPageRegion(
        page=1, column="full", bbox_pt=[0, 0, 50, 50], counted=True,
        region_kind="MAIN_PROSE", area_sq_pt=2500, column_inches=1,
        text_preview="Figure 1. File /" + "tmp/synthetic-owner/plot.pdf",
    )
    report = PageBudgetReport(status="PASS", pdf_sha256="b" * 64, regions=[region])
    gate = GateEvidence.from_page_budget_report(report, artifact_sha256=report.pdf_sha256)
    assert gate.status == "UNKNOWN" and "synthetic-owner" not in gate.model_dump_json()
    stale = GateEvidence.from_page_budget_report(report, artifact_sha256="c" * 64)
    assert stale.status == "STALE" and stale.artifact_sha256 == report.pdf_sha256


def test_relocated_pdf_and_export_manifest_replay_without_local_paths(tmp_path):
    fitz = pytest.importorskip("pymupdf")
    with fitz.open() as doc:
        doc.new_page().insert_text((70, 140), "One controlled measurement.")
        data = doc.tobytes()
    digest = sha256(data).hexdigest()
    gates = []
    for name in ("synthetic-owner", "synthetic-machine"):
        path = tmp_path / name / (name + ".pdf")
        path.parent.mkdir()
        path.write_bytes(data)
        report = measure_compiled_page_budget(path, resolve_venue_policy("icml_2026_initial"))
        assert not report.pdf_path and name not in report.model_dump_json()
        gates.append(GateEvidence.from_page_budget_report(report, artifact_sha256=digest))
    assert gates[0].measurements == gates[1].measurements
    assert gates[0].status == "PASS"
    assert gates[0].measurements["page_budget_report"]["regions"][0]["text_preview"] == (
        "One controlled measurement."
    )
    files = {"main.tex": "One controlled measurement."}
    cert = _certificate(files, gates[0], data)
    assert cert.gate_statuses["G7"] == "PASS"
    out = deliver_release_bundle(tmp_path / "out", cert, data, files)
    receipt = verify_export_tree(out)
    assert receipt["export_mode"] == "anonymous"
    assert receipt["files"]["final.pdf"] == digest
    assert (out / "final.pdf").read_bytes() == data
    stored = (out / "RELEASE_CERTIFICATE.json").read_bytes()
    assert stored == canonical_json(cert.model_dump(mode="json"))
    assert b"synthetic-owner" not in stored
    assert verify_certificate_against_artifact(json.loads(stored), data, source_snapshot_sha256(files))


def test_certified_legacy_leak_blocks_publication_without_rewriting(tmp_path):
    files = {"main.tex": "Reviewed text."}
    digest = source_snapshot_sha256(files)
    gate = GateEvidence(
        gate_id="G7", status="FAIL", artifact_sha256=digest,
        measurements={"page_budget_report": {"pdf_path": "/" + "home/synthetic-owner/paper.pdf"}},
    )
    cert = _certificate(files, gate)
    dest = tmp_path / "bundle"
    dest.mkdir()
    with pytest.raises(ExportLeak) as exc:
        deliver_release_bundle(dest, cert, None, files)
    assert "synthetic-owner" not in str(exc.value)
    assert dest.is_dir() and not list(dest.iterdir())
    assert not list(tmp_path.glob(".release-*"))
    with pytest.raises(ValueError, match="export mode"):
        deliver_release_bundle(dest, cert, None, files, export_mode="unrecognized")
    deliver_release_bundle(dest, cert, None, files, export_mode="private_audit")
    assert verify_export_tree(dest)["export_mode"] == "private_audit"
    assert (dest / "RELEASE_CERTIFICATE.json").read_bytes() == canonical_json(cert.model_dump(mode="json"))
