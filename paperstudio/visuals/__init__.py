"""Paper Studio v11.0 Visuals Domain: 4-Action Diagnose/Optimize/Supplement/Verify + Landmark Visual Grammar."""

from .engine import (
    COLORBLIND_SAFE_PALETTE,
    SixAxisVerification,
    VisualAblationStimulus,
    VisualAuditReportV11,
    VisualBackend,
    VisualDataLineage,
    VisualEvidenceType,
    VisualGrammarArchetype,
    VisualOpportunity,
    VisualSpecV11,
    build_visual_ablation_stimulus,
    check_palette_accessibility,
    diagnose_pdf_figures,
    discover_visual_opportunities,
    verify_visual_v11,
)

__all__ = [
    "COLORBLIND_SAFE_PALETTE",
    "SixAxisVerification",
    "VisualAblationStimulus",
    "VisualAuditReportV11",
    "VisualBackend",
    "VisualDataLineage",
    "VisualEvidenceType",
    "VisualGrammarArchetype",
    "VisualOpportunity",
    "VisualSpecV11",
    "build_visual_ablation_stimulus",
    "check_palette_accessibility",
    "diagnose_pdf_figures",
    "discover_visual_opportunities",
    "verify_visual_v11",
]
