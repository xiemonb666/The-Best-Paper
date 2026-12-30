"""Content identity for an ordered edit and the exact artifact it produced."""

from __future__ import annotations

from collections.abc import Mapping
from hashlib import sha256
import json
from typing import Any

from pydantic import BaseModel

from paperstudio.models import CandidateFingerprint, ReleaseCertificate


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


def verify_attestation(cert: ReleaseCertificate, current: CandidateFingerprint) -> tuple[bool, str]:
    """Validate a trusted issuer's release decision against a freshly computed identity."""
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
    return True, "verified"
