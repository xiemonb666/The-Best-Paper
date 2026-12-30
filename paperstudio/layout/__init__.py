"""Paper Studio v12.0 Final-Embedded-Size Geometry, Figure/Table Typography, Color Semantics & Reading-Order Verifier (§2.1, §5.4)."""

from __future__ import annotations

from .geometry import (
    ColorPolarityConflict,
    EmbeddedLayoutAuditReport,
    LegendOverflowFinding,
    RenderedFontFinding,
    audit_embedded_pdf_layout,
)
from .reading_order import (
    LineNumberJumpFinding,
    ReadingOrderBreakFinding,
    ReadingOrderReport,
    audit_pdf_reading_order,
)

__all__ = [
    "ColorPolarityConflict",
    "EmbeddedLayoutAuditReport",
    "LegendOverflowFinding",
    "LineNumberJumpFinding",
    "ReadingOrderBreakFinding",
    "ReadingOrderReport",
    "RenderedFontFinding",
    "audit_embedded_pdf_layout",
    "audit_pdf_reading_order",
]
