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

    def __init__(self, message: str, *, reason: str = "UNREADABLE") -> None:
        super().__init__(message)
        self.reason = reason


def validate_export_mode(export_mode: ExportMode) -> None:
    if export_mode not in ("anonymous", "private_audit"):
        raise ValueError("Expected anonymous or private_audit export mode")


_ABSOLUTE = re.compile(
    r"(?P<drive>(?<![A-Za-z0-9_])[A-Za-z]:[\\/])"
    r"|\\{2,}[?.]\\+(?:UNC\\+)?"
    r"|(?:(?<![\\\w])\\{2,}|(?<![/\w:])//)[\w.$-]+[\\/]+[^\s/\\]"
    r"|\bfile:(?:[/\\]|%2f)"
    r"|(?P<unix>(?<![\w./\\<])/(?:[\w.~@+-]+(?:/[\w.~@+-]+)+|"
    r"(?:users|home|tmp|root|private|var|opt|srv|mnt|volumes|etc|usr|media)(?=[/\s'\"\\]|$)))"
    r"|(?:^|[\s'\"=])~[/\\]"
    r"|\.paperproject\b",
    re.I,
)
_MATH_CONTROL = re.compile(r"[A-Za-z]:\\([A-Za-z]+|[,;:! ])")
_UNIX_ROOT_DIRS = {
    "users", "home", "tmp", "root", "private", "var", "opt", "srv",
    "mnt", "volumes", "etc", "usr", "media", "bin", "dev", "lib", "proc", "sys",
}
_MATH_UNICODE = re.compile(r"[\u0370-\u03ff\u2200-\u22ff\U0001d400-\U0001d7ff]")
_LATEX_SPACE_CMD = re.compile(
    r"~|\\(?:[,;:! \-]|space\b|quad\b|qquad\b|enspace\b|thinspace\b|allowbreak\b|hspace\*?\{[^{}]*\})"
)
_LATEX_STYLE_CMD = re.compile(
    r"\\(?:text(?:bf|it|rm|sf|tt|sc|normal)?|emph|mbox|hbox|underline|mathrm|mathbf|mathit)\s*\{([^{}]*)\}"
)
_LATEX_SWITCH_CMD = re.compile(
    r"\\(?:itshape|bfseries|rmfamily|sffamily|ttfamily|scshape|mdseries|upshape|slshape|normalfont|em|bf|it|rm|sf|tt|sc)\b"
)
_LATEX_COLOR_CMD = re.compile(r"\\textcolor\s*\{[^{}]*\}\s*\{([^{}]*)\}")
_MATH_ARGUMENT = re.compile(r"(?:\s*\([^()\\\r\n]*\)|\s*\{[^{}\\\r\n]*\}|\s+[^\W_]\b)")
_NEXT_CONTROL = re.compile(r"\\([A-Za-z]+)")
_IDENTIFIER = re.compile(
    r"\b(?P<key>user(?:[ _-]?name)?|host(?:[ _-]?name)?|computer[ _-]?name|machine(?:[ _-]?name)?|"
    r"project[ _-]?dir(?:ectory)?|userprofile|home_dir|working_directory)\s*['\"]?\s*[:=>]\s*"
    r"['\"]?[^\s'\"},]+"
    r"|\b(?:desktop|laptop)-[a-z0-9]{5,}\b", re.I,
)
_GLUED_MATH_KEY = re.compile(r"^[a-z]+[A-Z]$")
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


def _math_commands(text: str) -> set[int]:
    """Find control words after a colon without exempting entire math spans."""
    from paperstudio.docgraph.tex_projection import _STYLE, _SYMBOL
    from paperstudio.guard._syntax import scan, visible

    masked, _ = visible(text, markdown=False)
    positions = set()
    for start, stop in scan(masked).math_spans:
        for cmd in _MATH_CONTROL.finditer(masked, start, stop):
            if cmd[1] in (",", ";", ":", "!", " "):
                positions.add(cmd.start())
                continue
            argument = _MATH_ARGUMENT.match(masked, cmd.end(), stop)
            if not argument and cmd[1] not in _SYMBOL and cmd[1] not in _STYLE:
                continue
            end = argument.end() if argument else cmd.end()
            # Distinguish a following math operator from another path
            # component, including directories with spaces or parentheses.
            if end < stop and masked[end] == "\\":
                op = _NEXT_CONTROL.match(masked, end, stop)
                if op and op[1] not in _SYMBOL and op[1] not in _STYLE and not op[1].endswith("arrow"):
                    continue
                if op and masked.startswith(".", op.end()):
                    continue
            elif end < stop and masked[end] not in " \t\r\n{}()[]<>=^_+-*,;:|&":
                continue
            positions.add(cmd.start())
    return positions


def _is_math_slash_fraction(token: str) -> bool:
    """Exclude only compact PDF-flattened 2-segment math fractions like '/2J/σ'."""
    parts = [p for p in token.split("/") if p]
    if len(parts) != 2 or parts[0].casefold() in _UNIX_ROOT_DIRS:
        return False
    if any("." in p for p in parts):
        return False
    return any(_MATH_UNICODE.search(p) and len(p) <= 2 for p in parts) and all(len(p) <= 3 for p in parts)


def _has_local_path(text: str) -> bool:
    math_commands = None
    for match in _ABSOLUTE.finditer(text):
        if match["unix"] and _is_math_slash_fraction(match["unix"]):
            continue
        if not match["drive"] or not _MATH_CONTROL.match(text, match.start()):
            return True
        if math_commands is None:
            # Inspect unmasked comments, verbatim contents and all other paths.
            math_commands = _math_commands(text)
        if match.start() not in math_commands:
            return True
    return False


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


def _identity_text(text: str) -> str:
    """Normalize LaTeX formatting, inline braces, and invisible chars for sensitive-term matching."""
    cleaned = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    cleaned = _LATEX_SPACE_CMD.sub(" ", cleaned)
    cleaned = _LATEX_SWITCH_CMD.sub("", cleaned)
    for _ in range(5):
        unwrapped = _LATEX_COLOR_CMD.sub(r"\1", cleaned)
        unwrapped = _LATEX_STYLE_CMD.sub(r"\1", unwrapped)
        if unwrapped == cleaned:
            break
        cleaned = unwrapped
    # Replace remaining LaTeX command wrappers like \author{...} with a space, then drop plain grouping braces.
    cleaned = re.sub(r"\\[A-Za-z]+\*?\s*\{", " ", cleaned)
    cleaned = re.sub(r"(?<!\\)[{}]", "", cleaned)
    return re.sub(r"\s+", " ", cleaned)


def _has_identifier(text: str) -> bool:
    for m in _IDENTIFIER.finditer(text):
        key = m.group("key")
        if key and _GLUED_MATH_KEY.fullmatch(key):
            continue
        return True
    return False


def _leak(text: str, identities: re.Pattern | None) -> str | None:
    from .public_leaks import private_phrase_hits

    normalized = _normalized(text)
    if _has_local_path(normalized) or (text != normalized and _has_local_path(text)):
        return "local path"
    if _has_identifier(normalized) or (
        identities and (identities.search(normalized) or identities.search(_identity_text(normalized)))
    ):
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
        raise ExportLeak("Anonymous export blocked by unsafe archive path", reason="UNSAFE_PATH")
    return unicodedata.normalize("NFC", "/".join(parts)).casefold()


def _decode_text(data: bytes) -> str:
    """Keep non-ASCII path components intact, including BOM-less wide text."""
    if data.startswith((b"\xff\xfe\0\0", b"\0\0\xfe\xff")):
        return data.decode("utf-32")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    if b"\0" in data and re.search(rb"(?:[\x20-\x7e]\0){3,}|(?:\0[\x20-\x7e]){3,}", data):
        endian = "le" if data[1::2].count(0) > data[::2].count(0) else "be"
        return data.decode("utf-16-" + endian, errors="replace")
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


class _Scanner:
    def __init__(self, project_dir, sensitive_terms):
        self.identities = _identities(project_dir, sensitive_terms)
        self.remaining = _MAX_EXPANDED
        self.members = _MAX_MEMBERS
        self.at = "[redacted]"

    def text(self, text: str) -> None:
        if reason := _leak(text, self.identities):
            raise ExportLeak(f"Anonymous export blocked by {reason}", reason=reason.upper().replace(" ", "_"))

    def raw(self, data: bytes, *, binary: bool = False) -> None:
        from .public_leaks import private_phrase_hits

        if private_phrase_hits(data):
            raise ExportLeak("Anonymous export blocked by private phrase", reason="PRIVATE_PHRASE")
        if binary:
            # Inspect printable metadata without interpreting compressed
            # pixels or encoded fonts as paths.
            for run in re.finditer(rb"[\x20-\x7e]{5,}", data):
                self.text(run[0].decode("ascii"))
        else:
            self.text(_decode_text(data))
            # Mixed binary sidecars can contain narrow strings after a wide
            # header. Endianness detection must not hide those strings.
            if b"\0" in data and re.search(rb"[\x20-\x7e]{3,}", data):
                self.text(data.decode("utf-8-sig", "replace"))
        if binary and b"\0" in data:
            for run in re.finditer(rb"(?:(?:[\x20-\x7e]\x00){3,}|(?:\x00[\x20-\x7e]){3,})", data):
                self.text(run[0].replace(b"\0", b"").decode("ascii"))
            if data.startswith((b"\xff\xfe", b"\xfe\xff")):
                self.text(data.decode("utf-16", "replace"))

    def json(self, value: Any) -> None:
        if isinstance(value, dict):
            for key, field in value.items():
                self.text(key)
                if _private_key(key) and field:
                    raise ExportLeak("Anonymous export blocked by private metadata", reason="LOCAL_IDENTITY")
                self.json(field)
        elif isinstance(value, list):
            for field in value:
                self.json(field)
        elif isinstance(value, str):
            self.text(value)

    def pdf(self, data: bytes, depth: int) -> None:
        from ._pdf_scan import iter_pdf_parts

        container = self.at
        for kind, label, value in iter_pdf_parts(data):
            if kind == "file":
                self.inspect(label, value, depth + 1, parent=container)
            else:
                self.text(label)
                self.at = f"{container}#{label}"
                if isinstance(value, bytes):
                    self.raw(value)
                else:
                    self.text(value)
                if kind == "metadata" and _private_key(label) and value:
                    raise ExportLeak("Anonymous export blocked by private PDF metadata",
                                     reason="LOCAL_IDENTITY")
                if kind == "creator" or (kind == "metadata" and label.casefold() == "author"):
                    author = (_decode_text(value) if isinstance(value, bytes) else value).strip()
                    if author and not re.fullmatch(r"anonymous(?: authors?)?", author, re.I):
                        raise ExportLeak("Anonymous export blocked by PDF author metadata",
                                         reason="LOCAL_IDENTITY")
            self.at = container

    def archive(self, data: bytes, depth: int) -> None:
        container = self.at
        with zipfile.ZipFile(BytesIO(data)) as archive:
            end = len(data) - len(archive.comment) - 22
            if data[end:end + 4] != b"PK\x05\x06" or not data.startswith(b"PK"):
                raise ExportLeak("Anonymous export blocked by nonstandard ZIP envelope")
            if len(archive.infolist()) > self.members:
                raise ExportLeak("Anonymous export exceeds recursive inspection limits")
            self.raw(archive.comment)
            seen = set()
            for info in archive.infolist():
                self.at = container
                self.text(info.orig_filename)
                name = _safe_member(info.orig_filename)
                self.at = f"{container}!{info.orig_filename}"
                self.raw(info.comment)
                self.raw(info.extra, binary=True)
                # Local and central extra fields may have different bytes.
                name_size, extra_size = struct.unpack_from("<HH", data, info.header_offset + 26)
                start = info.header_offset + 30 + name_size
                self.raw(data[start:start + extra_size], binary=True)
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
                    self.inspect(info.filename, archive.read(info), depth + 1, parent=container)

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

    def inspect(self, name: str, data: bytes, depth: int = 0, *, parent: str = "") -> None:
        self.members -= 1
        self.remaining -= len(data)
        self.at = parent or "[redacted]"
        self.text(name)
        _safe_member(name)
        self.at = f"{parent}!{name}" if parent else name
        if self.members < 0 or self.remaining < 0 or depth > _MAX_DEPTH:
            raise ExportLeak("Anonymous export exceeds recursive inspection limits")
        suffix = Path(name).suffix.lower()
        try:
            if suffix == ".pdf" or (data.startswith(b"%PDF-") and suffix not in _ARCHIVES):
                self.pdf(data, depth)
            elif (suffix in _ARCHIVES or data.startswith((b"PK\x03\x04", b"PK\x05\x06"))
                    or zipfile.is_zipfile(BytesIO(data))):
                self.archive(data, depth)
            elif suffix == ".gz" or data.startswith(b"\x1f\x8b"):
                self.raw(data[:1024], binary=True)
                with gzip.GzipFile(fileobj=BytesIO(data)) as stream:
                    child = name[:-3] if suffix == ".gz" else name
                    self.inspect(child, stream.read(self.remaining + 1), depth + 1, parent=self.at)
            elif suffix in _UNSUPPORTED:
                raise ExportLeak("Anonymous export blocked by unsupported archive")
            elif data.startswith(b"\x89PNG\r\n\x1a\n"):
                self.png(data)
            elif data.startswith((b"\xff\xd8\xff", b"GIF87a", b"GIF89a")):
                self.raw(data, binary=True)
            elif suffix == ".json":
                # Decode all strings first. A JSON-escaped TeX command can
                # otherwise look exactly like the start of a UNC path.
                try:
                    value = json.loads(data, object_pairs_hook=_distinct_fields)
                except UnicodeDecodeError:
                    value = json.loads(_decode_text(data), object_pairs_hook=_distinct_fields)
                self.json(value)
            else:
                self.raw(data)
        except ExportLeak:
            raise
        except Exception:
            raise ExportLeak("Anonymous export contains an unreadable artifact") from None


def scan_export_bytes(artifact: str | bytes | None = None, data: bytes | None = None, *,
                      name: str | None = None,
                      project_dir: str | Path | None = None,
                      sensitive_terms: Iterable[str] = ()) -> dict[str, Any] | None:
    """Report on (name, data). Legacy bytes-first publication calls still raise on risk."""
    scanner = _Scanner(project_dir, sensitive_terms)
    if isinstance(artifact, bytes):
        if data is not None:
            raise TypeError("Multiple byte payloads supplied")
        scanner.inspect("bundle.zip" if name is None else name, artifact)
        return None
    if not isinstance(data, bytes):
        raise TypeError("Expected artifact bytes")
    if artifact is not None and name is not None:
        raise TypeError("Multiple artifact names supplied")
    if artifact is not None:
        name = artifact
    if name is None:
        scanner.inspect("bundle.zip", data)
        return None
    try:
        scanner.inspect(name, data)
    except ExportLeak as exc:
        status = "HOLD" if exc.reason == "UNREADABLE" else "BLOCK"
        return {"status": status, "reason": exc.reason, "at": scanner.at, "facts": {}}
    return {"status": "PASS", "reason": "CLEAN", "at": name, "facts": {}}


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
