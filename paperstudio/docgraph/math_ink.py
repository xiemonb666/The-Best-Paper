"""Recover TeX math glyphs and short horizontal rules from visible PDF operations.

Coordinates are unrotated PyMuPDF points. Trace boxes describe advances and
font metrics, not outlines. In particular, an extension-font integral has its
origin near the top of the operator. Preserve that origin for spatial parsing.
"""

from __future__ import annotations

from dataclasses import dataclass
import re

from paperstudio.ingest.optional_pdf import require_pymupdf


_Box = tuple[float, float, float, float]


class _Bounds:
    __slots__ = ()
    bbox: _Box

    @property
    def x0(self) -> float:
        return self.bbox[0]

    @property
    def y0(self) -> float:
        return self.bbox[1]

    @property
    def x1(self) -> float:
        return self.bbox[2]

    @property
    def y1(self) -> float:
        return self.bbox[3]


@dataclass(frozen=True, slots=True)
class InkGlyph(_Bounds):
    text: str
    bbox: _Box
    origin: tuple[float, float]
    font: str
    size: float
    gid: int = -1
    code: int | None = None
    index: int = 0
    raw_text: str = ""
    glyph_name: str = ""
    seqno: int = -1

    @property
    def baseline(self) -> float:
        return self.origin[1]

    @property
    def font_size(self) -> float:
        return self.size


@dataclass(frozen=True, slots=True)
class InkRule(_Bounds):
    bbox: _Box
    kind: str = "other"
    index: int = 0
    seqno: int = -1

    @property
    def y(self) -> float:
        return (self.y0 + self.y1) / 2


@dataclass(frozen=True, slots=True)
class MathInk:
    glyphs: tuple[InkGlyph, ...]
    rules: tuple[InkRule, ...]


_TEX = re.compile(r"(CMEX|CMSY|CMBSY|CMMIB?|CMR|MSBM)\d+")
_SCRIPT = "𝒜ℬ𝒞𝒟ℰℱ𝒢ℋℐ𝒥𝒦ℒℳ𝒩𝒪𝒫𝒬ℛ𝒮𝒯𝒰𝒱𝒲𝒳𝒴𝒵"
_DOUBLE_STRUCK = "𝔸𝔹ℂ𝔻𝔼𝔽𝔾ℍ𝕀𝕁𝕂𝕃𝕄ℕ𝕆ℙℚℝ𝕊𝕋𝕌𝕍𝕎𝕏𝕐ℤ"
_GREEK = "ΓΔΘΛΞΠΣΥΦΨΩαβγδϵζηθικλμνξπρστυϕχψωεϑϖϱςφ"

# Extension fonts use the same symbols at several sizes. These are actual
# TeX encoding slots, never subset glyph ids or replacement rules for prose.
_EXTENSION = {
    **dict(enumerate("()[]⌊⌋⌈⌉{}⟨⟩|∥/\\()")),
    **dict(enumerate("()[]⌊⌋⌈⌉{}⟨⟩/\\", 18)),
    **dict(enumerate("()[]⌊⌋⌈⌉{}⟨⟩/\\/\\", 32)),
    **dict(enumerate("⎛⎞⎡⎤⎣⎦⎢⎥⎧⎫⎩⎭⎨⎬⎪│⎝⎠⎜⎟", 48)),
    **dict(enumerate("⟨⟩⨆⨆∮∮⨀⨀⨁⨁⨂⨂", 68)),
    **dict(enumerate("∑∏∫⋃⋂⨄⋀⋁" * 2 + "∐∐ˆˆˆ˜˜˜", 80)),
    **dict(enumerate("[]⌊⌋⌈⌉{}√√√√", 104)),
}
_SYMBOL = {
    **dict(enumerate("−·×∗÷⋄±∓⊕⊖⊗⊘⊙○∘∙≍≡⊆⊇≤≥≼≽∼≈⊂⊃≪≫≺≻")),
    **dict(enumerate("←→↑↓↔↗↘≃⇐⇒⇑⇓⇔↖↙∝′∞∈∋△▽̸↦∀∃¬∅ℜℑ⊤⊥ℵ", 32)),
    **dict(enumerate(_SCRIPT, 65)),
    **dict(enumerate("∪∩⊎∧∨⊢⊣⌊⌋⌈⌉{}⟨⟩|∥↕⇕\\≀√∐∇∫⊔⊓⊑⊒§†‡¶♣♢♡♠", 91)),
}
_LARGE_NAMES = {
    "summation": "∑", "product": "∏", "integral": "∫", "union": "⋃",
    "intersection": "⋂", "coproduct": "∐", "contintegral": "∮",
    "radical": "√", "hat": "ˆ", "tilde": "˜", "vextendsingle": "|",
    "vextenddouble": "∥", "parenleft": "(", "parenright": ")",
    "bracketleft": "[", "bracketright": "]", "braceleft": "{", "braceright": "}",
    "floorleft": "⌊", "floorright": "⌋", "ceilingleft": "⌈", "ceilingright": "⌉",
    "angbracketleft": "⟨", "angbracketright": "⟩",
    "parenlefttp": "⎛", "parenrighttp": "⎞", "parenleftbt": "⎝", "parenrightbt": "⎠",
    "bracketlefttp": "⎡", "bracketrighttp": "⎤", "bracketleftbt": "⎣", "bracketrightbt": "⎦",
    "parenleftex": "⎜", "parenrightex": "⎟", "bracketleftex": "⎢", "bracketrightex": "⎥",
}


def _decode(family: str, raw: str, name: str, code: int | None) -> str:
    if name == ".notdef":
        return raw
    if family in {"CMMI", "CMMIB"}:
        # Computer Modern uses the opposite phi/phi1 names to the Adobe
        # glyph list. Relying on that list swaps these when ToUnicode is lost.
        if name in {"phi", "phi1"}:
            return "ϕ" if name == "phi" else "φ"
        if code is not None and 0 <= code < len(_GREEK):
            return _GREEK[code]
    if family == "CMEX":
        base = re.sub(r"(?:text|display|[bB]igg?|wide(?:r|st)?)$", "", name)
        return _LARGE_NAMES.get(base, _EXTENSION.get(code, raw))
    if family in {"CMSY", "CMBSY", "MSBM"}:
        letter = name or (chr(code) if code is not None else raw)
        if len(letter) == 1 and "A" <= letter <= "Z":
            alphabet = _DOUBLE_STRUCK if family == "MSBM" else _SCRIPT
            return alphabet[ord(letter) - ord("A")]
        if family != "MSBM":
            if name == "mapsto":
                return "↦"
            return _SYMBOL.get(code, raw)
    if family.startswith("CM"):
        return {"µ": "μ", "∆": "Δ", "Ω": "Ω"}.get(raw, raw)
    return raw


def _font_names(page):
    """Resolve subset GIDs using their own embedded program, scoped to this page."""
    pdf = require_pymupdf()

    result = {}
    for xref, _, kind, base, *_ in page.get_fonts():
        font = base.rsplit("+", 1)[-1]
        if kind != "Type1" or not _TEX.fullmatch(font) or not xref:
            continue
        # Two subsets with the same trace name may assign a GID differently.
        if font in result:
            result[font] = {}
            continue
        try:
            data = page.parent.extract_font(xref)[3]
            if not data:
                continue
            program = pdf.Font(fontbuffer=data)
            result[font] = {
                gid: pdf.mupdf.fz_get_glyph_name2(program.this, gid)
                for gid in range(min(program.glyph_count, 256))
            }
        except (AttributeError, RuntimeError, TypeError, ValueError):
            # Older bindings may lack the name accessor. Raw CIDs are still
            # available for unmapped bytes in standard TeX encodings.
            result[font] = {}
    return result


def _unknown_codes(page):
    """Locate unsigned character codes *only* where the trace lacked Unicode."""
    pdf = require_pymupdf()

    flags = getattr(pdf, "TEXT_USE_CID_FOR_UNKNOWN_UNICODE", 128) | pdf.TEXT_INHIBIT_SPACES
    result = {}
    for block in page.get_text("rawdict", flags=flags)["blocks"]:
        for line in block.get("lines", ()):
            for span in line["spans"]:
                if _TEX.fullmatch(span["font"]):
                    for char in span["chars"]:
                        if len(char["c"]) == 1 and ord(char["c"]) <= 255:
                            # A zero-width overlay and its base can share an origin.
                            box = char["bbox"]
                            key = span["font"], tuple(char["origin"]), box[2] == box[0]
                            result[key] = ord(char["c"])
    return result


def _glyphs(page):
    names = _font_names(page)
    # A custom /Encoding can reassign a byte to an entirely different glyph.
    # Keep the observed byte as evidence, but only use standard slots when the
    # PDF leaves the native Type 1 encoding intact.
    reencoded = {
        base.rsplit("+", 1)[-1]
        for xref, _, kind, base, *_ in page.get_fonts()
        if _TEX.fullmatch(base.rsplit("+", 1)[-1]) and (
            kind != "Type1" or not xref or page.parent.xref_get_key(xref, "Encoding")[0] != "null"
        )
    }
    codes = None
    index = 0
    last_fill = None
    for span in page.get_texttrace():
        if span["type"] == 3 or span["opacity"] <= 0 or span["size"] <= 0:
            continue
        # Text rendering modes 2 and 6 emit the same run twice, once per paint.
        painted = span["font"], span["chars"]
        if span["type"] == 1 and painted == last_fill:
            last_fill = None
            continue
        last_fill = painted if span["type"] == 0 else None
        font = span["font"]
        match = _TEX.fullmatch(font)
        family = match[1] if match else ""
        for ucs, gid, origin, bbox in span["chars"]:
            raw = chr(ucs) if 0 <= ucs <= 0x10FFFF else "�"
            name = names.get(font, {}).get(gid, "")
            code = None
            if family and raw == "�":
                if codes is None:
                    codes = _unknown_codes(page)
                code = codes.get((font, tuple(origin), bbox[2] == bbox[0]))
            text = _decode(family, raw, name, None if font in reencoded else code)
            yield InkGlyph(text, tuple(bbox), tuple(origin), font, span["size"],
                           gid, code, index, raw, name, span["seqno"])
            index += 1


def _horizontal_rules(page):
    for path in page.get_drawings():
        for item in path["items"]:
            if item[0] == "l" and "s" in path["type"] and path.get("stroke_opacity", 1):
                _, a, b = item
                if abs(a.y - b.y) > 0.1:
                    continue
                x0, x1 = sorted((a.x, b.x))
                width = path["width"] or 0.1
                y = (a.y + b.y) / 2
                y0, y1 = y - width / 2, y + width / 2
            elif item[0] == "re" and "f" in path["type"] and path.get("fill_opacity", 1):
                x0, y0, x1, y1 = item[1]
            else:
                continue
            if 0 < y1 - y0 <= 2 and x1 - x0 >= 4 * (y1 - y0):
                yield (x0, y0, x1, y1), path["seqno"]


def _rule_kind(box: _Box, seqno: int, glyphs: tuple[InkGlyph, ...]) -> str:
    x0, y0, x1, y1 = box
    y = (y0 + y1) / 2
    above, below = [], []
    for glyph in glyphs:
        if (glyph.text == "√" and abs(glyph.x1 - x0) <= 0.1 * glyph.size
                and abs(glyph.baseline - y) <= 0.1 * glyph.size):
            return "radical"
        if not x0 <= (glyph.x0 + glyph.x1) / 2 <= x1 or glyph.text.isspace():
            continue
        offset = (glyph.baseline - y) / glyph.size
        if -0.85 <= offset <= -0.08:
            above.append(glyph)
        elif 0.45 <= offset <= 1.65:
            below.append(glyph)
    if not below:
        return "other"
    em = max(g.size for g in below)
    if y1 - y0 > 0.16 * em or min(g.baseline - y for g in below) > 1.25 * em:
        return "other"
    # Long rules next to running text are commonly table or page separators.
    # Do not mistake a partial word on the previous line for a numerator.
    if x1 - x0 > 4 * em:
        for row in (above, below):
            ordered = sorted(row, key=lambda g: g.x0)
            if (sum(g.text.isalpha() and not _TEX.fullmatch(g.font) for g in row) >= 4
                    or any(b.x0 - a.x1 > 1.5 * em for a, b in zip(ordered, ordered[1:]))):
                return "other"
    if any(_TEX.fullmatch(g.font) for g in below):
        above = [g for g in above if _TEX.fullmatch(g.font) and g.seqno >= seqno - 2]
    if above:
        return "fraction"
    # An accent bar fits its base. Long page dividers do not.
    if (abs(min(g.x0 for g in below) - x0) <= 0.35 * em
            and abs(max(g.x1 for g in below) - x1) <= 0.35 * em):
        return "overline"
    return "other"


def extract_math_ink(page) -> MathInk:
    """Return visible glyphs in paint order and classified vector-rule candidates."""
    glyphs = tuple(_glyphs(page))
    rules = tuple(InkRule(box, _rule_kind(box, seqno, glyphs), i, seqno)
                  for i, (box, seqno) in enumerate(_horizontal_rules(page)))
    return MathInk(glyphs, rules)
