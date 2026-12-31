"""Read endpoint numbers, including isolated digits often skipped by line OCR."""

from __future__ import annotations

from functools import lru_cache
import re

from paperstudio.ingest.optional_pdf import require_cv2, require_numpy, require_pymupdf


def _mask(image):
    cv2 = require_cv2()
    np = require_numpy()

    binary = (image < 155).astype(np.uint8)
    x, y, w, h = cv2.boundingRect(binary)
    if not w or not h:
        raise ValueError("empty glyph")
    side = max(w, h)
    out = np.zeros((side, side), np.uint8)
    top, left = (side - h) // 2, (side - w) // 2
    out[top:top+h, left:left+w] = binary[y:y+h, x:x+w]
    return cv2.resize(out.astype(np.float32), (40, 40), interpolation=cv2.INTER_AREA)


@lru_cache(maxsize=1)
def _templates():
    """Render a complete decimal alphabet using standard PDF base fonts."""
    pymupdf = require_pymupdf()
    np = require_numpy()

    templates = []
    with pymupdf.open() as doc:
        for font in ("helv", "hebo", "tiro", "cour"):
            page = doc.new_page(width=800, height=100)
            for index in range(10):
                page.insert_text((index * 80 + 8, 78), str(index), fontsize=70, fontname=font)
            bitmap = page.get_pixmap(colorspace=pymupdf.csGRAY)
            image = np.frombuffer(bitmap.samples, np.uint8).reshape(bitmap.height, bitmap.width)
            templates.append([_mask(image[:, i * 80:(i + 1) * 80]) for i in range(10)])
    return np.asarray(templates)


def _read_digits(image):
    cv2 = require_cv2()
    np = require_numpy()

    _, _, components, _ = cv2.connectedComponentsWithStats((image < 155).astype(np.uint8))
    boxes = sorted((int(x), int(y), int(w), int(h)) for x, y, w, h, area in components[1:] if area >= 4)
    if not boxes:
        return None, []
    height = max(h for _, _, _, h in boxes)
    baseline = max(y + h for _, y, _, h in boxes)
    if height < 8:
        return None, []
    receipts, text = [], ""
    for x, y, w, h in boxes:
        if h < height * 0.36:
            if y + h >= baseline - height * 0.2 and w <= height * 0.35:
                text += "."
            elif w > 2 * h and not text:
                text += "-"
            else:
                return None, receipts
            continue
        glyph = _mask(image[y:y+h, x:x+w])
        distances = np.abs(_templates() - glyph).mean(axis=(2, 3)).min(axis=0)
        best, other = distances.argsort()[:2]
        receipts.append({"digit": int(best), "distance": float(distances[best]),
                         "alternative": int(other), "second_distance": float(distances[other])})
        if distances[best] > .19 or distances[other] - distances[best] < .012:
            return None, receipts
        text += str(best)
    return (text if re.fullmatch(r"-?\d+(?:\.\d+)?", text) else None), receipts


def read_endpoint(page, point, side, width, row_spacing):
    """Read a number immediately outside a path endpoint in PDF coordinates."""
    np = require_numpy()
    pymupdf = require_pymupdf()

    x, y = point
    end, clearance = width * .55, max(2, width * .05)
    x0, x1 = sorted((x + side * end, x + side * clearance))
    radius = min(width * .14, row_spacing * .34)
    bounds = page.rect * page.derotation_matrix
    rect = pymupdf.Rect(x0, y - radius, x1, y + radius) & bounds
    receipt = {"point": point, "bbox": list(rect), "value": None}
    if rect.is_empty:
        return receipt
    # Clipping *before* tokenization can turn a negative value positive or
    # silently drop leading digits. Select whole words in the endpoint lane.
    words = [w for w in page.get_text("words")
             if rect.y0 <= (w[1] + w[3]) / 2 <= rect.y1 and w[0] < x1 and w[2] > x0]
    if words:
        label = words[0][4].replace("−", "-")
        if (len(words) != 1 or not re.fullmatch(r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)", label)
                or (side < 0 and words[0][2] > x) or (side > 0 and words[0][0] < x)):
            return dict(receipt, backend="native", reason="ambiguous or qualified numeric label",
                        candidates=[w[4] for w in words])
        return dict(receipt, backend="native", value=label, bbox=list(words[0][:4]))
    pix = page.get_pixmap(matrix=page.derotation_matrix * pymupdf.Matrix(5, 5),
                          colorspace=pymupdf.csGRAY, clip=rect * page.rotation_matrix)
    image = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width)
    if not image.size or (image[:, (0, -1)] < 155).any():
        return dict(receipt, backend="rendered_digit_matching", reason="possibly clipped label")
    value, glyphs = _read_digits(image)
    return dict(receipt, backend="rendered_digit_matching", value=value, glyphs=glyphs)
