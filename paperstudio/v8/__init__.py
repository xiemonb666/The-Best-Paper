"""Paper Studio v8 structural editing, candidate identity and evaluation."""

from .compiler import CompiledPlanResult, compile_exposition_plan
from .convergence import BranchCoordinator
from .fingerprint import compute_candidate_fingerprint, verify_attestation
from .materialize import MaterializedRevision, audit_bidirectional_claims, materialize_and_reingest

__all__ = [
    "BranchCoordinator", "CompiledPlanResult", "MaterializedRevision", "audit_bidirectional_claims",
    "compile_exposition_plan", "compute_candidate_fingerprint", "materialize_and_reingest",
    "verify_attestation",
]
