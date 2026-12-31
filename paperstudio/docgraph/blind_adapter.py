"""Read assignment diagrams and probability questions from an isolated PDF directory.

The input boundary is a directory of PDF files only. No generator, answer file,
reference corpus, or network access participates in extraction.
"""

from __future__ import annotations

import argparse
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import re

from paperstudio.ingest.optional_pdf import require_pymupdf

from . import extract_document
from .models import PIPELINE_VERSION
from .numeric_labels import read_endpoint
from .objectives import compare_losses, evaluate_objective
from .semantics import ParseError, detached_instruction, failure, read_objective, read_rule

_FIELDS = (
    "page_count sections caption joined_word footer_code_in_body targets_a targets_b "
    "lower_loss loss_a loss_b accept_rule accept_probability"
).split()


def _panel_name(lines, box):
    """Bind (a), (b), ... spatially, even when panels are reordered."""
    left, top, right, _ = box
    width = right - left
    candidates = []
    for line in lines:
        for word in line.get("words") or [line]:
            match = re.fullmatch(r"\(([a-z])\)", word["text"].strip(), re.I)
            if match:
                x, y, *_ = word["bbox"]
                if left - width < x < right and 0 < top - y < width:
                    candidates.append((top - y, match[1].lower(), word["bbox"]))
    if candidates:
        _, label, bbox = min(candidates)
        return {"label": label, "bbox": bbox}
    return None


def _read_rows(page, panel, objective, coverage, body):
    edges = panel["edges"]
    if not edges or panel["conflict"]:
        return {"reason": "unresolved geometry"}
    width = panel["bbox"][2] - panel["bbox"][0]
    spacing = min((b[0][1] - a[0][1] for a, b in zip(edges, edges[1:])), default=width)
    rows = []
    for a, b in edges:
        rows.append({"input": read_endpoint(page, a, -1, width, spacing),
                     "target": read_endpoint(page, b, 1, width, spacing)})
    if any(r[k]["value"] is None for r in rows for k in ("input", "target")):
        return {"rows": rows, "reason": "missing or ambiguous endpoint label"}
    pairs = [(Fraction(r["input"]["value"]), Fraction(r["target"]["value"])) for r in rows]
    if any(t.denominator != 1 for _, t in pairs):
        return {"rows": rows, "reason": "non-integer targets do not fit output schema"}
    result = {"rows": rows, "targets": [int(t) for _, t in pairs]}
    result.update(coverage)
    if objective is not None:
        try:
            result.update(evaluate_objective(objective, pairs))
        except ParseError as exc:
            start, stop = coverage["source_span"]
            result.update(failure(body, start, stop, exc, offset=start))
    return result


def predict_pdf(data: bytes):
    pymupdf = require_pymupdf()

    graph = extract_document(data, panels=True)
    if sha256(data).hexdigest() != graph.identity.artifact_sha256:
        raise ValueError("PDF and extraction provenance disagree")
    fields = dict.fromkeys(_FIELDS)
    fields["page_count"] = len(graph.pages)
    excluded = {o.object_id for o in (*graph.objects, *graph.discards)
                if o.metadata.get("data_only") or o.metadata.get("inference_frozen")}
    usable = [o for o in graph.objects if o.object_id not in excluded]
    fields["sections"] = [o.metadata["title"] for o in usable if o.role == "heading"] or None
    captions = [o for o in usable if o.role == "caption" and o.metadata["kind"] == "figure"]
    if len(captions) == 1:
        fields["caption"] = " ".join(captions[0].raw_text.split())
    if len(graph.joined_words) == 1:
        fields["joined_word"] = graph.joined_words[0]["word"]
    body = " ".join(graph.metadata["body_text"].split())
    codes = set()
    for page in graph.pages:
        for line in page["lines"]:
            if line["object_id"] in excluded:
                continue
            codes.update(re.findall(r"\b(?:footnote|footer) code\s*[:#]?\s*(\d+)", line["text"], re.I))
    if codes and body:
        fields["footer_code_in_body"] = any(re.search(rf"\b{code}\b", body) for code in codes)
    objects = [*graph.objects, *graph.discards]
    blockers = [r for r in graph.pending_review if "body_text" in r["frozen_fields"]]
    if blockers:
        reason = "unresolved manuscript region"
        rule = dict(status="FROZEN", reason=reason, abstention_reason=reason,
                    blocked_by=[r["review_id"] for r in blockers], execution_trace=[])
        objective, coverage = None, dict(rule)
        for key in ("sections", "joined_word", "footer_code_in_body"):
            fields[key] = None
    else:
        rule = detached_instruction(objects) or read_rule(body, document=True)
        objective, coverage = read_objective(body, document=True)
        if detached := detached_instruction(objects, objective=True):
            objective, coverage = None, detached
    fields.update(accept_rule=rule.get("rule"), accept_probability=rule.get("probability"))
    panels, by_label, conflicts = [], {}, []
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        for index, page in enumerate(doc):
            for observation in graph.pages[index].get("panels") or []:
                panel = dict(observation)
                name = _panel_name([line for line in graph.pages[index]["lines"]
                                    if line["object_id"] not in excluded], panel["bbox"])
                panel.update(page=index + 1, name=name)
                panel["calculation"] = _read_rows(page, panel, objective, coverage, body)
                panels.append(panel)
                if not name:
                    conflicts.append("unresolved panel identifier")
                    continue
                key = name["label"]
                if key in by_label:
                    conflicts.append(f"duplicate panel {key}")
                    by_label[key] = {}
                else:
                    by_label[key] = panel["calculation"]
                if panel["conflict"]:
                    conflicts.append(f"vector and rendered geometry disagree for panel {key}")
    for key in ("a", "b"):
        result = by_label.get(key, {})
        for name in ("targets", "loss"):
            fields[f"{name}_{key}"] = result.get(name)
    if fields["loss_a"] is not None and fields["loss_b"] is not None:
        fields["lower_loss"] = compare_losses(fields["loss_a"], fields["loss_b"])
    if objective is not None:
        panel_traces = [dict(panel=key, steps=by_label.get(key, {}).get("execution_trace", []))
                        for key in ("a", "b")]
        if fields["lower_loss"] is None:
            failed = next((r for r in by_label.values() if r.get("reason")), {})
            reason = failed.get("reason", "missing or conflicting panel evidence")
            coverage = dict(coverage, status="EXTRACTION_FAILED", reason=reason, abstention_reason=reason)
            for key in ("consumed_span", "unparsed_residual", "unparsed_span"):
                if key in failed:
                    coverage[key] = failed[key]
        coverage["execution_trace"] = panel_traces
    abstentions = [k for k, v in fields.items() if v is None]
    return fields, {
        "artifact_sha256": graph.identity.artifact_sha256, "pipeline_version": PIPELINE_VERSION,
        "route": graph.route, "pages": graph.pages, "joined_words": graph.joined_words,
        "pending_review": graph.pending_review, "folio_recoveries": graph.metadata["folio_recoveries"],
        "untrusted_instructions": graph.metadata["untrusted_instructions"],
        "body_text": body, "footer_codes": sorted(codes), "panels": panels,
        "loss_comparison": {k: fields[k] for k in ("loss_a", "loss_b", "lower_loss")},
        "rule_evidence": rule, "objective_evidence": coverage, "abstentions": abstentions, "conflicts": conflicts,
        "diagnostics": graph.diagnostics,
        "status": "EVIDENCE_CONFLICT" if conflicts else "EXTRACTION_FAILED" if abstentions else "MEASURED",
    }


def run(blind: Path, predictions: Path, evidence: Path):
    if predictions.resolve() == evidence.resolve():
        raise ValueError("predictions and evidence require separate destinations")
    for path in (predictions, evidence):
        if path.resolve().is_relative_to(blind.resolve()) or path.suffix.lower() != ".json":
            raise ValueError("write only JSON outside the blind directory")
    answers, receipts = {}, {}
    for pdf in sorted(blind.glob("*.pdf")):
        if pdf.is_symlink() or not pdf.is_file() or pdf.resolve().parent != blind.resolve():
            raise ValueError("expected regular PDFs in the blind directory")
        data = pdf.read_bytes()
        fingerprint = sha256(data).hexdigest()
        try:
            answers[pdf.name], receipts[pdf.name] = predict_pdf(data)
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            answers[pdf.name] = dict.fromkeys(_FIELDS)
            receipts[pdf.name] = {"artifact_sha256": fingerprint, "abstentions": _FIELDS,
                                  "status": "EXTRACTION_FAILED", "reason": str(exc)}
    if not answers:
        raise ValueError("no PDFs found")
    for path, result in ((predictions, answers), (evidence, receipts)):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    return {"documents": len(answers), "abstentions": sum(len(r["abstentions"]) for r in receipts.values()),
            "conflicts": sum(len(r.get("conflicts", [])) for r in receipts.values())}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("blind", type=Path)
    parser.add_argument("predictions", type=Path)
    parser.add_argument("evidence", type=Path)
    print(json.dumps(run(**vars(parser.parse_args()))))
