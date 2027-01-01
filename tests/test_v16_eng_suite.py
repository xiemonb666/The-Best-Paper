"""Cross-module checks on new synthetic manuscripts. No external assets or network."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from fastapi.testclient import TestClient
from pypdf import PdfWriter
import pytest
from typer.testing import CliRunner

from paperstudio import cli
from paperstudio.evaluation.public_regression_adapter import _metric_request, run_venue_cases_adapter
from paperstudio.guard import compare_edit
from paperstudio.ingest import open_tex_bundle
from paperstudio.providers import Budget, BudgetExceeded, OpenAICompatProvider, ProviderError
from paperstudio.release.anonymity import ExportLeak, scan_export_bytes
from paperstudio.server.app import create_app
from paperstudio.service import PaperStudioService


def test_assertion_preservation_and_mutation():
    premise = "Note that the claim requires mutually independent observations."
    disclosure = "We note that validation and training records overlap."
    rankings = "Elm beats Fir on Ice. Fir beats Elm on Sand."
    count = "A search uses at most $3^k$ probes."
    witness = "For each $s$ there exists a witness $z$ with $z=s$."
    quantity = "The efficiency is $p/(q+p)$."
    edits = [
        (premise, "The claim requires mutually independent observations.", "PRESERVED"),
        (premise, "", "DROPPED_CONDITION"),
        (premise, premise.replace("mutually", "pairwise"), "CHANGED_CONDITION"),
        (disclosure, "Training records overlap the validation records.", "PRESERVED"),
        (disclosure, "", "DROPPED_DISCLOSURE"),
        (disclosure, "Training records do not overlap the validation records.", "POLARITY"),
        (rankings, "Fir beats Elm on Sand. Elm beats Fir on Ice.", "PRESERVED"),
        (rankings, "Fir beats Elm on Ice. Elm beats Fir on Sand.", "WRONG_BINDING"),
        (count, r"A search uses $\leq 3^k$ probes.", "PRESERVED"),
        (count, "A search uses $< 3^k$ probes.", "STRICTER_BOUND"),
        (count, count.replace("3^k", "3^k-2"), "STRICTER_BOUND"),
        (witness, "Each $s$ admits a witness $z$ satisfying $z=s$.", "PRESERVED"),
        (witness, "There exists a witness $z$ such that for each $s$ we have $z=s$.", "QUANTIFIER_ORDER"),
        (quantity, quantity.replace("q+p", "p+q"), "PRESERVED"),
        (quantity, quantity.replace("p/", "q/"), "CHANGED_QUANTITY"),
    ]
    for i, (before, after, reason) in enumerate(edits):
        anchor = f"claim-{i}"
        assert compare_edit(anchor, before, after) == {
            "status": "PASS" if reason == "PRESERVED" else "BLOCK",
            "reason": reason, "at": anchor, "facts": {},
        }, (before, after)


def test_tex_import_does_not_silently_choose_a_different_file():
    ref = "text/Delta.tex"
    chapter = r"Tall grass. \begin{equation}z=4\end{equation}"
    for files, status, reason in [
        (None, "PASS", "PARSED"),
        ({ref: chapter}, "PASS", "PARSED"),
        ({ref.lower(): chapter}, "HOLD", "CASE_MISMATCH"),
        ({}, "HOLD", "MISSING_TARGET"),
        ({ref.lower(): chapter, ref.upper(): chapter}, "BLOCK", "AMBIGUOUS_PATH"),
    ]:
        body = chapter if files is None else rf"\input{{{ref}}}"
        source = r"\section{Lake} Mist drifts. " + body + r"\appendix Night falls. \[w=7\]"
        bundle = {"book.tex": source, **(files or {})}
        facts = {}
        if status == "PASS":
            facts = dict(main_words=4, main_displays=1, appendix_words=2, appendix_displays=1,
                         used_files=sorted(bundle))
        elif reason == "CASE_MISMATCH":
            facts = {"unique_candidate": ref.lower()}
        assert open_tex_bundle("book.tex", bundle) == {
            "status": status, "reason": reason, "at": "book.tex" if status == "PASS" else ref, "facts": facts,
        }


def _pdf(title):
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=200)
    writer.add_metadata({"/Title": title})
    data = BytesIO()
    writer.write(data)
    return data.getvalue()


def _archive(name, data):
    result = BytesIO()
    with ZipFile(result, "w") as z:
        z.writestr(name, data)
    return result.getvalue()


def test_nested_export_preserves_the_full_locator():
    marker = "W:" + r"\research\draft.tex"
    clean, leak = _pdf("Spectra"), _pdf(marker)
    for name, data, status, reason, locator in [
        ("plot.tex", rb"$h:" + rb"\mathbb{R}\to S$", "PASS", "CLEAN", ""),
        ("diag.tex", rb"$\{t:" + rb"\eta(t)<2\}$", "PASS", "CLEAN", ""),
        ("review.tex", ("\\verb|" + marker + "|").encode(), "BLOCK", "LOCAL_PATH", ""),
        ("wide.tex", ("W:" + "\\实验\\稿.tex").encode("gbk"), "BLOCK", "LOCAL_PATH", ""),
        ("figure.pdf", clean, "PASS", "CLEAN", ""),
        ("figure.pdf", leak, "BLOCK", "LOCAL_PATH", "#Title"),
        ("figs.zip", _archive("sub.zip", _archive("a.pdf", clean)), "PASS", "CLEAN", ""),
        ("figs.zip", _archive("sub.zip", _archive("a.pdf", leak)), "BLOCK", "LOCAL_PATH", "!sub.zip!a.pdf#Title"),
        ("figs.zip", _archive("sub.zip", b"broken"), "HOLD", "UNREADABLE", "!sub.zip"),
    ]:
        assert scan_export_bytes(name, data) == {
            "status": status, "reason": reason, "at": name + locator, "facts": {},
        }


def test_two_dozen_exact_matches_and_conflicts_in_one_registry(tmp_path):
    rows, requests, expected = [], [], []
    for group in ("Cloud", "Cloud Science", "Cloud Science and Art"):
        for year in (2038, 2039):
            for kind in ("brief", "review"):
                key = f"row-{len(rows)}"
                rows.append(dict(key=key, venue=group, year=year, track="research", article_type=kind, phase="draft"))
                for query, match in [({"name": f"{group}{year} {kind}"}, key),
                                     ({"key": key, "year": year + 1}, None)]:
                    rid = str(len(requests))
                    requests.append(dict(id=rid, query=query))
                    expected.append(dict(id=rid, status="RESOLVED" if match else "REVIEW", key=match))
    batch = tmp_path / "venues.json"
    batch.write_text(json.dumps({"registry": rows[::-1], "queries": requests}), encoding="utf-8")
    assert run_venue_cases_adapter(batch, tmp_path / "routes.json") == expected


def test_metric_presentation_is_stable_under_key_sorting_and_explicit_order():
    fields = {"yield_rate": [0.9], "visits": [0], "cost": [None], "coverage_pct": [10]}
    payload = {"current": {"test": fields}}
    expected = ["cost", "visits", "coverage_pct", "yield_rate"]
    assert _metric_request(payload)["metric_order"] == expected
    assert _metric_request(json.loads(json.dumps(payload, sort_keys=True)))["metric_order"] == expected
    explicit = dict(payload, metric_order=list(fields))
    assert _metric_request(explicit) == explicit


def test_scanner_enforces_pdf_readability_before_publication(tmp_path, monkeypatch):
    from paperstudio.models import ValidationReport
    from paperstudio.patch import apply_patches, export

    source = tmp_path / "paper.tex"
    source.write_bytes(rb"\begin{document}An observation.\end{document}")
    service = PaperStudioService()
    project = service.open_project(source)
    state = service.get_state(project.id)
    originals = service._originals(state)
    patch = apply_patches(state, originals)
    target = tmp_path / "export"
    data = _pdf("Sample")

    def compile_pdf(tree, entry, *, out_pdf):
        out_pdf.parent.mkdir(exist_ok=True)
        out_pdf.write_bytes(data)
        return "compiled", ""

    monkeypatch.setattr(export, "_compile", compile_pdf)

    def publish():
        return export.export_files(state, originals, patch, target, validation=ValidationReport(), compile_tex=True)

    data = data[:-20]
    with pytest.raises(ExportLeak):
        publish()
    assert not target.exists()
    data = _pdf("New result")
    result = publish()
    assert result.success and result.compiled_pdf_sha256 == sha256(data).hexdigest()
    assert Path(result.compiled_pdf_path).read_bytes() == data
    assert not (target / "reverse.json").exists()
    assert not (target / "changes.diff").exists()
    private = tmp_path / "audit"
    audit = export.export_files(state, originals, patch, private, validation=ValidationReport(),
                                compile_tex=True, export_mode="private_audit")
    assert audit.success and export.restore_export(private, tmp_path / "recovered") == originals


def test_cross_client_sufficiency_and_ledger(tmp_path):
    source = tmp_path / "study.tex"
    source.write_bytes(rb"""\begin{document}
Assume % Hidden sentence.
independent observations with finite variance.

TODO: verify the claimed bound before submission.
\iffalse\begin{proof}This is disabled.\end{proof}\fi
\end{document}""")
    service = PaperStudioService()
    project = service.open_project(source)
    report = service.research_analysis(project.id)
    assert report["execution_source"] == "offline_rules_only"
    assert report["five_pass_audit"]["reason"] == "MISSING_LEDGER"
    assert any("Assume independent observations" in a["statement"] for a in report["science_track"]["assumptions"])
    route = f"/api/projects/{project.id}"
    with TestClient(create_app(service, workspace_root=tmp_path / "projects")) as client:
        assert client.get(route + "/research-analysis").json()["five_pass_audit"] == report["five_pass_audit"]
        response = client.post(route + "/analyze/stream", json={"provider": "offline"})
        events = [json.loads(line.removeprefix("data: ")) for line in response.iter_lines() if line]
        assert [e["event"] for e in events if e["event"] != "progress"] == ["halted_stop_gate"]
    diagnosis = CliRunner().invoke(cli.app, ["diagnose", project.project_dir, "--harnesses", "13", "--json"])
    assert diagnosis.exit_code == 0, diagnosis.output
    assert json.loads(diagnosis.stdout)["pipeline_trace"]["workflow_stage"] == "diagnose_only"
    run = CliRunner().invoke(cli.app, ["analyze", project.project_dir, "--json"])
    assert run.exit_code == 1, run.output
    assert json.loads(run.stdout)["execution_status"] == "halted_stop_gate"
    assert service.get_state(project.id).model_runs == []
    service.sync_external_source(project.id, {source.name: b"Updated observations."})
    old = {"manuscript_sha256": report["manuscript_sha256"]}
    audit = service.research_analysis(project.id, ledger=old)["five_pass_audit"]
    assert not audit["passed"] and audit["reason"] == "STALE_MANUSCRIPT"


def test_rejections_and_truncated_calls_are_distinct_across_reopen(tmp_path, monkeypatch):
    import httpx
    from pydantic import BaseModel

    class Response(BaseModel):
        value: int

    async def limited(*args, **kwargs):
        return httpx.Response(200, json={
            "choices": [{"finish_reason": "length", "message": {"content": '{"value":1}'}}],
            "usage": {"prompt_tokens": 19, "completion_tokens": 7},
        })

    monkeypatch.setattr(httpx.AsyncClient, "send", limited)
    source = tmp_path / "study.md"
    source.write_bytes(b"Results from the survey.")
    service = PaperStudioService()
    project = service.open_project(source)
    provider = OpenAICompatProvider("research", api_key="synthetic")
    ledger = service.provider_gateway(project.id, budget=Budget(max_requests=1))
    ledger.set_consent(provider, True)
    args = dict(task="read", prompt="Compare.", schema=Response)
    with pytest.raises(ProviderError, match="TRUNCATED_LENGTH"):
        ledger.run(provider, **args)
    with pytest.raises(BudgetExceeded, match="request_limit"):
        ledger.run(provider, **args)
    reopened = PaperStudioService()
    reopened.load_project(project.project_dir)
    failed, denied = reopened.get_state(project.id).model_runs
    assert (failed.status, failed.error, failed.usage["metered_tokens"]) == ("failed", "TRUNCATED_LENGTH", 26)
    assert denied.status == "rejected_before_dispatch" and denied.usage["reserved_tokens"] == 0
