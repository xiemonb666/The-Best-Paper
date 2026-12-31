"""Tiny pure-Python valid 1-page PDF generator for compiler mock tests (zero external deps)."""

from __future__ import annotations


def make_valid_pdf(tag: str = "paperstudio-test") -> bytes:
    """Build a structurally valid PDF 1.4 with a real xref table and page stream."""
    safe = tag.replace("\\", "").replace("(", "").replace(")", "")
    stream = f"BT /F1 10 Tf 36 720 Td ({safe}) Tj ET\n".encode("ascii", errors="ignore")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"
        ),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"endstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for idx, body in enumerate(objs, 1):
        offsets.append(len(out))
        out.extend(b"%d 0 obj\n" % idx + body + b"\nendobj\n")
    xref = len(out)
    out.extend(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1))
    for off in offsets:
        out.extend(b"%010d 00000 n \n" % off)
    out.extend(b"trailer\n<< /Root 1 0 R /Size %d >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref))
    return bytes(out)
