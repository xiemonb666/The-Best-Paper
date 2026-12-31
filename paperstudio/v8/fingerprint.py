"""Content identity for an ordered edit and the exact artifact it produced."""

from __future__ import annotations

from collections.abc import Mapping
from hashlib import sha256
import json
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from paperstudio.models import CandidateAssessment, CandidateFingerprint, ReleaseCertificate

if TYPE_CHECKING:
    from .materialize import MaterializedRevision

_ISSUER = "paperstudio.release.v10"


def _canonical(value: Any) -> Any:
    """Tag non-JSON inputs. Never coerce binary assets to lossy text or use repr."""
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    if isinstance(value, Mapping):
        if not all(isinstance(key, str) for key in value):
            raise TypeError("Candidate mappings require string keys")
        return ["map", [[key, _canonical(value[key])] for key in sorted(value)]]
    if isinstance(value, bytes):
        return ["bytes", sha256(value).hexdigest()]
    if isinstance(value, (set, frozenset)):
        return ["set", sorted(map(_canonical, value), key=_encode)]
    if isinstance(value, (list, tuple)):
        return ["sequence", list(map(_canonical, value))]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise TypeError(f"Unsupported candidate value {type(value).__name__}")


def _encode(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def _hash(value: Any) -> str:
    return sha256(_encode(_canonical(value))).hexdigest()


def _identity(parts: dict) -> str:
    return _hash(["paperstudio.candidate.v8", parts])


def compute_candidate_fingerprint(
    source_manifest: Any, patch_ops: Any, anchors: Any, dependency_closure: Any,
    materialized_files: Mapping[str, bytes | str], build_config: Any,
    rendered_pdf: bytes | None = None, *, rendered_pdf_sha256: str | None = None,
) -> CandidateFingerprint:
    """Hash seven components. Omitted rendering is distinct from a zero-byte file.

    Pass an ordered sequence for operations. Mapping order and set iteration order
    are immaterial. A supplied PDF digest refers to the actual rendered bytes.
    """
    if isinstance(patch_ops, (set, frozenset)):
        raise TypeError("Patch operations must be ordered")
    if rendered_pdf is not None:
        digest = sha256(rendered_pdf).hexdigest()
        if rendered_pdf_sha256 is not None and rendered_pdf_sha256 != digest:
            raise ValueError("Rendered PDF SHA-256 mismatch")
        rendered_pdf_sha256 = digest
    parts = {
        "source_manifest_hash": _hash(source_manifest),
        "patch_ops_hash": _hash(patch_ops),
        "anchors_hash": _hash(anchors),
        "dependency_closure_hash": _hash(dependency_closure),
        "materialized_files_hash": _hash(materialized_files),
        "build_config_hash": _hash(build_config),
        "rendered_pdf_hash": rendered_pdf_sha256,
    }
    return CandidateFingerprint(candidate_hash=_identity(parts), **parts)


def revision_evidence_digests(revision: MaterializedRevision) -> dict[str, str]:
    """Bind evidence to physical spans, excluding fresh parser-generated node IDs."""
    def stable(value):
        if isinstance(value, list):
            return [stable(v) for v in value]
        if isinstance(value, dict):
            return {k: stable(v) for k, v in value.items() if k != "node_id"}
        return value

    evidence = {
        "guard": _hash(stable(revision.validation.model_dump(mode="json"))),
        "claim_audit": _hash(stable(revision.claim_audit.model_dump(mode="json"))),
        "materialized_files": _hash(revision.files_by_path),
        "compilation": _hash([revision.compiler_status, revision.compiled_pdf_sha256]),
    }
    if revision.compiled_pdf is not None:
        evidence["rendered_pdf"] = sha256(revision.compiled_pdf).hexdigest()
    return evidence


def _manifest(cert: ReleaseCertificate) -> str:
    return _hash(cert.model_dump(mode="json", exclude={"evidence_manifest_sha256"}))


def issue_release_certificate(
    assessment: CandidateAssessment, revision: MaterializedRevision, *,
    blind_eval_run_id: str | None = None,
) -> ReleaseCertificate:
    """Issue clearance only for the accepted, independently rechecked snapshot."""
    if not assessment.verified_eligible or assessment.blocking_reasons or assessment.missing_evidence:
        raise ValueError("candidate_not_verified_eligible")
    if assessment.mode != "accepted" or revision.mode != "accepted":
        raise ValueError("accepted_candidate_required")
    if not revision.project_revision_id or assessment.project_revision_id != revision.project_revision_id:
        raise ValueError("project_revision_mismatch")
    if assessment.candidate_hash != revision.fingerprint.candidate_hash:
        raise ValueError("candidate_hash_mismatch")
    if (not revision.reverse_verified or assessment.materialization_status != "COMPLETE"
            or not assessment.baseline_clean or assessment.guard_status != revision.validation.status
            or revision.validation.status == "BLOCK"
            or any(c.status == "BLOCK" or c.details.get("release_blocker") for c in revision.validation.checks)
            or not assessment.claim_audit_certified or not revision.claim_audit.certified
            or revision.claim_audit.unresolved_count or revision.claim_audit.unsupported_addition_count
            or assessment.evaluation_status != "COMPLETE" or assessment.visual_status != "COMPLETE"
            or assessment.coherence_verdict != "PASS"):
        raise ValueError("incomplete_release_checks")
    if assessment.compilation_requested:
        if (revision.compiler_status != "compiled" or not revision.compiled_pdf
                or assessment.compilation_status != "COMPLETE"):
            raise ValueError("rendering_unverified")
    elif revision.compiler_status != "not_requested" or revision.compiled_pdf is not None:
        raise ValueError("compilation_mode_mismatch")
    evidence = revision_evidence_digests(revision)
    if any(assessment.evidence_digests.get(k) != v for k, v in evidence.items()):
        raise ValueError("revision_evidence_mismatch")
    cert = ReleaseCertificate(
        issuer=_ISSUER, candidate_hash=assessment.candidate_hash, export_kind="verified",
        project_revision_id=assessment.project_revision_id, mode=assessment.mode,
        guard_status=assessment.guard_status, claim_audit_certified=True, semantic_verified=True,
        evidence_digests=assessment.evidence_digests, blind_eval_run_id=blind_eval_run_id,
    )
    cert.evidence_manifest_sha256 = _manifest(cert)
    valid, reason = verify_attestation(cert, revision.fingerprint)
    if not valid:
        raise ValueError(reason)
    return cert


def verify_attestation(
    cert: ReleaseCertificate | None, current: CandidateFingerprint, *,
    project_revision_id: str | None = None, evidence_digests: Mapping[str, str] | None = None,
) -> tuple[bool, str]:
    """Validate a trusted issuer's release decision against a freshly computed identity."""
    if cert is None:
        return False, "missing_release_certificate"
    if cert.invalidated_reason is not None:
        return False, cert.invalidated_reason or "invalidated"
    if cert.export_kind != "verified":
        return False, "draft_certificate"
    parts = current.model_dump(exclude={"candidate_hash"})
    if current.candidate_hash != _identity(parts) or cert.candidate_hash != current.candidate_hash:
        return False, "candidate_hash_mismatch"
    if cert.guard_status not in ("PASS", "WARN"):
        return False, "guard_blocked"
    if not cert.semantic_verified or cert.gate3_fail_count or cert.gate3_stale_count:
        return False, "semantic_verification_failed_or_stale"
    if not cert.claim_audit_certified:
        return False, "claim_audit_uncertified"
    if cert.mode != "accepted":
        return False, "accepted_candidate_required"
    if project_revision_id is not None and cert.project_revision_id != project_revision_id:
        return False, "project_revision_mismatch"
    if evidence_digests is not None and cert.evidence_digests != evidence_digests:
        return False, "revision_evidence_mismatch"
    # Legacy callers can still check a trusted v8 attestation against a fingerprint.
    # Revision-aware checks always require the complete manifest.
    if (cert.issuer or cert.project_revision_id or cert.evidence_digests or cert.evidence_manifest_sha256
            or project_revision_id is not None or evidence_digests is not None):
        required = {"guard", "claim_audit", "baseline", "coverage", "gate3", "materialized_files", "compilation"}
        if (cert.issuer != _ISSUER or not cert.project_revision_id or not required <= cert.evidence_digests.keys()
                or cert.evidence_manifest_sha256 != _manifest(cert)
                or cert.evidence_digests["materialized_files"] != current.materialized_files_hash
                or cert.evidence_digests.get("rendered_pdf") != current.rendered_pdf_hash):
            return False, "invalid_evidence_manifest"
    return True, "verified"
