"""Inspect the distributable tree and the actual bytes of nested anonymous exports."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
from zipfile import ZipFile

import pytest

from paperstudio.release import public_leaks
from paperstudio.release.anonymity import ExportLeak, scan_export_bytes
from paperstudio.release.package import build_export_zip
from paperstudio.server.app import build_review_bundle_bytes
from paperstudio.service import PaperStudioService


_LOCAL = re.compile(
    rb"(?<![a-z0-9_])[a-z]:[\\/]+[a-z0-9_.~-]"
    rb"|(?<![a-z0-9_])/(?:users|home|private|tmp|var|volumes|srv|mnt|opt|root|media|etc|usr|workspace|workspaces)/[a-z0-9_.~-]"
    rb"|(?<![\w\\])\\{2}[\w.$-]+\\[\w.$-]{2,}[\\/]"
    rb"|(?<![\w\\])\\{4}[\w.$-]+\\{2}[\w.$-]+\\{2}"
    rb"|(?<![\w\\])\\{2,}[\w.-]+\\{1,2}(?:users|share|public|documents|admin\$)[\\/]"
    rb"|\bfile:/{3}[^/\s]",
    re.I,
)


def _inspect(raw):
    text = raw.replace(b"\0", b"")
    # Compressed assets can contain a random drive prefix. Accept even a
    # one-letter file name in text, but require a plausible end or continuation
    # after that letter in binary streams (including embedded wide strings).
    for match in _LOCAL.finditer(text):
        tail = text[match.end():match.end() + 1]
        if not tail or 32 <= tail[0] <= 126 or tail.isspace():
            return "local path"
        # Also recognize a UTF-8 filename immediately after the first letter.
        try:
            text.decode("utf-8")
        except UnicodeDecodeError:
            continue
        return "local path"
    if public_leaks.private_phrase_hits(raw):
        return "private content"
    return None


def test_distributable_sources_and_fixtures_are_portable():
    root = Path(__file__).resolve().parents[1]
    files = [root / "AUTHOR_BRIEF_V12.md"]
    for folder in ("paperstudio", "tests"):
        files.extend(p for p in (root / folder).rglob("*")
                     if p.is_file() and "__pycache__" not in p.parts)
    findings = {}
    for path in files:
        name = path.relative_to(root).as_posix()
        if reason := _inspect(name.encode()) or _inspect(path.read_bytes()):
            findings[name] = reason
    assert not findings


def test_opaque_signatures_match_without_shipping_the_forbidden_text(monkeypatch):
    # Inject a different synthetic fingerprint, never the embargoed material.
    sample = b"graph ordering with sparse offsets"
    digest = sha256(sample).hexdigest()
    monkeypatch.setitem(public_leaks._SIGNATURES, len(sample), {digest})
    assert _inspect(sample.replace(b" ", b"\r\n").upper()) == "private content"
    assert _inspect(sample.replace(b"sparse", b"dense")) is None
    nested = build_export_zip({"report.md": sample}, export_mode="private_audit")
    with pytest.raises(ExportLeak, match="private phrase"):
        build_export_zip({"attachments.zip": nested})


@pytest.mark.parametrize("root", ["home", "Users", "tmp", "mnt", "srv"])
def test_personal_path_detection_and_relative_neighbors(root):
    relative = f"{root}/synthetic/report".encode()
    assert _inspect(b"/" + relative) == "local path"
    assert _inspect(b"notes/" + relative) is None
    assert _inspect(b"V:" + b"/" + relative) == "local path"
    assert _inspect((b"\\" * 2) + b"node" + b"\\share\\report") == "local path"
    unc = (b"\\" * 2) + b"machine" + b"\\archive\\paper"
    assert _inspect(unc) == _inspect(unc.replace(b"\\", b"\\\\")) == "local path"


def test_real_anonymous_review_bundle_is_recursively_clean(tmp_path):
    src = tmp_path / "draft.tex"
    src.write_bytes(b"\\section{Simulation}\nThe jobs occupy distinct slots.\n")
    service = PaperStudioService()
    project = service.open_project(src, project_dir=tmp_path / "ConfidentialDirectory.paperproject")
    name, data = build_review_bundle_bytes(service, project.id)
    assert "ConfidentialDirectory" not in name
    scan_export_bytes(data, project_dir=project.project_dir, sensitive_terms=["ConfidentialDirectory"])
    with ZipFile(BytesIO(data)) as bundle:
        for member in bundle.namelist():
            assert not _inspect(bundle.read(member)), member
