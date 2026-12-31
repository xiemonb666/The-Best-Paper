"""Re-run the pinned day-one probes and compare PDF ingestion in isolated processes.

python -X utf8 -B scripts/verify_wp_a.py --kit KIT --snapshot SNAPSHOT
    --hogsgaard PDF --output .counterpoint/wp_a/wp_a_verification_receipt.json

Use --inputs DIR to relocate the original snapshot files to one directory.
--delivery optionally supplies the original delivery or source ZIP for v4_probe.
No TeX or bundle code runs. The export, git baseline and reference are distinct.
"""

from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PureWindowsPath
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
BASELINE = "529011b1457c767193d1f067eef6d75346fccc44"
PROBES = {
    "v4": "2a7d922386d4128836313bc3a087f8d83568ab844fbb8bc5cc38c5a924cee172",
    "review": "03222017d64908e617e7cb8415a8d747252d2a92ca13b6f33368a01416a64ea1",
    "stats": "6b71f8648801a550a2c312cfd12fda99837446ea2b83539f9eab7b337878ed8f",
}
OBSERVED = {
    "v4": "b7da051a4a5a0ef8b5fd090ece2a0d5f3411977884dc4422778586c662ea8be6",
    "review": "78bee07737e7d79d07bdc5d6d2352fef2d5755424c36c4332e7dcd407d4a8526",
    "stats": "821d40153ba9f92cf8427850b2ec1aa4103a22a81346f38b69e43511d10fbbc9",
}


def checked(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected SHA-256 for {path.name}")
    return data


def save(path, content):
    path.write_text(json.dumps(content, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
                    encoding="utf-8")


def select(data, keys):
    return {k: data[k] for k in keys.split() if k in data}


def probes(kit, source, diagnosis, review):
    checked(kit / "00-README.zh-CN.md", "c0b42bc0a9d0722390a28956af69c8c2398acd585cb302ec9a45fbf71e534df6")
    commands = {"v4": [source, diagnosis], "review": [review, diagnosis, "--pdf"], "stats": [diagnosis]}
    receipts = {}
    for stem, arguments in commands.items():
        script = kit / f"{stem}_probe.py"
        with (kit / "SHA256SUMS.txt").open(encoding="utf-8") as sums:
            digests = [s.split()[0] for s in sums if s.strip().endswith("  " + script.name)]
        if digests != [PROBES[stem]]:
            raise ValueError(f"Unexpected manifest entry for {script.name}")
        checked(script, PROBES[stem])
        observed = json.loads(checked(kit / f"{stem}_observed.json", OBSERVED[stem]))
        run = subprocess.run([sys.executable, "-I", "-X", "utf8", "-B", script, *arguments],
                             capture_output=True, encoding="utf-8")
        result = json.loads(run.stdout) if run.returncode == 0 else None
        row = receipts[stem] = {
            "script_sha256": PROBES[stem], "reference_sha256": OBSERVED[stem],
            "exit_code": run.returncode, "reproduced_exactly": result == observed,
            "error": run.stderr.strip().splitlines()[-1] if run.returncode else None,
            "result": result,
        }
        if result is None:
            row["archived_reference_only"] = observed
        else:
            row["different_reference_values"] = {
                k: observed.get(k) for k in sorted(result.keys() | observed.keys()) if result.get(k) != observed.get(k)
            }
    return receipts


def summarize(audit):
    profile, xray = audit["profile"], audit["sentence_xray"]
    rows = profile["per_figure_details"]
    counts = {}
    for k in ("caption_words", "pdf_tokens", "literal_alpha_words"):
        values = [r[k] for r in rows if isinstance(r.get(k), int)]
        if values or not rows:
            counts[k] = dict(values=values, total=sum(values), under_14=sum(v < 14 for v in values),
                             measurable_n=len(values), total_n=len(rows))
    negatives = [r for r in xray["sentences"] if r["pull_score"] < 0]
    return {
        **select(profile, "measurement_source intro_sentence_roles intro_marker_definition intro_slots_words "
                          "equation_counts equation_definitions equation_count_source per_figure_details"),
        "metrics": select(profile["metrics"], "main_body_pages main_body_words intro_total_words "
                          "intro_paragraph_count profile_marker_offset first_question_word_offset "
                          "first_contrast_word_offset first_tension_word_offset equation_count_main"),
        "caption_counts": counts,
        "act_sections": [s for a in profile["act_tension_curve"] for s in a["sections"]],
        "xray": {**xray["summary"], "negative_max_2_words": sum(r["word_count"] <= 2 for r in negatives),
                 "negative_units": Counter(r.get("unit", "unclassified") for r in negatives)},
        "consistency_diagnostics": audit.get("consistency_diagnostics"),
        "citation_layers": {k: select(v, "status value reason total_n applicable_n measurable_n "
                                       "missing_breakdown anchors") for k, v in profile.get("citation_layers", {}).items()},
    }


def audit_pdf(path, scratch):
    from paperstudio.editorial.best_paper_audit import audit_against_best_paper_standard
    from paperstudio.ingest.pdf import ingest_pdf

    doc = ingest_pdf(path, render_dir=scratch)
    report = summarize(audit_against_best_paper_standard(doc.nodes, pdf_path=path))
    nodes = {n.id: n for n in doc.nodes}
    for row in report.get("intro_sentence_roles", []):
        node = nodes[row.pop("node_id")]
        row["page"] = node.anchor.pdf_page
        row.update(select(node.metadata, "docgraph_object_id bbox_pt"))
        for span in row.get("source_spans", ()):
            part = nodes[span.pop("node_id")]
            span["docgraph_object_id"] = part.metadata["docgraph_object_id"]
    # The historical export used structural nodes without the optional PDF path.
    nodes_only = summarize(audit_against_best_paper_standard(doc.nodes))
    report["nodes_only"] = select(nodes_only, "caption_counts measurement_source metrics act_sections")
    # These are immutable source fragments. Joins live in the graph's reading text.
    report["raw_page_breaks"] = []
    for left, right in zip(doc.nodes, doc.nodes[1:]):
        if left.anchor.pdf_page != right.anchor.pdf_page:
            report["raw_page_breaks"].append({
                "pages": [left.anchor.pdf_page, right.anchor.pdf_page],
                "left": left.text[-65:], "right": right.text[:65],
            })
    return report


def baseline(paths, scratch):
    archive = subprocess.check_output(["git", "archive", "--format=zip", BASELINE, "paperstudio"], cwd=ROOT)
    with ZipFile(BytesIO(archive)) as repo:
        for name in repo.namelist():
            if name.endswith(".py") or (name.startswith("paperstudio/corpus/data/") and name.endswith((".csv", ".json"))):
                repo.extract(name, scratch)
    subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", Path(__file__).resolve(),
                    "--baseline-worker", scratch, *paths.values()], check=True)
    return json.loads((scratch / "baseline.json").read_bytes())


def graph_summary(pdf, report, tex=None):
    from paperstudio.docgraph.extractor import extract_document
    from paperstudio.editorial.pdf_metrics import REF_SECTION_RE

    graph = extract_document(pdf, tex_path=tex)
    main = report["metrics"]["main_body_pages"]
    heads = []
    for obj in graph.objects:
        if obj.page > main:
            break
        if obj.role == "heading":
            if REF_SECTION_RE.match(obj.metadata.get("title") or obj.normalized_text):
                break
            heads.append(obj)
    body = graph.metadata["body_text"]
    joins = []
    objects = {o.object_id: o for o in graph.objects}
    for join in graph.joined_words:
        left, right = (objects[join[key]] for key in ("from_id", "to_id"))
        # Verify this boundary, since the same word could occur elsewhere in the PDF.
        context = left.normalized_text[-40:-1] + right.normalized_text[:40]
        joins.append(dict(join, anchors=[graph.resolve(o.object_id).model_dump() for o in (left, right)],
                          context=context, context_in_body=context in body))
    summary = {
        "identity": graph.identity.model_dump(), "route": graph.route, "pages": len(graph.pages),
        "page_routes": Counter(p.get("route", "unknown") for p in graph.pages),
        "page_lines": graph.measurements["page_lines"].model_dump(mode="json"),
        "pypdf_page_checks": Counter(p["pypdf"]["status"] for p in graph.pages),
        "ink_coverage_per_page": [p["ink_coverage"] for p in graph.pages],
        "object_roles": Counter(o.role for o in graph.objects),
        "discards": Counter(o.reason for o in graph.discards),
        "quarantined": sum(o.quarantine for o in graph.discards),
        "main_headings": [dict(title=o.metadata.get("title") or o.normalized_text,
                               anchor=graph.resolve(o.object_id).model_dump()) for o in heads],
        "main_displays": [dict(anchor=graph.resolve(o.object_id).model_dump(), conflicts=o.conflict_evidence,
                               text=o.normalized_text[:90]) for o in graph.objects
                          if o.role == "equation" and o.page <= main],
        "joined_words": joins,
        "diagnostics": graph.diagnostics,
    }
    if tex:
        src = graph.source_evidence
        summary["source_cross_check"] = {
            **select(src, "identity entrypoint source_sha256 pdf_sha256 reachable_files diagnostics "
                          "status version_alignment method citations"),
            "matches_n": len(src["matches"]), "unmatched_n": len(src["unmatched"]),
            "matching_conflicts_n": sum(bool(m["conflicts"]) for m in src["matches"]),
            "navigation": {key: Counter(c["status"] for c in src[key])
                           for key in ("bookmark_checks", "link_checks")},
            "examples": [select(m, "file source_char_span object_id page bbox conflicts")
                         for m in src["matches"] if m["conflicts"]][:5],
        }
    return summary


def compare_captions(rows, markdown):
    from paperstudio.docgraph.math_check import check_math_integrity

    result = []
    for row in rows:
        number, caption = row["figure_num"], row["caption"]
        hit = re.search(rf"(?m)^Figure\s+{number}\.\s+", markdown)
        record = dict(figure_num=number, page=row["page"], object_id=row["caption_object_id"])
        result.append(record)
        if not hit:
            record["status"] = "EXTRACTION_FAILED"
            continue
        # Bound the legacy window by the new PDF reading, never by a target count.
        words = markdown[hit.end():].split()[:len(caption.split())]
        comparison = check_math_integrity(caption, " ".join(words))
        record.update(select(comparison, "status conflicts unverified"), markdown_start=hit.end(),
                      same_order=words == caption.split(), same_multiset=Counter(words) == Counter(caption.split()))
    return result


def scan_replay(pdf_path, main_pages):
    """Render only the measured main body. No native text or bookmarks are copied."""
    import pymupdf
    from paperstudio.docgraph import extract_document

    with pymupdf.open(pdf_path) as original, pymupdf.open() as images:
        for index in range(main_pages):
            page = original[index]
            bitmap = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), colorspace=pymupdf.csGRAY)
            image_page = images.new_page(width=page.rect.width, height=page.rect.height)
            image_page.insert_image(image_page.rect, pixmap=bitmap)
        if any(page.get_text().strip() for page in images):
            raise ValueError("Raster replay unexpectedly contains a native text layer")
        graph = extract_document(images.tobytes(deflate=True, no_new_id=True),
                                 source_role="derived_scan")
    return {
        "scope": "main body, grayscale, 144 dpi, OCR only, no native-text fallback",
        "identity": graph.identity.model_dump(), "route": graph.route,
        "pages": [{"page": page["page"], "status": page["ocr"]["status"],
                   "backend": page["ocr"]["backend"], "line_count": len(page["lines"]),
                   "ink_coverage": page["ink_coverage"],
                   "rechecks": [event for region in page["ocr"]["regions"]
                                for event in region.get("local_rechecks", [])]} for page in graph.pages],
        "headings": [obj.metadata["title"] for obj in graph.objects if obj.role == "heading"],
        "figures": [{"anchor": graph.resolve(obj.object_id).model_dump(), "number": obj.metadata.get("number"),
                     "pdf_tokens": obj.metadata.get("pdf_tokens"),
                     "preview": obj.normalized_text[:65]} for obj in graph.objects
                    if obj.role == "caption" and obj.metadata["kind"] == "figure"],
        "diagnostics": graph.diagnostics,
        "review_required": "OCR line coverage alone cannot establish formula or citation fidelity.",
    }


def replay_guards(review):
    from pydantic import ValidationError
    from paperstudio.models import ProjectState, Proposal, SourceFile
    from paperstudio.patch.engine import PatchError, apply_patches, effective_ops, validate_payload

    with ZipFile(review) as bundle:
        data = json.loads(bundle.read("review_data.json"))
        original = bundle.read("original_manuscript/reconstruction.md")
    digest = sha256(original).hexdigest()
    rows = []
    for raw in data["proposals"]:
        if not any(o["op"] == "replace" for o in raw["suggested_ops"]):
            continue
        row = dict(id=raw["id"], guard=raw["guard_status"], severity=raw["severity"], status=raw["status"])
        rows.append(row)
        try:
            p = Proposal.model_validate(raw)
        except ValidationError as e:
            row["outcome"] = "model: " + ", ".join(err["msg"] for err in e.errors())
            row["payload"] = "not_reached"
            continue
        anchor = p.suggested_ops[0].anchor
        if anchor.source_sha256 != digest:
            raise ValueError("Legacy proposal points to a different manuscript")
        file = SourceFile(id=anchor.source_file_id, path="reconstruction.md", encoding="utf-8",
                          sha256=digest, size_bytes=len(original))
        state = ProjectState(project=data["project"], files=[file], proposals=[p])
        try:
            validate_payload(p, effective_ops(p))
            row["payload"] = "allowed"
        except PatchError as e:
            row["payload"] = e.code
        try:
            trial = apply_patches(state, {file.id: original}, mode="preview")
            row["outcome"] = "selected" if p.id in trial.selected_ids else "skipped"
        except PatchError as e:
            row["outcome"] = e.code
    return {"replace_proposals_n": len(rows), "outcomes": Counter(r["outcome"] for r in rows),
            "payload_checks": Counter(r["payload"] for r in rows), "items": rows}


def extract_source(archive, scratch):
    with ZipFile(archive) as bundle:
        for name in bundle.namelist():
            if name.startswith("paper/") and name.endswith((".tex", ".sty", ".bib")):
                out = (scratch / name).resolve()
                if not out.is_relative_to(scratch / "paper"):
                    raise ValueError("Invalid source member")
                out.parent.mkdir(exist_ok=True, parents=True)
                out.write_bytes(bundle.read(name))
    return scratch / "paper/main.tex"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("kit", "snapshot", "hogsgaard", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--delivery", type=Path)
    args = parser.parse_args()
    snapshot_hash = "dad68c936adbfe02f07c5eb1ddca26b2b0595b0f54e5657e1d377fcad247057e"
    inputs = json.loads(checked(args.snapshot, snapshot_hash))["inputs"]
    hashes = {"snapshot": snapshot_hash}

    def resolve(key):
        row = inputs[key]
        path = args.inputs / PureWindowsPath(row["path"]).name if args.inputs else Path(row["path"])
        checked(path, row["sha256"])
        hashes[key] = row["sha256"]
        return path.resolve()

    hashes["hogsgaard"] = "38ab3a1e7f2e1981329cf7a2493cfec214c14155f5658274ac4eff583c8ad9fa"
    checked(args.hogsgaard, hashes["hogsgaard"])
    files = {"v4": resolve("r3_full_v4_pdf"), "hogsgaard": args.hogsgaard.resolve()}
    sibling = resolve("r3_v4_review_kit_zip")
    diagnosis, review = resolve("v12_1_diagnosis_bundle_zip"), resolve("v12_1_review_bundle_zip")
    if args.delivery:
        hashes["delivery"] = sha256(args.delivery.read_bytes()).hexdigest()
    history = probes(args.kit, args.delivery or sibling, diagnosis, review)
    with ZipFile(diagnosis) as bundle:
        archived = summarize(json.loads(bundle.read("02_360_BENCHMARK_AUDIT.json")))
        md = bundle.read("original_manuscript/reconstruction.md")
        hashes["historical_markdown"] = sha256(md).hexdigest()
        markdown = md.decode("utf-8")
    sys.path.insert(0, str(ROOT))
    import pymupdf
    import pypdf

    args.output.parent.mkdir(exist_ok=True, parents=True)
    scratch_root = args.output.parent.resolve() / "history"
    scratch_root.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=scratch_root) as tmp:
        scratch = Path(tmp)
        source = extract_source(sibling, scratch)
        before = baseline(files, scratch)
        after = {}
        for key, path in files.items():
            report = after[key] = audit_pdf(path, scratch / "new" / key)
            report["graph"] = graph_summary(path, report, source if key == "v4" else None)
        v4 = after["v4"]
        scan = v4["scan_variant"] = scan_replay(files["v4"], v4["metrics"]["main_body_pages"])
        scan["same_heading_order_as_native"] = scan["headings"] == [
            h["title"] for h in v4["graph"]["main_headings"]
        ]
        scan["same_caption_tokens_as_native"] = [
            row["pdf_tokens"] for row in scan["figures"]
        ] == v4["caption_counts"]["pdf_tokens"]["values"]
        comparison = compare_captions(v4["per_figure_details"], markdown)
    ref = history["v4"]["result"] or history["v4"]["archived_reference_only"]
    if ref["pdf_sha256"] != hashes["r3_full_v4_pdf"]:
        raise ValueError("Historical reference is for another PDF")
    heading_names = [h["title"] for h in v4["graph"]["main_headings"]]
    replay = replay_guards(review)
    history["v4"]["source_input_sha256"] = hashes.get("delivery", hashes["r3_v4_review_kit_zip"])
    history["v4"]["source_input_role"] = "delivery_or_source" if args.delivery else "sibling_review_kit"
    hashes["verification_script"] = sha256(Path(__file__).read_bytes()).hexdigest()
    hashes["modules"] = {
        name: sha256(Path(module.__file__).read_bytes()).hexdigest()
        for name, module in sorted(sys.modules.items())
        if name.startswith("paperstudio.") and getattr(module, "__file__", None)
    }
    save(args.output, {
        "sha256": hashes, "baseline_commit": BASELINE, "python": sys.version,
        "pymupdf": pymupdf.__version__, "pypdf": pypdf.__version__,
        "historical_probes": history, "historical_export_v4": archived,
        "before": before, "after": after, "legacy_payload_replay": replay,
        "v4_comparison": {
            "observed_reference_reproduced": history["v4"]["reproduced_exactly"],
            "reference_numbered_displays": len(ref["numbered"]),
            "reference_unnumbered_displays": ref["unnumbered"],
            "historical_markdown_vs_pdf": comparison,
            "reference_heading_order_equal": heading_names == ref["headings"],
            "missing_headings": list((Counter(ref["headings"]) - Counter(heading_names)).elements()),
            "extra_headings": list((Counter(heading_names) - Counter(ref["headings"])).elements()),
            "unmatched_act_slots": [s for s in v4["act_sections"] if s not in ref["headings"]],
            "caption_values_equal_reference": {
                k: v4["caption_counts"].get(k, {}).get("values") == ref["figure_counts"][k]["values"]
                for k in ("pdf_tokens", "literal_alpha_words")
            },
        },
        "limitations": [
            "The review-kit TeX is a sibling reading draft. Only static cross-checks used it.",
            "The observed reference used PyMuPDF " + ref["fitz"] + ". See each probe's exit code and differences.",
            "Export and git-baseline measurements have distinct provenance. Compare like input routes.",
            "PDF display groups and source environments can differ. No TeX compilation or reader trial was run.",
            "The proposal replay checks each archived replacement in memory. No edits are approved or exported.",
        ],
    })


if __name__ == "__main__":
    if sys.argv[1:2] == ["--baseline-worker"]:
        directory, *pdfs = map(Path, sys.argv[2:])
        sys.path.insert(0, str(directory))
        save(directory / "baseline.json", {k: audit_pdf(p, directory / "old" / k)
                                          for k, p in zip(("v4", "hogsgaard"), pdfs, strict=True)})
    else:
        main()
