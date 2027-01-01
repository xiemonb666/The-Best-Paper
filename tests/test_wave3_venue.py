"""Venue audits use only the selected PDF or a verified project object."""

from hashlib import sha256
import json

import pytest
from typer.testing import CliRunner

from paperstudio.cli import app
from paperstudio.ingest.optional_pdf import OptionalPDFError, require_pymupdf
from paperstudio.manuscript.venue_audit import (
    V11AuditRequest,
    _snapshot_digest,
    audit_project_venue,
    read_current_venue_audit,
)
from paperstudio.models import PatchOp, Proposal
from paperstudio.service import PaperStudioService


def _invoke(*args, code=0):
    result = CliRunner().invoke(app, [str(arg) for arg in args], color=False)
    assert result.exit_code == code, (result.output, result.exception)
    return result.output


def _pdf(pages):
    try:
        fitz = require_pymupdf()
    except OptionalPDFError as exc:
        pytest.skip(str(exc))
    with fitz.open() as doc:
        for index in range(pages):
            doc.new_page().insert_text((80, 120), f"Page {index + 1} describes the observed change in response.")
        return doc.tobytes()


@pytest.fixture
def project(tmp_path):
    source = tmp_path / "draft.tex"
    source.write_bytes(b"\\documentclass{article}\n\\begin{document}\nAn observation.\n\\end{document}\n")
    companion = tmp_path / "original.pdf"
    companion.write_bytes(_pdf(2))
    digest = sha256(companion.read_bytes()).hexdigest()
    root = source.with_suffix(".paperproject")
    _invoke("open", source, "--pdf", companion, "--json")
    companion.unlink()
    service = PaperStudioService()
    pid = service.load_project(root).id
    return root, service, pid, digest


def _check_pdf(snapshot, origin, digest, pages):
    assert snapshot["pdf_origin"] == origin
    assert snapshot["pdf_sha256"] == snapshot["page_budget"]["pdf_sha256"] == digest
    assert snapshot["page_budget"]["total_pages"] == pages


def test_venue_uses_stored_companion_and_revalidates_saved_audit(project):
    root, service, pid, digest = project
    snapshot = json.loads(_invoke("venue", root, "--json"))
    _check_pdf(snapshot, "external_unverified", digest, 2)
    assert read_current_venue_audit(service, service.get_state(pid)) == snapshot
    summary = _invoke("v11-audit", root, "--no-save-snapshot")
    assert "pdf_origin=external_unverified" in summary and "pages=2" in summary

    # Even an internally consistent file cannot reuse a different PDF's page budget.
    snapshot["page_budget"]["pdf_sha256"] = "0" * 64
    snapshot["snapshot_sha256"] = _snapshot_digest(snapshot)
    (root / "artifacts/v11/v11_snapshot.json").write_text(json.dumps(snapshot), encoding="utf-8")
    assert read_current_venue_audit(service, service.get_state(pid)) is None

    # The flat alias may change independently of the imported object.
    (root / "artifacts/pdf/original.pdf").write_bytes(_pdf(1))
    _check_pdf(audit_project_venue(service, pid, V11AuditRequest()), "external_unverified", digest, 2)
    service._store(pid)._object_path(digest).write_bytes(_pdf(3))
    assert read_current_venue_audit(service, service.get_state(pid)) is None
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        audit_project_venue(service, pid, V11AuditRequest())


@pytest.mark.parametrize("mode", ["accepted", "preview"])
def test_venue_pdf_precedence_and_stale_revision(project, tmp_path, monkeypatch, mode):
    root, service, pid, original = project
    rendered = _pdf(3)

    def compile_pdf(files, paths, entrypoint, dest, **kwargs):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(rendered)
        return "compiled", ""

    monkeypatch.setattr("paperstudio.service.compile_latex_to_pdf", compile_pdf)
    state, status, log = service.compile_preview_pdf(pid, mode=mode)
    assert status == "compiled", log
    snapshot = json.loads(_invoke("venue", root, "--json"))
    if mode == "accepted":
        _check_pdf(snapshot, "accepted", sha256(rendered).hexdigest(), 3)
    else:
        _check_pdf(snapshot, "external_unverified", original, 2)
    assert read_current_venue_audit(service, state) == snapshot

    override = tmp_path / "override.pdf"
    override.write_bytes(_pdf(1))
    explicit = json.loads(_invoke("venue", root, "--pdf", override, "--json"))
    _check_pdf(explicit, "external_unverified", sha256(override.read_bytes()).hexdigest(), 1)
    assert read_current_venue_audit(service, state) is None
    assert service.get_state(pid).companion_pdf_sha256 == original

    if mode == "accepted":
        node = next(n for n in state.nodes if n.type == "paragraph")
        changed = service.add_proposals(pid, [Proposal(id="edit", status="accept", suggested_ops=[
            PatchOp(op="replace", anchor=node.anchor, new_text="A revised observation."),
        ])])
        assert changed.revised_pdf_stale
        _check_pdf(json.loads(_invoke("venue", root, "--json")), "external_unverified", original, 2)
    cached = root / "artifacts/pdf/revised.pdf"
    assert "No current accepted PDF" in _invoke("venue", root, "--pdf", cached, code=1)
