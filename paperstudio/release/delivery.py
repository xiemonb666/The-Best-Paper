"""Publish a self-contained release with exactly the evaluated source and PDF."""

import re
import unicodedata
from collections.abc import Mapping
from pathlib import Path
from tempfile import TemporaryDirectory

from .anonymity import ExportMode, validate_export_mode
from .certificate import ReleaseCertificateV11, verify_certificate_against_artifact
from .evidence import canonical_json, sha256_bytes
from .package import finalize_export_tree

_SourceFiles = Mapping[str, str | bytes]
_DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³])", re.I)


def _source_bytes(source_files: _SourceFiles) -> dict[str, bytes]:
    """Reject traversal and aliases even when unpacked on a different OS."""
    result: dict[str, bytes] = {}
    aliases: dict[str, str] = {}
    for name, contents in source_files.items():
        if not isinstance(name, str) or not isinstance(contents, (str, bytes)):
            raise TypeError("Source files must map relative names to text or bytes")
        parts = name.replace("\\", "/").split("/")
        for index, part in enumerate(parts, 1):
            if (
                not part
                or part.endswith((" ", "."))
                or re.search(r'[<>:"|?*\x00-\x1f]', part)
                or _DEVICE.fullmatch(part.split(".")[0].rstrip())
            ):
                raise ValueError(f"Unsafe source path: {name!r}")
            prefix = "/".join(parts[:index])
            key = unicodedata.normalize("NFC", prefix).casefold()
            if index != len(parts):
                prefix += "/"
            if aliases.setdefault(key, prefix) != prefix:
                raise ValueError(f"Colliding source path: {name!r}")
        path = "/".join(parts)
        if path in result:
            raise ValueError(f"Duplicate source path: {name!r}")
        result[path] = contents.encode("utf-8") if isinstance(contents, str) else contents
    return result


def _snapshot_digest(files: Mapping[str, bytes]) -> str:
    return sha256_bytes(canonical_json({name: sha256_bytes(data) for name, data in files.items()}))


def source_snapshot_sha256(source_files: _SourceFiles) -> str:
    """Hash the canonical map of relative POSIX names to SHA-256 file digests."""
    return _snapshot_digest(_source_bytes(source_files))


def deliver_release_bundle(
    output_dir: str | Path,
    certificate: ReleaseCertificateV11,
    compiled_pdf_bytes: bytes | None,
    source_files: _SourceFiles,
    *,
    export_mode: ExportMode = "anonymous",
) -> Path:
    """Stage a verified bundle and publish it into a new or empty directory."""
    validate_export_mode(export_mode)
    files = _source_bytes(source_files)
    certificate_bytes = canonical_json(certificate.model_dump(mode="json", warnings="error"))
    cert = ReleaseCertificateV11.model_validate_json(certificate_bytes)
    if not verify_certificate_against_artifact(cert, compiled_pdf_bytes, _snapshot_digest(files)):
        raise ValueError("Certificate does not verify against the supplied PDF and source files")
    # A newly computed source snapshot must not make an older visual or
    # anonymity audit valid for changed files under the same relative names.
    for gate, field in (("G11", "observed_sha256"), ("G9", "supplements")):
        evidence = cert.manifest.gates.get(gate)
        if not evidence or cert.gate_statuses[gate] != "PASS":
            continue
        digests = evidence.measurements.get(field, {})
        if not isinstance(digests, Mapping):
            raise ValueError(f"Invalid {gate} file evidence")
        for name, digest in digests.items():
            key = name.replace("\\", "/")
            if key in files and sha256_bytes(files[key]) != digest:
                raise ValueError(f"Stale {gate} evidence for {name}")

    output = Path(output_dir)
    if output.is_symlink() or (output.exists() and (not output.is_dir() or any(output.iterdir()))):
        raise FileExistsError("Release destination must be a new or empty directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=".release-") as staging:
        bundle = Path(staging) / "bundle"
        (bundle / "source").mkdir(parents=True)
        for name, data in files.items():
            path = bundle / "source" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)
        if compiled_pdf_bytes is not None:
            (bundle / "final.pdf").write_bytes(compiled_pdf_bytes)
        (bundle / "RELEASE_MANIFEST.json").write_bytes(
            canonical_json(cert.manifest.model_dump(mode="json"))
        )
        (bundle / "RELEASE_CERTIFICATE.json").write_bytes(certificate_bytes)
        if cert.delivery_identity != "SUBMISSION_READY":
            notice = (
                f"{cert.delivery_identity} — NOT SUBMISSION READY\n"
                f"Blocking gates: {', '.join(cert.blocking_gates) or 'none'}\n"
                f"Stale gates: {', '.join(cert.stale_gates) or 'none'}\n"
            )
            (bundle / "DRAFT_OR_UNVERIFIED_NOTICE.txt").write_bytes(notice.encode("utf-8"))

        # Scan and seal the exact verified bytes. Never rewrite a certified field
        # or the evaluated PDF to repair a privacy failure after issuance.
        finalize_export_tree(bundle, export_mode=export_mode)
        # Windows cannot rename a directory over an existing empty directory.
        if output.exists():
            output.rmdir()
        bundle.rename(output)
    return output
