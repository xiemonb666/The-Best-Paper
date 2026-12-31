"""Inventory and inspect the final bytes of directory and ZIP exports."""

from __future__ import annotations

import json
import zipfile
from collections.abc import Iterable, Mapping
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from .anonymity import ExportMode, _safe_member, scan_export_bytes, scan_export_tree, validate_export_mode
from .evidence import canonical_json

EXPORT_MANIFEST = "EXPORT_MANIFEST.json"


def _receipt(files: Mapping[str, str], export_mode: ExportMode) -> bytes:
    """The digest of the receipt itself is necessarily external."""
    return canonical_json({
        "version": 1, "export_mode": export_mode,
        "algorithm": "sha256", "files": dict(files), "excluded": [EXPORT_MANIFEST],
    })


def _inventory(tree: Path) -> dict[str, str]:
    from paperstudio.patch.export import _check_links

    _check_links(tree.absolute())
    hashes = {}
    for path in tree.rglob("*"):
        _check_links(path)
        if path.is_dir():
            continue
        if not path.is_file():
            raise ValueError("Expected a regular export file")
        name = path.relative_to(tree).as_posix()
        if name != EXPORT_MANIFEST:
            hashes[name] = sha256(path.read_bytes()).hexdigest()
    return hashes


def verify_export_tree(tree: str | Path, *, project_dir: str | Path | None = None) -> dict:
    """Recheck bytes, additions and omissions using the exported inventory."""
    from paperstudio.patch.export import _read

    tree = Path(tree)
    data = _read(tree / EXPORT_MANIFEST)
    manifest = json.loads(data)
    export_mode = manifest.get("export_mode")
    validate_export_mode(export_mode)
    if data != _receipt(_inventory(tree), export_mode):
        raise ValueError("Export file inventory SHA-256 mismatch")
    if export_mode == "anonymous" and project_dir is not None:
        scan_export_tree(tree, project_dir=project_dir)
    return manifest


def finalize_export_tree(tree: Path, *, export_mode: ExportMode = "anonymous",
                         project_dir: str | Path | None = None) -> None:
    """Seal a private staging directory after the last report or PDF is added."""
    from paperstudio.patch.export import _write

    validate_export_mode(export_mode)
    _write(tree / EXPORT_MANIFEST, _receipt(_inventory(tree), export_mode))
    verify_export_tree(tree)
    if export_mode == "anonymous":
        scan_export_tree(tree, project_dir=project_dir)


def build_export_zip(files: Mapping[str, bytes], *, export_mode: ExportMode = "anonymous",
                     project_dir: str | Path | None = None, directories: Iterable[str] = ()) -> bytes:
    """Use neutral ZIP headers, including for private sidecars and source objects."""
    validate_export_mode(export_mode)
    names = {_safe_member(EXPORT_MANIFEST)}
    hashes = {}
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        def add(name: str, content: bytes):
            key = _safe_member(name)
            if key in names or "\\" in name:
                raise ValueError("Duplicate or invalid export member")
            names.add(key)
            archive.writestr(zipfile.ZipInfo(name), content, compress_type=zipfile.ZIP_DEFLATED)

        for directory in sorted(set(directories)):
            add(directory.rstrip("/") + "/", b"")
        for name, data in sorted(files.items()):
            add(name, data)
            hashes[name] = sha256(data).hexdigest()
        archive.writestr(zipfile.ZipInfo(EXPORT_MANIFEST), _receipt(hashes, export_mode),
                         compress_type=zipfile.ZIP_DEFLATED)
    payload = buf.getvalue()
    if export_mode == "anonymous":
        scan_export_bytes(payload, project_dir=project_dir)
    return payload
