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
from .tree import measure_tree_citation_layers, tree_citation_audit

__all__ = [
    "CitationAuditReport", "CitationEntryAudit", "citation_spans", "load_citation_audit",
    "save_citation_audit", "verify_project_citations", "measure_citation_layers",
    "measure_tree_citation_layers", "tree_citation_audit",
]
