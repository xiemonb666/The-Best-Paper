"""Evidence-preserving PDF and LaTeX ingestion."""

from .models import Anchor, DiscardRegion, DocumentGraph, DocumentObject, FieldMeasurement, MeasurementStatus, WorkVersionIdentity
from .audit import audit_document
from .evidence_graph import build_evidence_graph, recompute_evidence


def extract_document(*args, **kwargs):
    """Load optional PDF dependencies only when extracting."""
    from .extractor import extract_document as extract
    return extract(*args, **kwargs)


__all__ = [
    "Anchor", "DiscardRegion", "DocumentGraph", "DocumentObject", "FieldMeasurement",
    "MeasurementStatus", "WorkVersionIdentity", "extract_document", "audit_document",
    "build_evidence_graph", "recompute_evidence",
]
