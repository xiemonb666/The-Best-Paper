"""Manuscript structure, conservation evidence and reconstruction workflows."""

from .inventory import (
    AtomKind,
    ConservationReport,
    Disposition,
    PageInventory,
    PageRecord,
    RegionHint,
    ScientificAtom,
    build_pdf_page_inventory,
    enumerate_source_atoms,
    verify_source_to_delivery_conservation,
)
from .mode_a import (
    DependencyReport,
    ExpandedNode,
    IncludeGraph,
    build_include_graph,
    cross_check_compiled_dependencies,
    relocate_proof_to_appendix_atomic,
)
from .mode_b import (
    AtomVerification,
    FullRebuildPlan,
    StitchReport,
    build_full_rebuild_plan,
    stitch_preserved_appendix_pdf,
)
from .regions import (
    EdgeKind,
    GraphNode,
    ManuscriptGraph,
    RegionKind,
    SemanticEdge,
    build_manuscript_graph_from_nodes,
)

__all__ = [
    "AtomKind",
    "AtomVerification",
    "ConservationReport",
    "DependencyReport",
    "Disposition",
    "EdgeKind",
    "ExpandedNode",
    "FullRebuildPlan",
    "GraphNode",
    "IncludeGraph",
    "ManuscriptGraph",
    "PageInventory",
    "PageRecord",
    "RegionHint",
    "RegionKind",
    "ScientificAtom",
    "SemanticEdge",
    "StitchReport",
    "build_full_rebuild_plan",
    "build_include_graph",
    "build_manuscript_graph_from_nodes",
    "build_pdf_page_inventory",
    "cross_check_compiled_dependencies",
    "enumerate_source_atoms",
    "relocate_proof_to_appendix_atomic",
    "stitch_preserved_appendix_pdf",
    "verify_source_to_delivery_conservation",
]
