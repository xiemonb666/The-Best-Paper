"""Offline OCR of PDF raster regions. Coordinates use unrotated PyMuPDF points.

Each region records both directions of its pixel transform for recropping.
No image files, network access or runtime model downloads are required.
"""

from __future__ import annotations

import base64
import csv
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from paperstudio.ingest.optional_pdf import (
    OptionalPDFError, require_cv2, require_numpy, require_pymupdf,
)


def _pdf():
    return require_pymupdf()


def _engine():
    if os.name == "nt" and (system_root := os.environ.get("SystemRoot")):
        command = Path(system_root) / (
            "System32/WindowsPowerShell/v1.0/powershell.exe"
        )
        if command.is_file() and Path(__file__).with_name("winrt_ocr.ps1").is_file():
            return "windows.media.ocr", str(command)
    if command := shutil.which("tesseract"):
        return "tesseract", command
    return None, None


def _run(args, data):
    result = subprocess.run(
        args,
        input=data,
        capture_output=True,
        timeout=60,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode:
        message = result.stderr.decode("utf-8", "replace").strip()
        if message.startswith("OCR language unavailable:"):
            raise FileNotFoundError(message.splitlines()[0])
        raise RuntimeError(message[:500] or f"OCR exited with code {result.returncode}")
    return result.stdout.decode("utf-8-sig")


def _ocr(images, engine, language):
    cv2 = require_cv2()

    name, command = engine
    if not name:
        raise RuntimeError("Install Windows OCR language support or Tesseract")
    pngs = [cv2.imencode(".png", im)[1].tobytes() for im in images]
    if name == "windows.media.ocr":
        script = Path(__file__).with_name("winrt_ocr.ps1")
        data = [language.encode("ascii"), *map(base64.b64encode, pngs)]
        raw = _run(
            [command, "-NoProfile", "-NonInteractive", "-File", str(script)],
            b"\n".join(data) + b"\n",
        )
        return [json.loads(row)["lines"] for row in raw.splitlines()]

    lang = {"en-US": "eng", "zh-Hans-CN": "chi_sim"}.get(language, language)
    results = []
    for png in pngs:
        raw = _run([command, "stdin", "stdout", "-l", lang, "tsv"], png)
        lines = {}
        for row in csv.DictReader(
            io.StringIO(raw), delimiter="\t", quoting=csv.QUOTE_NONE
        ):
            if row["level"] != "5" or not row.get("text", "").strip():
                continue
            key = (row["block_num"], row["par_num"], row["line_num"])
            x, y, w, h = (int(row[k]) for k in ("left", "top", "width", "height"))
            lines.setdefault(key, {"words": []})["words"].append(
                {"text": row["text"], "bbox": [x, y, x + w, y + h]}
            )
        results.append(list(lines.values()))
    return results


def _box(matrix, bbox):
    np = require_numpy()

    x0, y0, x1, y1 = bbox
    points = matrix @ np.array([[x0, x0, x1, x1], [y0, y1, y0, y1], [1, 1, 1, 1]])
    return [
        float(points[0].min()),
        float(points[1].min()),
        float(points[0].max()),
        float(points[1].max()),
    ]


def _lines(rows, to_pdf, bounds):
    np = require_numpy()

    for row in rows:
        words = []
        for word in row["words"]:
            x0, y0, x1, y1 = _box(to_pdf, word["bbox"])
            box = [
                max(bounds[0], x0),
                max(bounds[1], y0),
                min(bounds[2], x1),
                min(bounds[3], y1),
            ]
            if box[0] < box[2] and box[1] < box[3]:
                words.append({"text": word["text"], "bbox": box})
        if words:
            b = np.array([w["bbox"] for w in words])
            yield {
                "text": " ".join(w["text"] for w in words),
                "words": words,
                "bbox": [
                    *b[:, :2].min(axis=0).tolist(),
                    *b[:, 2:].max(axis=0).tolist(),
                ],
            }


def recognize_images(images, language="en-US"):
    """Read upright image crops in one batch, returning lines in pixel units."""
    np = require_numpy()

    rows = _ocr(images, _engine(), language)
    return [
        list(_lines(lines, np.eye(3), [0, 0, im.shape[1], im.shape[0]]))
        for im, lines in zip(images, rows, strict=True)
    ]


def _orientation(image):
    """Estimate baseline axis and skew from elongated runs of connected glyphs."""
    cv2 = require_cv2()
    np = require_numpy()

    binary = cv2.threshold(image, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    angles = []
    for kernel in ((21, 3), (3, 21)):
        joined = cv2.dilate(binary, cv2.getStructuringElement(cv2.MORPH_RECT, kernel))
        contours, _ = cv2.findContours(
            joined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )
        for contour in contours:
            _, (w, h), angle = cv2.minAreaRect(contour)
            if min(w, h) < 9 or max(w, h) < 4 * min(w, h):
                continue
            if w < h:
                angle += 90
            angles.append(((angle + 45) % 180 - 45, max(w, h)))
    if not angles:
        return 0, 0.0, False
    values, weights = np.array(sorted(angles)).T
    horizontal = weights[values <= 45].sum() / weights.sum()
    # Repeated columns and dense tables can generate runs on both axes.
    # Estimate their common residual skew, then try all four rotations.
    residual = np.where(values > 45, values - 90, values)
    order = np.argsort(residual)
    center = np.searchsorted(weights[order].cumsum(), weights.sum() / 2)
    skew = float(residual[order[center]])
    return (
        0 if horizontal >= 0.5 else 90,
        skew if abs(skew) >= 0.15 else 0.0,
        abs(horizontal - 0.5) > 0.25,
    )


def _rotated(image, degrees):
    """Expand the rotated canvas to avoid clipping the original document."""
    cv2 = require_cv2()
    np = require_numpy()

    h, w = image.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), degrees, 1)
    width, height = np.ceil(np.abs(m[:, :2]) @ [w, h] - 1e-7).astype(int)
    m[:, 2] += [(width - w) / 2, (height - h) / 2]
    if degrees % 90 == 0:
        rotated = np.ascontiguousarray(np.rot90(image, int(degrees // 90)))
    else:
        rotated = cv2.warpAffine(image, m, (width, height), borderValue=255)
    return rotated, np.vstack((m, [0, 0, 1]))


def _quality(lines):
    """Prefer readable runs over inverted glyphs. This is not a confidence score."""
    score = 0
    for line in lines:
        for word in line["words"]:
            text = word["text"].strip(".,?!:;()[]\"'’“-”")
            if text.isalpha():
                score += len(text) * (2 if text.islower() or text.istitle() else 1)
            elif text.isnumeric():
                score += len(text)
            elif any(c.isalpha() for c in text):
                score -= 1
    return score


def _retry_damaged_headings(image, rows, region, engine, language):
    """Re-read punctuation-damaged numbered lines without silently correcting text."""
    np = require_numpy()

    for row in rows:
        words = row["words"]
        if len(words) < 3 or not re.fullmatch(r"\d+(?:\.\d+)+\.?", words[0]["text"]):
            continue
        if not re.match(r"""["'“‘`]+[a-z]""", words[1]["text"]):
            continue
        boxes = np.array([w["bbox"] for w in words], dtype=int)
        x0, y0 = boxes[:, :2].min(axis=0)
        x1, y1 = boxes[:, 2:].max(axis=0)
        pad = max(2, int((y1 - y0) * .55))
        x0, y0 = max(0, int(x0) - pad), max(0, int(y0) - pad)
        crop = image[y0:y1 + pad, x0:x1 + pad]
        event = {"original": [dict(w) for w in words], "accepted": False}
        region.setdefault("local_rechecks", []).append(event)
        try:
            alternatives = _ocr([crop, np.where(crop < 165, 0, 255).astype(np.uint8)], engine, language)
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
            event["error"] = str(exc)
            continue
        readings = [[w["text"] for line in lines for w in line["words"]] for lines in alternatives]
        event["alternatives"] = readings
        if (len(readings) != 2 or readings[0] != readings[1] or len(readings[0]) != len(words)
                or readings[0][0] != words[0]["text"] or not readings[0][1][:1].isupper()
                or readings[0][2:] != [w["text"] for w in words[2:]]):
            continue
        words[1] = dict(words[1], text=readings[0][1])
        event["accepted"] = True


def _read_region(image, matrix, region, engine, language):
    np = require_numpy()

    axis, skew, detected = _orientation(image)
    # Baselines are undirected. Compare both reading directions, or all four
    # if the image contains too little text to estimate an axis.
    angles = [axis, axis + 180] if detected else [0, 180, 90, 270]
    candidates = [_rotated(image, a + skew) for a in angles]
    results = _ocr([im for im, _ in candidates], engine, language)
    if len(results) != len(candidates):
        raise RuntimeError("Incomplete OCR response")
    scores = [_quality(lines) for lines in results]
    best = max(range(len(scores)), key=scores.__getitem__)
    transform = candidates[best][1] @ matrix
    inverse = np.linalg.inv(transform)
    region.update(
        orientation_deg=angles[best],
        deskew_deg=round(skew, 4),
        orientation_scores=dict(zip(map(str, angles), scores)),
        orientation_ambiguous=scores.count(scores[best]) > 1,
        pdf_to_ocr=transform.tolist(),
        ocr_to_pdf=inverse.tolist(),
    )
    _retry_damaged_headings(candidates[best][0], results[best], region, engine, language)
    return list(_lines(results[best], inverse, region["bbox"]))


def _image_boxes(page, images):
    """Union overlapping placements so repeated background layers are read once."""
    pdf = _pdf()

    bounds = page.rect * page.derotation_matrix
    boxes = []
    for info in images:
        box = pdf.Rect(info["bbox"]) & bounds
        if box.is_empty:
            continue
        # Expanding a rectangle may make another placement intersect it.
        while (
            overlap := next((b for b in boxes if box.intersects(b)), None)
        ) is not None:
            boxes.remove(overlap)
            box |= overlap
        boxes.append(box)
    return sorted(boxes, key=lambda r: (r.y0, r.x0))


def _clean_edges(image):
    """Suppress dark scanner bands contiguous with an edge, never interior ink."""
    np = require_numpy()

    removed = []
    for view in (image, image[::-1], image.T, image.T[::-1]):
        strip = view[: len(view) // 20]
        dark = np.mean(strip < 190, axis=1) > 0.9
        count = int(np.cumprod(dark).sum())
        view[:count] = 255
        removed.append(count)
    return removed


def _spread(image, matrix, region):
    """Split a wide scan only across a blank central gutter with ink on both sides."""
    np = require_numpy()

    h, w = image.shape
    mid, pad = w // 2, w // 80
    if w >= 1.15 * h and pad and image[:, mid - pad : mid + pad].min() > 220:
        if all(
            (part < 160).mean() > 0.003 for part in (image[:, :mid], image[:, mid:])
        ):
            inverse = np.linalg.inv(matrix)
            region["spread"] = []
            for x0, x1 in ((0, mid), (mid, w)):
                child = {"bbox": _box(inverse, (x0, 0, x1, h))}
                region["spread"].append(child)
                local = np.array([[1, 0, -x0], [0, 1, 0], [0, 0, 1]]) @ matrix
                yield image[:, x0:x1], local, child
            return
    yield image, matrix, region


def _prepare(page, box, words, region):
    """Mask native text before OCR, including searchable text over scans."""
    np = require_numpy()

    pdf = _pdf()

    zoom = min(3.0, 3500 / max(box.width, box.height))
    pix = page.get_pixmap(
        matrix=pdf.Matrix(zoom, zoom),
        clip=box * page.rotation_matrix,
        colorspace=pdf.csGRAY,
        alpha=False,
        annots=False,
    )
    image = (
        np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width).copy()
    )
    a, b, c, d, e, f = page.rotation_matrix * pdf.Matrix(zoom, zoom)
    matrix = np.array([[a, c, e - pix.x], [b, d, f - pix.y], [0, 0, 1]])
    covered = 0
    for word in words:
        if not box.intersects(pdf.Rect(word[:4])):
            continue
        x0, y0, x1, y1 = _box(matrix, word[:4])
        image[max(0, int(y0) - 1) : int(y1) + 2, max(0, int(x0) - 1) : int(x1) + 2] = (
            255
        )
        covered += 1
    region.update(masked_native_words=covered, render_scale=zoom)
    if image.size and box.get_area() > 0.75 * page.rect.get_area():
        region["cleaned_edge_px_tblr"] = _clean_edges(image)
    return image, matrix


def scan_page(page, language="en-US"):
    """Return new OCR lines only. Preserve all valid native words for the caller.

    A missing engine, an OCR error and a successful pass without text are
    distinguished explicitly. Failure of one image does not hide other results.
    """
    images = page.get_image_info()
    report = dict(
        lines=[],
        status="native_only",
        backend=None,
        regions=[],
        page_rotation=page.rotation,
        language=language,
        mixed=False,
    )
    if not images:
        return report

    words = [
        w
        for w in page.get_text("words")
        if w[4].strip() and "\ufffd" not in w[4] and w[4].isprintable()
    ]
    engine = _engine()
    report.update(backend=engine[0], mixed=bool(words))
    boxes = _image_boxes(page, images)
    if not boxes:
        return report
    for box in boxes:
        region = {"bbox": list(box)}
        report["regions"].append(region)
        if not engine[0]:
            region.update(
                status="unavailable", reason="No local Windows OCR or Tesseract"
            )
            continue
        try:
            image, matrix = _prepare(page, box, words, region)
            count = 0
            if image.size and image.min() < 245:
                for crop, local, part in _spread(image, matrix, region):
                    lines = _read_region(crop, local, part, engine, language)
                    report["lines"].extend(lines)
                    count += len(lines)
            region.update(status="measured" if count else "no_text", line_count=count)
        except (OptionalPDFError, ImportError, FileNotFoundError) as exc:
            region.update(status="unavailable", reason=str(exc))
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
            region.update(status="failed", reason=str(exc))
    states = {r["status"] for r in report["regions"]}
    if states & {"failed", "unavailable"}:
        report["status"] = (
            "partial"
            if report["lines"]
            else ("failed" if "failed" in states else "unavailable")
        )
    else:
        report["status"] = "measured" if report["lines"] else "no_text"
    return report
