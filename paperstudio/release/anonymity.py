"""Fail closed on identifying content before sharing immutable artifacts.

Generated metadata may be redacted. A finding in source, evidence or final
artifacts prevents publication without changing any of the reviewed bytes.
"""

from __future__ import annotations

import getpass
import gzip
import html
import json
import os
import re
import socket
import stat
import struct
import unicodedata
import zipfile
import zlib
from collections.abc import Iterable, Mapping
from io import BytesIO
from pathlib import Path
from typing import Any, Literal
from urllib.parse import unquote

ExportMode = Literal["anonymous", "private_audit"]


class ExportLeak(ValueError):
    """The public error must never quote the matched text or local filename."""


def validate_export_mode(export_mode: ExportMode) -> None:
    if export_mode not in ("anonymous", "private_audit"):
        raise ValueError("Expected anonymous or private_audit export mode")


_ABSOLUTE = re.compile(
    r"(?<![A-Za-z0-9_])[A-Za-z]:[\\/]"
    r"|\\{2,}[?.]\\+(?:UNC\\+)?"
    r"|(?:(?<![\\\w])\\{2,}|(?<![/\w:])//)[\w.$-]+[\\/]+[^\s/\\]"
    r"|\bfile:(?:[/\\]|%2f)"
    r"|(?<![\w./\\<])/(?:[\w.~@+-]+/[\w.~@+-]|"
    r"(?:users|home|tmp|root|private|var|opt|srv|mnt|volumes|etc|usr|media)(?=[/\s'\"\\]|$))"
    r"|(?:^|[\s'\"=])~[/\\]"
    r"|\.paperproject\b",
    re.I,
)
_IDENTIFIER = re.compile(
    r"\b(?:user(?:[ _-]?name)?|host(?:[ _-]?name)?|computer[ _-]?name|machine(?:[ _-]?name)?|"
    r"project[ _-]?dir(?:ectory)?|userprofile|home_dir|working_directory)\s*['\"]?\s*[:=>]\s*"
    r"['\"]?[^\s'\"},]+"
    r"|\b(?:desktop|laptop)-[a-z0-9]{5,}\b", re.I,
)
_PRIVATE_KEYS = {
    "username", "user", "hostname", "host", "computername", "machinename", "machine",
    "projectdir", "projectdirectory", "projectpath", "privatedir", "userprofile",
    "homedir", "cwd", "workingdirectory", "sourcedir", "outputdir", "workspaceroot",
    "localpath", "absolutepath", "compilerlog", "apikey", "accesstoken",
}
_ARCHIVES = {".zip", ".docx", ".xlsx", ".pptx", ".odt", ".ods", ".epub"}
_UNSUPPORTED = {".7z", ".rar", ".bz2", ".tar", ".tgz", ".xz", ".zst"}
_MAX_EXPANDED = 512 * 1024 * 1024
_MAX_MEMBERS = 10_000
_MAX_DEPTH = 6


def _private_key(key: str) -> bool:
    return re.sub(r"[-_\s]", "", key.casefold()) in _PRIVATE_KEYS


def _distinct_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ExportLeak("Anonymous export blocked by ambiguous JSON")
    return fields


def _identities(project_dir: str | Path | None, extra: Iterable[str]) -> re.Pattern | None:
    labels = {os.environ.get(key, "") for key in (
        "USER", "USERNAME", "LOGNAME", "HOSTNAME", "COMPUTERNAME",
    )}
    labels.add(socket.gethostname())
    try:
        labels.add(getpass.getuser())
    except (KeyError, OSError):
        pass
    if project_dir:
        leaf = str(project_dir).replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
        labels.add(str(project_dir))
        if leaf.lower().endswith(".paperproject"):
            labels.add(leaf)
    labels.update(extra)
    names = [re.escape(label.strip()) for label in labels if label.strip()]
    if project_dir and leaf:
        names.append(re.escape(leaf) + r"(?=[\\/])")
    return re.compile(r"(?<![^\W_])(?:" + "|".join(names) + r")(?![^\W_])", re.I) if names else None


def _normalized(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    for _ in range(3):
        decoded = html.unescape(unquote(text)) if "%" in text or "&" in text else text
        decoded = re.sub(
            r"\\u([a-fA-F0-9]{4})", lambda m: chr(int(m[1], 16)), decoded,
        ).replace("\\/", "/")
        if decoded == text:
            break
        text = decoded
    return text


def _leak(text: str, identities: re.Pattern | None) -> str | None:
    from .public_leaks import private_phrase_hits

    normalized = _normalized(text)
    if _ABSOLUTE.search(normalized) or (text != normalized and _ABSOLUTE.search(text)):
        return "local path"
    if _IDENTIFIER.search(normalized) or (identities and identities.search(normalized)):
        return "local identity"
    if private_phrase_hits(normalized.encode("utf-8", "replace")):
        return "private phrase"
    return None


def redact_metadata(data: Any, *, project_dir: str | Path | None = None,
                    sensitive_terms: Iterable[str] = ()) -> Any:
    """Return a detached JSON projection without local fields or diagnostics."""
    identities = _identities(project_dir, sensitive_terms)

    def clean(value):
        if isinstance(value, Mapping):
            return {
                k: clean(v) for k, v in value.items()
                if not isinstance(k, str) or not (_private_key(k) or _leak(k, identities))
            }
        if isinstance(value, (list, tuple)):
            return [clean(v) for v in value]
        if isinstance(value, str) and _leak(value, identities):
            return "[redacted]"
        return value

    return clean(data)


def _safe_member(name: str) -> str:
    parts = name.replace("\\", "/").removesuffix("/").split("/")
    if any(part in ("", ".", "..") or part.endswith((" ", "."))
           or ":" in part or any(ord(c) < 32 for c in part) for part in parts):
        raise ExportLeak("Anonymous export blocked by unsafe archive path")
    return unicodedata.normalize("NFC", "/".join(parts)).casefold()


class _Scanner:
    def __init__(self, project_dir, sensitive_terms):
        self.identities = _identities(project_dir, sensitive_terms)
        self.remaining = _MAX_EXPANDED
        self.members = _MAX_MEMBERS

    def text(self, text: str) -> None:
        if reason := _leak(text, self.identities):
            raise ExportLeak(f"Anonymous export blocked by {reason}")

    def raw(self, data: bytes, *, binary: bool = False) -> None:
        from .public_leaks import private_phrase_hits

        if private_phrase_hits(data):
            raise ExportLeak("Anonymous export blocked by private phrase")
        if binary:
            # Inspect printable metadata without interpreting compressed
            # pixels or encoded fonts as paths.
            for run in re.finditer(rb"[\x20-\x7e]{5,}", data):
                self.text(run[0].decode("ascii"))
        else:
            self.text(data.decode("utf-8-sig", "replace"))
        if b"\0" in data:
            for run in re.finditer(rb"(?:(?:[\x20-\x7e]\x00){3,}|(?:\x00[\x20-\x7e]){3,})", data):
                self.text(run[0].replace(b"\0", b"").decode("ascii"))
            if data.startswith((b"\xff\xfe", b"\xfe\xff")):
                self.text(data.decode("utf-16", "replace"))

    def json(self, value: Any) -> None:
        if isinstance(value, dict):
            for key, field in value.items():
                self.text(key)
                if _private_key(key) and field:
                    raise ExportLeak("Anonymous export blocked by private metadata")
                self.json(field)
        elif isinstance(value, list):
            for field in value:
                self.json(field)
        elif isinstance(value, str):
            self.text(value)

    def pdf(self, data: bytes) -> None:
        from pypdf import PdfReader
        from pypdf.generic import ByteStringObject, TextStringObject

        # Include direct literal strings in earlier document revisions.
        for match in re.finditer(rb"\(([^()\r\n]*)\)|%([^\r\n]*)", data):
            self.raw(match[1] or match[2] or b"", binary=True)
        if not re.search(rb"obj|stream|<<|/(?:Author|Creator|Metadata|Info)\b", data):
            # A short ASCII compiler diagnostic cannot have object metadata.
            if not data.startswith(b"%PDF-") or not data.isascii() or len(data) > 1024:
                raise ExportLeak("Anonymous export blocked by unreadable PDF")
            self.raw(data)
            return
        reader = PdfReader(BytesIO(data), strict=True)
        if reader.is_encrypted:
            raise ExportLeak("Anonymous export blocked by encrypted PDF")
        metadata = reader.metadata or {}
        author = str(metadata.get("/Author") or "").strip()
        if author and not re.fullmatch(r"anonymous(?: authors?)?", author, re.I):
            raise ExportLeak("Anonymous export blocked by PDF author metadata")
        for key, value in metadata.items():
            if _private_key(str(key).lstrip("/")) and value:
                raise ExportLeak("Anonymous export blocked by private PDF metadata")
            self.text(str(key).lstrip("/"))
            self.text(str(value))
        root = reader.trailer["/Root"]
        if "/Metadata" in root:
            xml = root["/Metadata"].get_data()
            self.raw(xml)
            from xml.etree import ElementTree

            creators = ElementTree.fromstring(xml).findall(".//{*}creator")
            for creator in creators:
                value = " ".join(" ".join(creator.itertext()).split())
                if value and not re.fullmatch(r"anonymous(?: authors?)?", value, re.I):
                    raise ExportLeak("Anonymous export blocked by PDF creator metadata")
        # Embedded files must not bypass archive inspection.
        if ("/Names" in root and "/EmbeddedFiles" in root["/Names"]) or "/AF" in root:
            raise ExportLeak("Anonymous export blocked by embedded PDF attachment")
        for page in reader.pages:
            self.text(page.extract_text() or "")
            for annotation in page.get("/Annots", []):
                item = annotation.get_object()
                if "/FS" in item or item.get("/Subtype") == "/FileAttachment":
                    raise ExportLeak("Anonymous export blocked by PDF attachment")
                for obj in (item, item["/A"] if "/A" in item else {}):
                    for value in obj.values():
                        if isinstance(value, TextStringObject):
                            self.text(value)
                        elif isinstance(value, ByteStringObject):
                            self.raw(value)

    def archive(self, data: bytes, depth: int) -> None:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            end = len(data) - len(archive.comment) - 22
            if data[end:end + 4] != b"PK\x05\x06" or not data.startswith(b"PK"):
                raise ExportLeak("Anonymous export blocked by nonstandard ZIP envelope")
            if len(archive.infolist()) > self.members:
                raise ExportLeak("Anonymous export exceeds recursive inspection limits")
            self.raw(archive.comment)
            seen = set()
            for info in archive.infolist():
                self.text(info.orig_filename)
                self.raw(info.comment)
                self.raw(info.extra, binary=True)
                # Local and central extra fields may have different bytes.
                name_size, extra_size = struct.unpack_from("<HH", data, info.header_offset + 26)
                start = info.header_offset + 30 + name_size
                self.raw(data[start:start + extra_size], binary=True)
                name = _safe_member(info.orig_filename)
                mode = stat.S_IFMT(info.external_attr >> 16)
                if (name in seen or mode not in (0, stat.S_IFDIR, stat.S_IFREG)
                        or info.flag_bits & 1 or info.file_size > self.remaining):
                    raise ExportLeak("Anonymous export blocked by unsafe or oversized ZIP")
                seen.add(name)
                if info.is_dir():
                    self.members -= 1
                    if info.file_size:
                        raise ExportLeak("Anonymous export blocked by data in a ZIP directory")
                else:
                    self.inspect(info.filename, archive.read(info), depth + 1)

    def png(self, data: bytes) -> None:
        """Read text and compressed metadata without decoding the pixel stream."""
        cursor = 8
        while cursor + 12 <= len(data):
            size, kind = struct.unpack_from(">I4s", data, cursor)
            end = cursor + 12 + size
            if end > len(data):
                raise ExportLeak("Anonymous export blocked by truncated PNG chunk")
            chunk = data[cursor + 8:end - 4]
            if kind == b"zTXt" or kind == b"iTXt":
                keyword, rest = chunk.split(b"\0", 1)
                self.raw(keyword)
                compressed = kind == b"zTXt" or rest[0] == 1
                if kind == b"iTXt":
                    language, translated, rest = rest[2:].split(b"\0", 2)
                    self.raw(language)
                    self.raw(translated)
                else:
                    rest = rest[1:]
                if compressed:
                    decoder = zlib.decompressobj()
                    rest = decoder.decompress(rest, min(self.remaining, 16 << 20) + 1)
                    if not decoder.eof or len(rest) > self.remaining:
                        raise ExportLeak("Anonymous export blocked by oversized image metadata")
                    self.remaining -= len(rest)
                self.raw(rest)
            elif kind not in (b"IDAT", b"IHDR", b"PLTE", b"IEND"):
                self.raw(chunk, binary=kind != b"tEXt")
            cursor = end
            if kind == b"IEND":
                break
        self.raw(data[cursor:], binary=True)

    def inspect(self, name: str, data: bytes, depth: int = 0) -> None:
        self.members -= 1
        self.remaining -= len(data)
        if self.members < 0 or self.remaining < 0 or depth > _MAX_DEPTH:
            raise ExportLeak("Anonymous export exceeds recursive inspection limits")
        self.text(name)
        _safe_member(name)
        suffix = Path(name).suffix.lower()
        try:
            if (suffix in _ARCHIVES or data.startswith((b"PK\x03\x04", b"PK\x05\x06"))
                    or zipfile.is_zipfile(BytesIO(data))):
                self.archive(data, depth)
            elif suffix == ".gz" or data.startswith(b"\x1f\x8b"):
                self.raw(data[:1024], binary=True)
                with gzip.GzipFile(fileobj=BytesIO(data)) as stream:
                    self.inspect(name.removesuffix(".gz"), stream.read(self.remaining + 1), depth + 1)
            elif suffix in _UNSUPPORTED:
                raise ExportLeak("Anonymous export blocked by unsupported archive")
            elif data.startswith(b"\x89PNG\r\n\x1a\n"):
                self.png(data)
            elif data.startswith((b"\xff\xd8\xff", b"GIF87a", b"GIF89a")):
                self.raw(data, binary=True)
            elif suffix == ".pdf" or data.startswith(b"%PDF-"):
                self.pdf(data)
            elif suffix == ".json":
                # Decode all strings first. A JSON-escaped TeX command can
                # otherwise look exactly like the start of a UNC path.
                self.json(json.loads(data, object_pairs_hook=_distinct_fields))
            else:
                try:
                    data.decode("utf-8")
                except UnicodeDecodeError:
                    self.raw(data, binary=True)
                else:
                    self.raw(data)
        except ExportLeak:
            raise
        except Exception:
            raise ExportLeak("Anonymous export contains an unreadable artifact") from None


def scan_export_bytes(data: bytes, *, name: str = "bundle.zip",
                      project_dir: str | Path | None = None,
                      sensitive_terms: Iterable[str] = ()) -> None:
    """Inspect a complete artifact, raising ExportLeak without quoting any secret."""
    _Scanner(project_dir, sensitive_terms).inspect(name, data)


def scan_export_tree(tree: Path, *, project_dir: str | Path | None = None,
                     sensitive_terms: Iterable[str] = ()) -> None:
    from paperstudio.patch.export import _check_links

    scanner = _Scanner(project_dir, sensitive_terms)
    _check_links(tree.absolute())
    if not tree.is_dir():
        raise ExportLeak("Missing anonymous export directory")
    for path in tree.rglob("*"):
        _check_links(path)
        name = path.relative_to(tree).as_posix()
        scanner.text(name)
        if not path.is_dir():
            if not path.is_file() or path.stat().st_size > scanner.remaining:
                raise ExportLeak("Anonymous export contains an unsupported file")
            scanner.inspect(name, path.read_bytes())
