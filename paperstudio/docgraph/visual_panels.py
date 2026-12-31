"""Read left-to-right node diagrams in unrotated PDF coordinates.

Vector paths preserve their control points. The independent raster reader
follows continuous x-monotone strokes through short crossings by tangent
continuation. Neither reader uses text or an assumed permutation of labels.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from math import dist
from statistics import median

from paperstudio.ingest.optional_pdf import require_cv2, require_numpy, require_pymupdf


@dataclass
class _Stroke:
    points: list[list[float]]
    evidence: dict

    @property
    def edge(self):
        return [self.points[0], self.points[-1]]

    @property
    def height(self):
        ys = [p[1] for p in self.points]
        return max(ys) - min(ys)


def _vector_strokes(page, min_span):
    strokes, marks = [], []
    for drawing in page.get_drawings():
        box = drawing["rect"]
        if box.width < min_span:
            if box.height and 0.65 <= box.width / box.height <= 1.5:
                marks.append(
                    (list((box.tl + box.br) * 0.5), max(box.width, box.height) / 2)
                )
            continue
        if "s" not in drawing["type"] or not drawing.get("stroke_opacity", 1):
            continue
        # A single paint operation may contain disjoint subpaths.
        paths = []
        for item in drawing["items"]:
            if item[0] not in ("l", "c"):
                continue
            start = list(item[1])
            if not paths or paths[-1][-1] != start:
                paths.append([start])
            paths[-1].extend(list(p) for p in item[2:])
        for points in paths:
            if points[0][0] > points[-1][0]:
                points.reverse()
            if points[-1][0] - points[0][0] < min_span:
                continue
            if any(a[0] > b[0] for a, b in zip(points, points[1:])):
                continue
            strokes.append(
                _Stroke(
                    points,
                    {
                        "seqno": drawing.get("seqno"),
                        "width": drawing.get("width"),
                        "control_polygon": points,
                    },
                )
            )
    for stroke in strokes:
        stroke.evidence["markers"] = [
            centre
            for centre, radius in marks
            if any(dist(centre, end) <= radius + 0.75 for end in stroke.edge)
        ]
    return strokes


def _tracks(mask):
    """Return separate centre lines, leaving merged columns unobserved."""
    np = require_numpy()

    width = mask.shape[1]
    # Start and exclusive end of every vertical ink interval.
    xs, ys = np.nonzero(np.diff(np.pad(mask.T, ((0, 0), (1, 1))), axis=1))
    counts = np.bincount(xs[::2], minlength=width)
    n, support = Counter(counts.tolist()).most_common(1)[0]
    if not n or support < 0.6 * width:
        return
    valid = np.flatnonzero(counts == n)
    if valid[0] > width * 0.1 or valid[-1] < width * 0.9:
        return
    take = counts[xs[::2]] == n
    top, bottom = ys[::2][take], ys[1::2][take]
    thickness = float(np.median(bottom - top))
    if thickness > width * 0.12:
        return
    centres = ((top + bottom) / 2).reshape(-1, n)
    for i in np.flatnonzero(np.diff(valid) > 1):
        gap = valid[i + 1] - valid[i]
        if gap > width * 0.2 or i < 2:
            return
        # Predict the order after each crossing using incoming tangents.
        k = max(0, i - max(3, width // 20))
        velocity = (centres[i] - centres[k]) / (valid[i] - valid[k])
        forecast = centres[i] + velocity * gap
        order = np.argsort(np.argsort(forecast))
        centres[i + 1 :] = np.sort(centres[i + 1 :], axis=1)[:, order]
    if np.any(
        np.abs(np.diff(centres, axis=0)) > 4 * np.diff(valid)[:, None] + thickness
    ):
        return
    return valid, centres, thickness


def _fill_node_holes(mask):
    """Treat hollow markers like solid ones without filling graph faces."""
    cv2 = require_cv2()

    contours, tree = cv2.findContours(mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if tree is None:
        return
    width = mask.shape[1]
    for i, (_, _, _, parent) in enumerate(tree[0]):
        if parent < 0:
            continue
        x, _, w, h = cv2.boundingRect(contours[i])
        if 0.7 <= w / h <= 1.4 and w <= width / 7 and min(x, width - x - w) <= w:
            cv2.drawContours(mask, contours, i, 1, cv2.FILLED)


def _pixel_strokes(page, min_span):
    cv2 = require_cv2()
    np = require_numpy()

    fitz = require_pymupdf()

    # Bound memory on oversize pages. Undo /Rotate to match get_drawings.
    scale = min(3.0, 3200 / max(page.rect.width, page.rect.height))
    matrix = page.derotation_matrix * fitz.Matrix(scale, scale)
    pix = page.get_pixmap(
        matrix=matrix, colorspace=fitz.csGRAY, alpha=False, annots=False
    )
    gray = np.frombuffer(pix.samples_mv, np.uint8).reshape(pix.height, pix.width)
    ink = (gray < 190).astype(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink)
    strokes = []
    wide = np.flatnonzero(stats[1:, cv2.CC_STAT_WIDTH] >= max(12, min_span * scale)) + 1
    for label in wide:
        x, y, w, h, area = stats[label].tolist()
        if h > w * 4 or (h > w / 3 and area > w * h * 0.5):
            continue
        mask = (labels[y : y + h, x : x + w] == label).astype(np.uint8)
        _fill_node_holes(mask)
        result = _tracks(mask)
        if result is None:
            continue
        xs, centres, thickness = result
        radius = cv2.distanceTransform(np.pad(mask, 1), cv2.DIST_L2, 5)[1:-1, 1:-1]

        def point(u, v):
            return [round(float(x + u) / scale, 3), round(float(y + v) / scale, 3)]

        for ys in centres.T:
            points = [
                point(xs[j] + 0.5, ys[j])
                for j in np.linspace(0, len(xs) - 1, min(len(xs), 17), dtype=int)
            ]
            markers = []
            for end in (0, -1):
                # A disk extends past the nominal line end. Locate its centre
                # with the largest inscribed circle near this terminus.
                size = max(4, min(w // 8, int(8 * scale)))
                x0 = 0 if end == 0 else w - size
                y0 = max(0, int(ys[end]) - size)
                window = radius[y0 : int(ys[end]) + size, x0 : x0 + size]
                v, u = np.unravel_index(window.argmax(), window.shape)
                r = float(window[v, u])
                if r >= 0.9 * thickness and r >= 2:
                    centre = point(x0 + u + 0.5, y0 + v + 0.5)
                    markers.append(centre)
                    points[end] = centre
            strokes.append(
                _Stroke(
                    points,
                    {
                        "component_bbox": [*point(0, 0), *point(w, h)],
                        "ink_pixels": area,
                        "scale": scale,
                        "markers": markers,
                        "observed_columns": len(xs),
                        "trace": points,
                    },
                )
            )
    return strokes


def _groups(strokes):
    """Cluster paths with matching endpoint columns and nearby rows."""
    groups = []
    for stroke in sorted(strokes, key=lambda s: s.edge[0][1]):
        left, right = stroke.edge
        span = right[0] - left[0]
        for group in groups:
            a, b = group[-1].edge
            if (
                max(abs(left[0] - a[0]), abs(right[0] - b[0])) <= max(2, span * 0.05)
                and left[1] - a[1] < 1.5 * span
            ):
                group.append(stroke)
                break
        else:
            groups.append([stroke])
    # Exclude isolated rules and unmarked sets of straight table lines.
    return [
        g
        for g in groups
        if any(s.evidence["markers"] for s in g)
        or (len(g) > 1 and any(s.height > 2 for s in g))
    ]


def _bounds(group):
    xs, ys = zip(*(point for stroke in group for point in stroke.points))
    return [min(xs), min(ys), max(xs), max(ys)]


def _receipt(vector, pixel):
    ve, pe = ([s.edge for s in group] for group in (vector, pixel))
    # A rendered-only diagram is valid for a scan. A vector diagram whose
    # paths are missing or visibly different when rendered requires review.
    reason = None
    if ve and len(ve) != len(pe):
        reason = "vector and rendered edge counts differ"
    elif any(dist(a, b) > 2.5 for v, p in zip(ve, pe) for a, b in zip(v, p)):
        reason = "vector and rendered endpoints disagree"
    return {
        "bbox": _bounds(vector or pixel),
        "edges": [] if reason else ve or pe,
        "conflict": reason is not None,
        "review_reason": reason,
        "vector_edges": ve,
        "pixel_edges": pe,
        "vector_evidence": [s.evidence for s in vector],
        "pixel_evidence": [s.evidence for s in pixel],
    }


def read_panels(page) -> list[dict]:
    """Return left-to-right assignment panels, top row first.

    Each edge contains the input and target node [x, y], ordered by input y.
    A conflict retains both observations but abstains from a resolved answer.
    The geometry reader does not infer labels or a loss from the diagram.
    """
    min_span = max(12.0, min(page.rect.width, page.rect.height) * 0.035)
    vectors = _groups(_vector_strokes(page, min_span))
    pixels = _groups(_pixel_strokes(page, min_span))
    panels = []
    for vector in vectors:
        x0, y0, x1, y1 = _bounds(vector)
        candidates = []
        for i, group in enumerate(pixels):
            u0, v0, u1, v1 = _bounds(group)
            if max(abs(u0 - x0), abs(u1 - x1)) <= max(5, (x1 - x0) * 0.1):
                if v0 <= y1 + 5 and v1 >= y0 - 5:
                    candidates.append((abs(v0 - y0) + abs(v1 - y1), i))
        pixel = pixels.pop(min(candidates)[1]) if candidates else []
        panels.append(_receipt(vector, pixel))
    panels.extend(_receipt([], pixel) for pixel in pixels)
    panels.sort(key=lambda p: median(a[1] for a, _ in p["edges"] or p["vector_edges"]))
    rows = []
    for panel in panels:
        if not rows or rows[-1][0]["bbox"][3] < panel["bbox"][1] - 2:
            rows.append([])
        rows[-1].append(panel)
    return [p for row in rows for p in sorted(row, key=lambda p: p["bbox"][0])]
