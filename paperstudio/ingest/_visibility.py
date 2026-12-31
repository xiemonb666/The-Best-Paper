"""Non-executing TeX reading views. Source spans always refer to the original bytes."""

from __future__ import annotations

import re
from collections.abc import Iterable

from paperstudio.models import StructuralNode

from . import latex
from ._tex_source import _OPAQUE

_NON_NEWLINE = re.compile(r"[^\r\n]+")
_CONTROL = re.compile(r"\\\\|\\([A-Za-z@]+)")
_ENVIRONMENT = re.compile(r"\\begin\s*\{([A-Za-z]+)\*?\}(.*?)\\end\s*\{\1\*?\}", re.S)


def _blank(text: str) -> str:
    return _NON_NEWLINE.sub(lambda m: " " * len(m[0]), text)


def _mask_literals(text: str) -> str:
    """Respect escaped percent signs, verb delimiters and literal environments."""
    parts = []
    pos = 0
    while token := _OPAQUE.search(text, pos):
        start, end = token.span()
        parts.append(text[pos:start])
        if env := token[2]:
            close = re.compile(r"\\end\s*\{" + re.escape(env) + r"\}").search(text, end)
            end = close.end() if close else len(text)
        if env or token[1] or token[0].startswith("%"):
            parts.append(_blank(text[start:end]))
        else:
            parts.append(token[0])
        pos = end
    parts.append(text[pos:])
    return "".join(parts)


def mask_inactive_tex(text: str, *, inactive: list[tuple[int, int]] | None = None) -> str:
    """Mask literal boolean branches, retaining character positions and line endings.

    Unknown tests are left to the caller's conditional evaluator. Track their
    depth so their else/fi cannot accidentally activate a disabled outer branch.
    Optionally report disjoint disabled spans, for protecting the raw source.
    """
    text = _mask_literals(text)
    conditionals = latex._CONDITIONALS.copy()
    parts: list[str] = []
    stack: list[tuple[bool, str]] = []
    active = True
    pos = start = hidden_start = 0
    while token := _CONTROL.search(text, pos):
        cmd, pos = token[1], token.end()
        if active and cmd in latex._MACROS:
            # A stored conditional token is not a switch at definition time.
            pos = latex._macro_end(text, pos + int(text.startswith("*", pos)), cmd)
            parts.extend((text[start:token.start()], _blank(text[token.start():pos])))
            start = pos
            continue
        if cmd == "newif" and (switch := latex._NEW_IF.match(text, pos)):
            conditionals.add(switch[1])
            pos = switch.end()
            continue
        before = active
        if cmd in conditionals:
            stack.append((active, cmd))
            active = active and cmd != "iffalse"
            if cmd == "ifdefined" and (operand := latex._OPERAND.match(text, pos)):
                pos = operand.end()
        elif cmd in {"else", "fi"} and stack:
            parent, cmd = stack[-1]
            if token[1] == "fi":
                stack.pop()
                active = parent
            else:
                active = parent and cmd != "iftrue"
        if cmd not in {"iffalse", "iftrue"}:
            continue
        if before and not active:
            hidden_start = token.start()
        elif not before and active and inactive is not None:
            inactive.append((hidden_start, pos))
        portion = text[start:token.start()]
        parts.append(portion if before else _blank(portion))
        parts.append(_blank(token[0]))
        start = pos
    parts.append(text[start:] if active else _blank(text[start:]))
    if not active and inactive is not None:
        inactive.append((hidden_start, len(text)))
    return "".join(parts)


def visible_tex_nodes(nodes: Iterable[StructuralNode]) -> list[StructuralNode]:
    """Return an analysis view, never a replacement for patch source.

    Keep the original node IDs and enclosing anchors for evidence lookup.
    Only altered nodes are forced read-only. Other nodes retain editability
    metadata used by readers to distinguish prose from terminal controls.
    """
    result = []
    for node in nodes:
        if (node.type in {"comment", "code"} or node.metadata.get("macro")
                or node.metadata.get("kind_detail") == "after_document"):
            continue
        text = node.metadata.get("visible_text")
        if text is None:
            text = mask_inactive_tex(node.text)
        changed = text != node.text
        if changed:
            text = " ".join(text.split())
        if not text.strip():
            continue
        kind = node.type
        if kind == "proof" or node.metadata.get("conditional"):
            if env := _ENVIRONMENT.fullmatch(text.strip()):
                # A surviving environment in a literal branch is still a
                # structural witness. An empty proof wrapper is not evidence.
                if env[1] == "proof" and not env[2].strip():
                    continue
                kind = latex._ENV.get(env[1], kind)
        result.append(node.model_copy(update={
            "type": kind, "text": text, "read_only": node.read_only or changed,
        }))
    return result
