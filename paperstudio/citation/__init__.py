"""Local bibliography checks and opt-in registry verification."""

from .verifier import (
    CitationAuditReport,
    CitationEntryAudit,
    citation_spans,
    load_citation_audit,
    measure_citation_layers,
    save_citation_audit,
    verify_project_citations,
)

__all__ = [
    "CitationAuditReport", "CitationEntryAudit", "citation_spans", "load_citation_audit",
    "save_citation_audit", "verify_project_citations", "measure_citation_layers",
]
