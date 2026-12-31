"""Paper Studio v14 — Universal Scientific Understanding & Expression Research Engine.

Provides runnable, domain-general, falsifiable workflows that work on ANY paper
(theory, generative models, architecture, empirical/systems, AI4S, PDF-only or LaTeX)
without hardcoding paper-specific keywords, numbers, or templates:
- Science Track (`science_track.py`): Reconstructs the practitioner decision, baseline
  comparison, information/cost/objective alignment, assumption dependencies, symbol
  collisions, unbacked advice, and scientific sufficiency stop-gate, plus independent
  second-path falsification & quarantine of unverified conjectures.
- Expression Track (`expression_track.py`): Two-pass reader-order modeling (Pass 1
  forward expectation/misconception lock; Pass 2 backward payoff/deletion trace),
  whole-paper coherence dependency graph, non-prescriptive falsifiable recommendations,
  and deterministic upstream-evidence-to-downstream-impact propagation.
"""

from .expression_track import (
    analyze_expression_and_coherence,
    propagate_evidence_change,
)
from .models import (
    AssumptionCheck,
    DecisionReconstruction,
    DownstreamImpactReport,
    EditorialInterventionRecord,
    ExpressionTrace,
    FalsificationVerdict,
    ProvenanceTag,
    ReaderStateCheckpoint,
    ResearchAnalysisBundle,
    WholePaperCoherenceLink,
)
from .science_track import (
    check_scientific_sufficiency,
    reconstruct_scientific_decision,
    run_independent_falsification,
)

__all__ = [
    "AssumptionCheck",
    "DecisionReconstruction",
    "DownstreamImpactReport",
    "EditorialInterventionRecord",
    "ExpressionTrace",
    "FalsificationVerdict",
    "ProvenanceTag",
    "ReaderStateCheckpoint",
    "ResearchAnalysisBundle",
    "WholePaperCoherenceLink",
    "analyze_expression_and_coherence",
    "check_scientific_sufficiency",
    "propagate_evidence_change",
    "reconstruct_scientific_decision",
    "run_independent_falsification",
]
