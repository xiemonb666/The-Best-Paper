"""Paper Studio v12.0 Heterogeneous PDF Forensics, Font-CMap Integrity, Equation Grading & Visibility Audit."""

from .coverage import (
    DocumentForensicReport,
    EngineTextSummary,
    FontCMapFinding,
    PageExtractionState,
    PageForensicRecord,
    audit_pdf_forensics,
    scan_corpus_math_cmap_contamination,
)
from .equations import (
    EquationGradeRecord,
    EquationGradingReport,
    grade_pdf_equations,
)
from .manifest import (
    DocumentPedigree,
    PageAnomaly,
    SourceManifest,
    build_source_manifest,
    deduplicate_corpus_pedigrees,
)
from .visibility import (
    ModelVisibilityLedger,
    NeedleProbeResult,
    ThreeZoneStressReport,
    build_cache_fingerprint,
    run_three_zone_needle_stress_test,
    strip_tounicode_cmaps_fixture,
)

__all__ = [
    "DocumentForensicReport",
    "DocumentPedigree",
    "EngineTextSummary",
    "EquationGradeRecord",
    "EquationGradingReport",
    "FontCMapFinding",
    "ModelVisibilityLedger",
    "NeedleProbeResult",
    "PageAnomaly",
    "PageExtractionState",
    "PageForensicRecord",
    "SourceManifest",
    "ThreeZoneStressReport",
    "audit_pdf_forensics",
    "build_cache_fingerprint",
    "build_source_manifest",
    "deduplicate_corpus_pedigrees",
    "grade_pdf_equations",
    "run_three_zone_needle_stress_test",
    "scan_corpus_math_cmap_contamination",
    "strip_tounicode_cmaps_fixture",
]
