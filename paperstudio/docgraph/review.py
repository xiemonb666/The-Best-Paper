"""Keep raw reviewable evidence separate from executable manuscript claims."""

from __future__ import annotations

from collections import defaultdict

from .models import Anchor

_BODY_FIELDS = ["body_text", "sections", "joined_word", "footer_code_in_body", "accept_rule", "accept_probability",
                "loss_a", "loss_b", "lower_loss"]


def mark_untrusted(objects):
    """Check the page as a whole so a directive split across labels stays data."""
    from paperstudio.guard import untrusted_instructions

    spans, lines, cursor = [], [], 0
    for obj in objects:
        obj.metadata["trust"] = "untrusted_data"
        text = obj.raw_text if hasattr(obj, "raw_text") else obj.text
        spans.append((cursor, cursor + len(text), obj))
        lines.append(text)
        cursor += len(text) + 1
    for check in untrusted_instructions("\n".join(lines)):
        start, end = check.details["offset"], check.details["end"]
        for left, right, obj in spans:
            if left < end and start < right:
                obj.metadata.update(untrusted_instruction=True, data_only=True)
                obj.metadata.setdefault("instruction_spans", []).append(
                    [max(0, start - left), min(right, end) - left]
                )


def collect_reviews(graph):
    """Store localized failures, including regions with no recovered object."""
    digest = graph.identity.artifact_sha256
    by_page = defaultdict(list)
    by_line = {}
    for obj in (*graph.objects, *graph.discards):
        by_page[obj.page].append(obj)
        for index in obj.metadata["stream_indices"]:
            by_line[obj.page, index] = obj

    def pending(anchor, reason, fields, *, obj=None, status="EXTRACTION_FAILED", **provenance):
        record = dict(review_id=f"review:{anchor.page}:{len(graph.pending_review)}",
                      page=anchor.page, bbox=list(anchor.bbox), object_id=anchor.object_id,
                      anchor=anchor.model_dump(mode="json"), status=status, reason=reason,
                      frozen_fields=list(fields), raw_text=obj.raw_text if obj else None,
                      provenance=provenance)
        graph.pending_review.append(record)
        graph.diagnostics.append(f"Page {anchor.page}: pending review ({reason})")
        if obj:
            obj.metadata.update(inference_frozen=True, pending_review=record)
            obj.review_reason = ", ".join(filter(None, [obj.review_reason, reason]))

    recoveries, directives = [], []
    for page in graph.pages:
        number = page["page"]
        objects = by_page[number]
        mark_untrusted(objects)
        for obj in objects:
            meta = obj.metadata
            anchor = obj.anchor(digest)
            if meta.get("data_only"):
                directives.append(dict(anchor=anchor.model_dump(mode="json"),
                                       spans=meta["instruction_spans"], trust="untrusted_data",
                                       data_only=True, code="judge_injection"))
            if evidence := meta.get("folio_evidence"):
                pending(anchor, evidence["reason"], _BODY_FIELDS, obj=obj,
                        status=evidence["status"], folio=evidence)
            if recovery := meta.get("folio_recovery"):
                footer = by_line[recovery["folio_page"], recovery["folio_stream_index"]]
                recovery.update(heading_anchor=anchor.model_dump(mode="json"),
                                folio_anchor=footer.anchor(digest).model_dump(mode="json"))
                recoveries.append(recovery)
        whole = Anchor(page=number, bbox=(0, 0, page["width"], page["height"]), artifact_sha256=digest)
        failed = [region for region in page["ocr"]["regions"]
                  if region.get("status") in {"failed", "unavailable"}]
        if not failed and page["ocr"]["status"] in {"failed", "unavailable"}:
            failed = [dict(bbox=box, status=page["ocr"]["status"]) for box in page["image_boxes"]]
        for region in failed:
            pending(Anchor(page=number, bbox=region["bbox"], artifact_sha256=digest),
                    "unreadable OCR region", _BODY_FIELDS, ocr=region)
        if not failed and not page["lines"] and page["ink_coverage"] != 0:
            pending(whole, "no extractable text on an unverified page", _BODY_FIELDS,
                    ink_coverage=page["ink_coverage"])
        elif (page["pypdf"]["status"] == "EVIDENCE_CONFLICT"
              and not any(o.metadata.get("folio_evidence") for o in objects)):
            pending(whole, "PDF readers disagree on page text", _BODY_FIELDS,
                    status="EVIDENCE_CONFLICT", reader="pypdf")
        for index, region in enumerate(page["math_regions"]):
            if region.get("review_reasons"):
                pending(Anchor(page=number, bbox=region["bbox"], artifact_sha256=digest),
                        ", ".join(region["review_reasons"]), ["spatial_math"],
                        math_region_index=index, object_ids=region["object_ids"])
        if page.get("math_review_reason"):
            pending(whole, page["math_review_reason"], ["spatial_math"])
        if "panels" in page:
            if page["panels"] is None:
                pending(whole, "panel extraction failed", ["panels"])
            for index, panel in enumerate(page["panels"] or []):
                if panel.get("conflict"):
                    pending(Anchor(page=number, bbox=panel["bbox"], artifact_sha256=digest),
                            panel["review_reason"], ["panels"], status="EVIDENCE_CONFLICT",
                            panel_index=index)
    graph.metadata.update(folio_recoveries=recoveries, untrusted_instructions=directives)
