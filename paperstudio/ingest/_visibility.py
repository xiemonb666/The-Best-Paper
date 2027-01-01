"""Non-executing TeX reading views. Source spans always refer to the original bytes."""

from __future__ import annotations

import re
from collections.abc import Iterable

from paperstudio.models import StructuralNode

from . import latex

_ENVIRONMENT = re.compile(r"\\begin\s*\{([A-Za-z]+)\*?\}(.*?)\\end\s*\{\1\*?\}", re.S)


def mask_inactive_tex(text: str, *, inactive: list[tuple[int, int]] | None = None) -> str:
    """Produce a position-preserving view of a standalone fragment without disk access."""
    from ._tex_scope import analyze_tex

    if "\\" not in text and "%" not in text:
        return text
    entry = "fragment.tex"
    scope = analyze_tex(entry, {entry: text})
    if inactive is not None:
        inactive.extend(scope.inactive.get((entry, 1), ()))
    visible = scope.visible.get((entry, 1))
    return visible if visible is not None else re.sub(r"[^\r\n]", " ", text)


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
