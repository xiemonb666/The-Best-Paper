"""7-Stage Scientific Reading-Experience Analysis & Rewriting Engine."""

from .diagnostics import compute_document_metrics, detect_computed_findings
from .pipeline import (
    AnalysisConfig,
    AnalysisOutcome,
    NarrativeDiagnosis,
    PaperAnalysisPipeline,
    build_provider_from_config,
)

__all__ = [
    "AnalysisConfig",
    "AnalysisOutcome",
    "NarrativeDiagnosis",
    "PaperAnalysisPipeline",
    "build_provider_from_config",
    "compute_document_metrics",
    "detect_computed_findings",
]
