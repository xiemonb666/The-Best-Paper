"""Paper Studio v12.0 Whole-Paper Narrative Continuity Graph, Deletion-Test Prose Auditor & Multi-Plan Engine (§5)."""

from .graph import (
    ContinuityEdge,
    ContinuityEdgeKind,
    ContinuityNode,
    ContinuityNodeKind,
    PaperContinuityGraph,
    RippleCheckReport,
    build_continuity_graph_from_tex,
)
from .planner import (
    DiscoveryAnchor,
    EditJustification,
    FullPaperPlan,
    MultiPlanComparisonPacket,
    audit_plan_packet,
    reject_score_chasing_edits,
)
from .prose import (
    DefensiveDeletionTest,
    ProseRhythmReport,
    audit_prose_rhythm_and_defensiveness,
    run_defensive_deletion_test,
)

__all__ = [
    "ContinuityEdge",
    "ContinuityEdgeKind",
    "ContinuityNode",
    "ContinuityNodeKind",
    "DefensiveDeletionTest",
    "DiscoveryAnchor",
    "EditJustification",
    "FullPaperPlan",
    "MultiPlanComparisonPacket",
    "PaperContinuityGraph",
    "ProseRhythmReport",
    "RippleCheckReport",
    "audit_plan_packet",
    "audit_prose_rhythm_and_defensiveness",
    "build_continuity_graph_from_tex",
    "reject_score_chasing_edits",
    "run_defensive_deletion_test",
]
