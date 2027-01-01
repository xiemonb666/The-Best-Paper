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

from paperstudio.patch.export import PUBLIC_TEXT_EXTENSIONS, _PUBLIC_EXTENSIONS, anonymous_source_suffix

ExportMode = Literal["anonymous", "private_audit"]


class ExportLeak(ValueError):
    """The public error must never quote the matched text or local filename."""

    def __init__(self, message: str, *, reason: str = "UNREADABLE") -> None:
        super().__init__(message)
        self.reason = reason


def validate_export_mode(export_mode: ExportMode) -> None:
    if export_mode not in ("anonymous", "private_audit"):
        raise ValueError("Expected anonymous or private_audit export mode")


_UNIX_WORD = r"(?:[\w.~@+&#!%'=,;:^*?$\u2013\u2014\-]|\\[&%#$ _{}]|\([^()/\r\n]*\)|\[[^\]/\r\n]*\])+"
_ABSOLUTE = re.compile(
    r"(?P<drive>(?<![A-Za-z0-9_])[A-Za-z]:[\\/])"
    r"|\\{2,}[?.]\\+(?:UNC\\+)?"
    r"|(?:(?<![\\\w])\\{2,}|(?<![/\w:])//)[\w.$-]+[\\/]+[^\s/\\]"
    r"|\bfile:(?:[/\\]|%2f)"
    r"|(?P<unix>(?<![\w./\\])/(?:" + _UNIX_WORD + r"(?:[ \t]+" + _UNIX_WORD + r")*(?:/[\w.~@+-]+)+|"
    r"(?:users|home|tmp|root|private|var|opt|srv|mnt|volumes|etc|usr|media)(?=[/\s'\"\\]|$)))"
    r"|(?:^|[\s'\"=])~[/\\]"
    r"|\.paperproject\b",
    re.I,
)
_VERB = re.compile(r"\\verb\*?(?P<sep>[^\sA-Za-z])(?P<body>[^\r\n]*?)(?P=sep)")
_MATH_CONTROL = re.compile(r"[A-Za-z]:\\([A-Za-z]+|[,;:! ]|\|(?=[^|\r\n]+\\\|))")
_UNIX_ROOT_DIRS = {
    "users", "home", "tmp", "root", "private", "var", "opt", "srv",
    "mnt", "volumes", "etc", "usr", "media", "bin", "dev", "lib", "proc", "sys",
}
_MATH_UNICODE = re.compile(r"[\u0370-\u03ff\u2200-\u22ff\U0001d400-\U0001d7ff]")
# Plus and minus are valid filename characters too. Only single variables
# or numbers joined by operators can qualify for the balanced-math exception.
_OPERAND = r"(?:[^\W\d_]|\d+(?:\.\d+)?)"
_RATIO = rf"/{_OPERAND}(?:[ \t]*[+*/=&,;^-][ \t]*{_OPERAND})+[+.-]?"
_DIVISION = re.compile(r"(?<=[\w)\]}|])\s*(?P<slash>" + _RATIO + r")(?![\w./])")
_COMMENT_JOIN = re.compile(r"(?<!\\)%[^\r\n]*(?:\r\n?|\n)[ \t]*")
_DIMENSION = r"[+-]?\s*(?:\d+(?:[.,]\d*)?|[.,]\d+)\s*(?:true\s*)?(?:pt|pc|in|bp|cm|mm|dd|cc|sp|em|ex|mu)"
_LATEX_SPACE_CMD = re.compile(
    r"~|\\(?:[,;:! \-]|(?:space|quad|qquad|enspace|thinspace|allowbreak)(?![A-Za-z])"
    r"|(?:hspace\*?|hskip|kern|mkern|mskip)\s*(?:\{[^{}]*\}|" + _DIMENSION + r"))"
)
_LATEX_WRAPPER = re.compile(
    r"\\(?:text(?:bf|it|rm|sf|tt|sc|normal)?|emph|mbox|hbox|underline|mathrm|mathbf|mathit"
    r"|(?:makebox|framebox)(?:\s*\[[^\]]*\]){0,2}"
    r"|raisebox\s*\{[^{}]*\}(?:\s*\[[^\]]*\]){0,2}|textcolor\s*\{[^{}]*\})\s*(?=\{)"
)
_LATEX_SWITCH_CMD = re.compile(
    r"\\(?:itshape|bfseries|rmfamily|sffamily|ttfamily|scshape|mdseries|upshape|slshape|normalfont|"
    r"relax|ignorespaces|em|bf|it|rm|sf|tt|sc)(?![A-Za-z])"
)
_TEXT_ESCAPE = re.compile(r"\\text(underscore|asciitilde|asciicircum|backslash|bar)(?![A-Za-z])(?:\{\})?")
_TEXT_CHAR = {"underscore": "_", "asciitilde": "~", "asciicircum": "^", "backslash": "\\", "bar": "|"}
_TEX_CHAR = re.compile(
    r"""\\(?:char|symbol)\s*(?:\{\s*(?P<braced>"[0-9a-fA-F]{1,6}|'[0-7]{1,7}|\d{1,7})\s*\}"""
    r"""|(?P<number>"[0-9a-fA-F]{1,6}|'[0-7]{1,7}|\d{1,7})[ \t]?|"""
    r"\x60\\?(?P<literal>.))|\^\^(?P<hex>[0-9a-fA-F]{2})"
)
_EMAIL = re.compile(r"(?<![\w.+%-])[\w.+%-]+@(?:[\w-]+\.)+[^\W\d_]{2,}\b")
_BYLINE_MACROS = (
    r"@?authors?|byline|pdfauthor|authorname|authorrunning|runningauthor|shortauthors?|icmlauthor|"
    r"icmlcorrespondingauthor|IEEEauthorblock[NA]|email|ead|affil(?:iations?)?|institute|institution|"
    r"icmlaffiliation|address|curraddr|urladdr|corref|cortext"
)
_CONTACT_PROSE = re.compile(
    r"\b(?:corresponding\s+author|correspondence(?:\s+to)?|author\s+contact|contact\s+author|"
    r"contact(?:\s+at|\s+info(?:rmation)?|\s+details)?|current\s+address|present\s+address|"
    r"e-?mail(?:\s+address)?|work\s+done\s+(?:while|at)|authored\s+by|written\s+by)\s*[:\-]\s*(?P<value>[^\r\n.;!?]+)",
    re.I,
)
_THANKS_OR_FOOTNOTE = re.compile(r"\\(?:thanks|footnote|footnotetext)\*?\s*(?=[{\[])", re.I)
_NEUTRAL_FUNDING = re.compile(
    r"\b(?:grant|funding|funded|supported\s+by|award|fellowship|contract|anonymous)\b", re.I
)
_PERSON_OR_ORG_CUE = re.compile(
    r"\b(?:corresponding|correspondence|contact|author|university|institute|laboratory|lab\b|"
    r"college|department|dept\.|corp\.|inc\.|research\s+center|street|avenue|road|blvd\.|"
    r"campus|building|box\s+\d+|orcid|github\.com|linkedin\.com|twitter\.com|x\.com|homepage|"
    r"http://|https://|www\.)\b",
    re.I,
)
_AUTHOR = re.compile(
    r"\\(?P<command>" + _BYLINE_MACROS + r")\*?\s*(?=[{\[])"
    # A zero-argument definition may itself store the author or affiliation.
    r"|\\(?:newcommand|renewcommand|providecommand)\*?\s*\{\s*\\(?:" + _BYLINE_MACROS + r")\s*\}\s*"
    r"(?:\[0\]\s*)?(?=\{)"
    r"|(?P<metadata>\bpdf(?P<key>author|creator|subject)\s*=\s*)"
    r"|(?P<pdfinfo>\\(?:pdfinfo|pdfextension\s+info|pdfvariable\s+info)\s*)(?=\{)"
    r"|(?P<luainfo>\bpdf\.setinfo\s*\(\s*)"
    r"|^[ \t]*(?:%+[ \t]*)?(?:authors?|affiliations?|byline|email)[ \t]*:[ \t]*(?P<yaml>[^\r\n]*)", re.I | re.M,
)
_ARGUMENT_GAP = re.compile(r"(?:\s|%[^\r\n]*(?:\r\n?|\n))*")
_PDF_AUTHOR_TOKENS = re.compile(r"\\.|[,{}\]%]")
_PDF_OPTION = re.compile(r"\\(?:usepackage|RequirePackage|documentclass|LoadClass)\s*(?=\[)")
_PDF_INFO = re.compile(r"\\(?:pdfinfo|pdfextension\s+info|pdfvariable\s+info)\s*(?=\{)", re.I)
_PDF_INFO_KEY = re.compile(r"/([A-Za-z]+)(?=[\s(<{/\[]|$)\s*")
_PDF_LITERAL_TOKEN = re.compile(r"\\.|[()]")
_TEX_CREATOR = re.compile(r"(?:(?:pdf|xe|lua)?(?:la)?tex)(?: with hyperref)?", re.I)
_ANONYMOUS = re.compile(r"anonymous(?:\s+(?:authors?|submission|affiliation|institut(?:e|ion)))?", re.I)
_AFFILIATION_INDICES = re.compile(r"\d+(?:\s*,\s*\d+)*")
_MATH_ARGUMENT = re.compile(r"(?:\s*\([^()\\\r\n]*\)|\s*\{[^{}\\\r\n]*\}|\s+[^\W_]\b)")
_NEXT_CONTROL = re.compile(r"\\([A-Za-z]+|.)")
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
    """Mark only specific operator offsets inside visible, balanced math."""
    from paperstudio.docgraph.tex_projection import _STYLE, _SYMBOL
    from paperstudio.guard._syntax import scan, visible

    masked, _ = visible(text, markdown=False)

    def path_continues(end: int, stop: int) -> bool:
        # An unknown control or a filename extension can signal the next
        # component of a path, even after something that resembles math.
        op = _NEXT_CONTROL.match(masked, end, stop)
        if not op:
            return False
        return masked.startswith(".", op.end()) or (
            op[1] not in _SYMBOL and op[1] not in _STYLE and not op[1].endswith("arrow")
        )

    positions = set()
    for start, stop in scan(masked).math_spans:
        for division in _DIVISION.finditer(masked, start, stop):
            if not path_continues(division.end(), stop):
                positions.add(division.start("slash"))
        for cmd in _MATH_CONTROL.finditer(masked, start, stop):
            if cmd[1] in (",", ";", ":", "!", " ", "|"):
                positions.add(cmd.start())
                continue
            argument = _MATH_ARGUMENT.match(masked, cmd.end(), stop)
            if not argument and cmd[1] not in _SYMBOL and cmd[1] not in _STYLE:
                continue
            end = argument.end() if argument else cmd.end()
            if end < stop and masked[end] == "\\":
                if path_continues(end, stop):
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
    if "." in token or " " in token or "\t" in token:
        return False
    return any(_MATH_UNICODE.search(p) and len(p) <= 2 for p in parts) and all(len(p) <= 3 for p in parts)


def _has_local_path(text: str) -> bool:
    # A verbatim delimiter such as "_" or "." can obscure the token boundary.
    # Its literal contents never qualify for the visible-math exceptions.
    if any(_ABSOLUTE.search(m["body"]) for m in _VERB.finditer(text)):
        return True
    math_commands = None
    info_keys = None
    for match in _ABSOLUTE.finditer(text):
        if match["unix"]:
            if "(" in match["unix"]:
                # Adjacent entries such as /Title(Study)/Author(Anonymous)
                # are PDF syntax. Paths inside their values still count.
                if info_keys is None:
                    info_keys = _pdf_info_key_offsets(text)
                if match.start() in info_keys:
                    continue
            if _is_math_slash_fraction(match["unix"]):
                continue
            if not re.fullmatch(_RATIO, match["unix"]):
                return True
        elif not (match["drive"] and _MATH_CONTROL.match(text, match.start())):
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
    # Spacing commands can separate letters or replace a word boundary.
    # Keep both outer boundaries and every non-space character in the name.
    names = [
        r"\s*".join(re.escape(ch) for ch in unicodedata.normalize("NFKC", label) if not ch.isspace())
        for label in labels if label.strip()
    ]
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
    return unicodedata.normalize("NFKC", text)


def _tex_char(match: re.Match) -> str:
    if match["literal"]:
        return match["literal"]
    number = match["number"] or match["braced"] or '"' + match["hex"]
    radix = {'"': 16, "'": 8}.get(number[0], 10)
    code = int(number if radix == 10 else number[1:], radix)
    return chr(code) if code <= 0x10FFFF else match[0]


def _identity_text(text: str, *, join_comments: bool = True) -> str:
    """Normalize LaTeX formatting, inline braces, and invisible chars for sensitive-term matching."""
    cleaned = "".join(ch for ch in unicodedata.normalize("NFKC", text) if unicodedata.category(ch) != "Cf")
    if join_comments:
        cleaned = _COMMENT_JOIN.sub("", cleaned)
    cleaned = _TEX_CHAR.sub(_tex_char, cleaned)
    cleaned = _LATEX_SPACE_CMD.sub(" ", cleaned)
    cleaned = _LATEX_SWITCH_CMD.sub("", cleaned)
    cleaned = _TEXT_ESCAPE.sub(lambda match: _TEXT_CHAR[match[1]], cleaned)
    cleaned = _LATEX_WRAPPER.sub("", cleaned)
    # Replace remaining LaTeX command wrappers like \author{...} with a space, then drop plain grouping braces.
    cleaned = re.sub(r"\\[A-Za-z]+\*?\s*\{", " ", cleaned)
    cleaned = re.sub(r"(?<!\\)[{}]", "", cleaned)
    cleaned = re.sub(r"\\([%#$&_{}@])", r"\1", cleaned)
    return unicodedata.normalize("NFKC", re.sub(r"\s+", " ", cleaned))


def _email(text: str) -> bool:
    if "@" not in text:
        return False
    return bool(_EMAIL.search(re.sub(r"(?<![ \t])[ \t]+(?=[@.])|(?<=[@.])[ \t]+", "", text)))


def _pdf_author_value(source: str, pos: int) -> str | None:
    """Read one hyperref key value without mistaking nested groups for its end."""
    from paperstudio.ingest.latex import _group

    depth = 0
    for token in _PDF_AUTHOR_TOKENS.finditer(source, pos):
        if token[0] == "{":
            depth += 1
        elif token[0] == "}" and depth:
            depth -= 1
        elif not depth and token[0] in (",", "}", "%"):
            return source[pos:token.start()]
        elif not depth and token[0] == "]":
            # In \hypersetup{...} a literal ] is part of the name. Only
            # the actual closing delimiter of a package option ends it.
            for option in _PDF_OPTION.finditer(source, 0, pos):
                group = _group(source, option.end(), "[")
                if group and group[1] == token.end():
                    return source[pos:token.start()]
            return None
    return None if depth else source[pos:]


def _identifying_value(value: str, key: str = "") -> bool:
    name = _identity_text(value).strip(" \t'\"")
    if key.casefold() == "creator" and _TEX_CREATOR.fullmatch(name):
        return False
    return bool(name and not _ANONYMOUS.fullmatch(name))


def _pdf_info_fields(body: str):
    """Read pdfTeX dictionary entries without treating string contents as keys."""
    pos = 0
    while key := _PDF_INFO_KEY.search(body, pos):
        start = key.end()
        pos = start
        value = None
        if body.startswith("(", start):
            depth = 1
            for token in _PDF_LITERAL_TOKEN.finditer(body, start + 1):
                if token[0] == "(":
                    depth += 1
                elif token[0] == ")":
                    depth -= 1
                    if not depth:
                        value = body[start + 1:token.start()]
                        pos = token.end()
                        break
        elif body.startswith("<", start):
            end = body.find(">", start + 1)
            if end != -1:
                try:
                    value = _decode_text(bytes.fromhex(body[start + 1:end]))
                    pos = end + 1
                except ValueError:
                    pass
        yield key, value


def _pdf_info_key_offsets(text: str) -> set[int]:
    from paperstudio.ingest.latex import _group

    offsets = set()
    for cmd in _PDF_INFO.finditer(text):
        if group := _group(text, cmd.end()):
            offsets.update(cmd.end() + 1 + key.start() for key, value in _pdf_info_fields(group[0])
                           if value is not None)
    return offsets


def _pdf_info_has_byline(body: str) -> bool:
    for key, value in _pdf_info_fields(body):
        if key[1].casefold() in {"author", "creator", "subject"} and (
            value is None or _identifying_value(value, key[1])
        ):
            return True
    return False


def _has_contact_prose(text: str) -> bool:
    for match in _CONTACT_PROSE.finditer(text):
        value = _identity_text(match.group("value")).strip(" \t'\".,;:")
        if value and not _ANONYMOUS.fullmatch(value) and not re.fullmatch(r"(?:redacted|withheld|omitted|none|n/?a|tbd)", value, re.I):
            return True
    return False


def _has_byline(text: str) -> bool:
    from paperstudio.ingest.latex import _group

    # Inspect comments too. A prior byline in a commented-out section is
    # just as recoverable from the source as the rendered byline.
    normalized = _normalized(text)
    for source in (normalized, _COMMENT_JOIN.sub("", text)) if "%" in text else (normalized,):
        if _has_contact_prose(source) or _has_contact_prose(_identity_text(source)):
            return True
        for note in _THANKS_OR_FOOTNOTE.finditer(source):
            pos = note.end()
            if source.startswith("[", pos):
                opt = _group(source, pos, "[")
                pos = opt[1] if opt else pos
            group = _group(source, _ARGUMENT_GAP.match(source, pos).end())
            if group:
                plain = _identity_text(group[0]).strip(" \t'\"")
                if plain and not _ANONYMOUS.fullmatch(plain):
                    if _has_contact_prose(plain) or (_PERSON_OR_ORG_CUE.search(plain) and not _NEUTRAL_FUNDING.search(plain)):
                        return True
        for match in _AUTHOR.finditer(source):
            value = match["yaml"]
            pos = match.end()
            if value is not None:
                if not value and re.match(r"\r?\n(?:[ \t]+\S|-[ \t])", source[pos:]):
                    return True
            elif match["metadata"]:
                value = _pdf_author_value(source, pos)
                if value is None:
                    return True
            elif match["pdfinfo"]:
                group = _group(source, pos)
                if not group or _pdf_info_has_byline(group[0]):
                    return True
                continue
            elif match["luainfo"]:
                # Inspect LuaTeX pdf.setinfo("...") or pdf.setinfo([[...]]) strings.
                rest = source[pos:]
                if rest.startswith("[["):
                    end = rest.find("]]", 2)
                    body = rest[2:end] if end != -1 else rest[2:]
                elif rest[:1] in ("'", '"'):
                    q = rest[0]
                    end = rest.find(q, 1)
                    body = rest[1:end] if end != -1 else rest[1:]
                else:
                    body = rest[:256]
                if not body or _pdf_info_has_byline(body):
                    return True
                continue
            else:
                if source.startswith("[", pos):
                    optional = _group(source, pos, "[")
                    if not optional:
                        return True
                    short, pos = optional
                    short = _identity_text(short).strip(" \t'\"")
                    # Some author packages use this slot for affiliation numbers.
                    if short and not (_AFFILIATION_INDICES.fullmatch(short) or _ANONYMOUS.fullmatch(short)):
                        return True
                group = _group(source, _ARGUMENT_GAP.match(source, pos).end())
                if not group:
                    return True
                if (match["command"] or "").casefold() == "icmlaffiliation":
                    # ICML uses the first argument as a cross-reference label.
                    group = _group(source, _ARGUMENT_GAP.match(source, group[1]).end()) or group
                value = group[0]
            if _identifying_value(value, match["key"] or ""):
                return True
    return False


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
    if _has_identifier(normalized) or _email(normalized) or (identities and identities.search(normalized)):
        return "local identity"
    # A TeX comment may start with hexadecimal digits and be mistaken for
    # a percent-encoded URI. Project the unquoted and original text separately.
    projections = [(normalized, True)]
    if "%" in text:
        projections.append((text, False))
        if text != normalized:
            projections.append((text, True))
    for source, join in projections:
        projected = _identity_text(source, join_comments=join)
        if _email(projected) or (identities and identities.search(projected)):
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
    if b"\0" in data and (re.search(rb"(?:[\x20-\x7e]\0){3,}|(?:\0[\x20-\x7e]){3,}", data)
                          or max(data.count(b"/\0"), data.count(b"\0/")) >= 2):
        endian = "le" if data[1::2].count(0) > data[::2].count(0) else "be"
        return data.decode("utf-16-" + endian, errors="replace")
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


class _Scanner:
    def __init__(self, project_dir, sensitive_terms, *, publication=False):
        self.identities = _identities(project_dir, sensitive_terms)
        self.multibyte_identity = bool(self.identities and not self.identities.pattern.isascii())
        self.publication = publication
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
            decoded = _decode_text(data)
            self.text(decoded)
            # Some GBK names also form legal UTF-8. BOM-less, non-Latin
            # UTF-16 can have no NULs at all, including fullwidth names.
            # Only test alternate readings against specific identity terms.
            encodings = []
            if not data.isascii() and b"\0" not in data:
                encodings.append("gbk")
            if len(data) % 2 == 0 and (self.multibyte_identity or data.count(b"\xff") >= 2):
                encodings.extend(("utf-16le", "utf-16be"))
            for encoding in encodings:
                try:
                    alternative = data.decode(encoding)
                except UnicodeDecodeError:
                    continue
                if alternative != decoded and self.identities and self.identities.search(_identity_text(alternative)):
                    raise ExportLeak("Anonymous export blocked by local identity", reason="LOCAL_IDENTITY")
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
                    if self.publication and kind == "text" and _has_contact_prose(_decode_text(value)):
                        raise ExportLeak("Anonymous export contains identifying contact text in PDF",
                                         reason="LOCAL_IDENTITY")
                else:
                    self.text(value)
                    if self.publication and kind == "text" and _has_contact_prose(value):
                        raise ExportLeak("Anonymous export contains identifying contact text in PDF",
                                         reason="LOCAL_IDENTITY")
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
        suffix = anonymous_source_suffix(name)
        try:
            if self.publication:
                leaf = unicodedata.normalize("NFKC", Path(name).name).casefold()
                if leaf == "reverse.json" or leaf.endswith((".diff", ".patch", ".htm", ".html")):
                    raise ExportLeak("Anonymous export contains a private member", reason="UNSAFE_MEMBER")
                # A TeX \input may also read plain text named like a figure.
                # Exempt actual binary media only for the binary suffixes.
                binary_media = data.startswith((
                    b"%PDF-", b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a",
                    b"II*\x00", b"MM\x00*",
                )) or (data.startswith(b"RIFF") and data[8:12] == b"WEBP")
                if (suffix in PUBLIC_TEXT_EXTENSIONS or suffix in _PUBLIC_EXTENSIONS and not binary_media) and (
                    _has_byline(_decode_text(data))
                ):
                    raise ExportLeak("Anonymous export contains an author byline", reason="LOCAL_IDENTITY")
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
                      sensitive_terms: Iterable[str] = (), publication: bool = False) -> dict[str, Any] | None:
    """Report on (name, data). Legacy bytes-first publication calls still raise on risk."""
    scanner = _Scanner(project_dir, sensitive_terms, publication=publication)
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

    scanner = _Scanner(project_dir, sensitive_terms, publication=True)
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
