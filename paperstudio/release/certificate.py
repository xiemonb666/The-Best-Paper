"""Replayable release decisions bound to a source snapshot and exact PDF bytes.

These are content hashes. Authenticating an issuer requires a trusted copy of
the certificate digest or a signature supplied by the distribution channel.
"""

from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from .evaluator import ReleaseEvaluation, ReleaseEvaluator
from .evidence import (
    DeliveryIdentity,
    EvidenceManifest,
    GateId,
    GateStatus,
    Sha256,
    canonical_json,
    sha256_bytes,
)


class ReleaseCertificateV11(BaseModel):
    """Include the evidence so an offline verifier can replay the decision."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    manifest_sha256: Sha256
    delivery_identity: DeliveryIdentity
    final_pdf_sha256: Sha256 | Literal[""]
    source_snapshot_sha256: Sha256
    gate_statuses: dict[GateId, GateStatus]
    blocking_gates: tuple[GateId, ...]
    stale_gates: tuple[GateId, ...]
    optimization_verified: bool
    manifest: EvidenceManifest
    certificate_sha256: Sha256

    @classmethod
    def issue(
        cls, manifest: EvidenceManifest, evaluation: ReleaseEvaluation
    ) -> "ReleaseCertificateV11":
        """Issue only an independently reproducible evaluator decision."""
        # Detach caller data and revalidate even unvalidated model_copy updates.
        snapshot = EvidenceManifest.model_validate_json(manifest.model_dump_json(warnings="error"))
        replay = ReleaseEvaluator().evaluate_digest(snapshot, evaluation.final_pdf_sha256)
        if evaluation != replay:
            raise ValueError("Release evaluation does not match the supplied evidence")
        return _bind(snapshot, replay)


def _bind(snapshot: EvidenceManifest, decision: ReleaseEvaluation) -> ReleaseCertificateV11:
    manifest_digest = sha256_bytes(canonical_json(snapshot.model_dump(mode="json")))
    if decision.manifest_sha256 != manifest_digest:
        raise ValueError("Release evaluation does not bind the evidence manifest")
    claims = {
        "manifest_sha256": manifest_digest,
        "delivery_identity": decision.delivery_identity,
        "final_pdf_sha256": decision.final_pdf_sha256,
        "source_snapshot_sha256": snapshot.source_snapshot_sha256,
        "gate_statuses": decision.gate_statuses,
        "blocking_gates": decision.blocking_gates,
        "stale_gates": decision.stale_gates,
        "optimization_verified": decision.optimization_verified,
    }
    return ReleaseCertificateV11(
        **claims,
        manifest=snapshot,
        certificate_sha256=sha256_bytes(canonical_json(claims)),
    )


def issue_release_certificate(
    manifest: EvidenceManifest, evaluation: ReleaseEvaluation
) -> ReleaseCertificateV11:
    return ReleaseCertificateV11.issue(manifest, evaluation)


def verify_certificate_against_artifact(
    cert: ReleaseCertificateV11 | Mapping[str, Any],
    artifact_bytes: bytes | None,
    source_snapshot_sha256: str,
) -> bool:
    """Check every claim against the supplied artifact, source and evidence.

    Only a certificate issued without a PDF can match a missing artifact.
    """
    if artifact_bytes is not None and (not isinstance(artifact_bytes, bytes) or not artifact_bytes):
        return False
    try:
        if isinstance(cert, ReleaseCertificateV11):
            cert = cert.model_dump(mode="json", warnings="error")
        certificate = ReleaseCertificateV11.model_validate(cert)
        pdf_digest = "" if artifact_bytes is None else sha256_bytes(artifact_bytes)
        if (
            certificate.source_snapshot_sha256 != source_snapshot_sha256
            or certificate.final_pdf_sha256 != pdf_digest
        ):
            return False
        replay = ReleaseEvaluator().evaluate(certificate.manifest, final_pdf_bytes=artifact_bytes)
        expected = _bind(certificate.manifest, replay)
        # Compare the original claims, so type coercion cannot conceal changes.
        return canonical_json(cert) == canonical_json(expected.model_dump(mode="json"))
    except (TypeError, ValueError, AttributeError, OverflowError):
        return False
