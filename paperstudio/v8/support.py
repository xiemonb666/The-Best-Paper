"""Check internal evidence pointers in the actual, re-ingested reading order."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
import re

from paperstudio.guard._science import (
    _DOCUMENT_NUMBER, _NUMBER, _PERCENT, _UNIT, _metric_pattern, _numeric_value, _plain, _si_values, _strip_groups,
)
from paperstudio.guard._syntax import visible, without_links
from paperstudio.ingest._visibility import visible_tex_nodes
from paperstudio.models import StructuralNode, ValidationCheck


_ORDINAL = re.compile(r"\d+(?:\.\d+)*")
_POINTER = re.compile(
    r"(?:(?P<name>\b(?:sec(?:tion)?|tab(?:le)?)s?\.?(?=[\s~\\])|§{1,2}|\\(?-i:S)(?![a-zA-Z]))[\s~]*"
    r"|(?=\\(?:auto|c)?ref))"
    rf"(?:(?P<number>{_ORDINAL.pattern}(?:[\s~]*(?:,(?:\s*(?:and|or))?|and|or|[–-])[\s~]*{_ORDINAL.pattern})*)\b"
    r"|\\(?:auto|c)?ref\*?\s*\{(?P<label>[^{}]+)\})", re.I,
)
_EXTERNAL = re.compile(r"[\s~]+(?:of|in|from)[\s~]+(?:\\\w*cite\w*\b|\[(?:@|\d))", re.I)
_LABEL = re.compile(r"\\label\s*\{([^{}]+)\}")
_PROOF = re.compile(r"\b(?:proof|prove[ds]?|proven|proving)\b", re.I)
_RESULT = re.compile(
    r"\b(?:show[ns]?|establish(?:ed|es)?|demonstrate[ds]?|confirm(?:s|ed)?|guarantee[ds]?|"
    r"achieve[ds]?|outperform(?:s|ed)?|beats?|improve(?:s|d|ment)?|gain[sd]?|reports?)\b", re.I,
)
_PROOF_START = re.compile(r"^\s*[*_]*proof\b[.:\s*_]*", re.I)
_BLOCK = re.compile(r"\\(?:begin|end)\s*\{[^{}]*\}(?:\[[^\]]*\])?")
_LAYOUT = re.compile(r"\\(?:caption\*?|label|begin\s*\{(?:tabular|array)\})\s*(?:\[[^\]]*\]\s*)?\{")
_FORMAT = re.compile(r"\\(?:centering|[a-z]*rule|hline|small|footnotesize|scriptsize|bfseries|qed(?:here)?)\b")
_METRICS = _metric_pattern([])
_DELTA = re.compile(r"\b(?:gains?|improvements?|increases?|decreases?|reductions?)\b", re.I)
_HEADINGS = {"section", "heading"}
_NON_BODY = {"comment", "code", "other", "title", "running_title"}


def _targets(nodes: list[StructuralNode]):
    """Index actual objects, keeping section bodies separate from their headings."""
    numbered, labels, contents = defaultdict(list), defaultdict(list), defaultdict(list)
    counters, stack = {}, []
    table_number = 0
    tables = {n.id: n for n in nodes if n.type == "table"}
    for n in nodes:
        target = tables.get(n.parent_id, n)
        if n.type in _HEADINGS:
            level = n.metadata.get("level", 1)
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, n))
            if n.type == "heading" or (level >= 2 and n.metadata.get("zone") != "appendix"
                                       and not re.match(r"\\\w+\*", n.text)):
                counters = {k: v for k, v in counters.items() if k <= level}
                counters[level] = counters.get(level, 0) + 1
                explicit = re.match(r"(\d+(?:\.\d+)*)\b", n.title or "") if n.type == "heading" else None
                key = n.section_number or (explicit[1] if explicit else ".".join(map(str, counters.values())))
                numbered["section", key].append(n)
        elif n.type not in _NON_BODY:
            for _, heading in stack:
                contents[heading.id].append(n)
            if n.type == "table":
                table_number += 1
                numbered["table", str(table_number)].append(n)
            if target.type == "table":
                contents[target.id].append(n)
        if target.type in _HEADINGS or target.type == "table":
            for key in _LABEL.findall(n.text):
                labels[key.strip()].append(target)
        elif n.type in {"paragraph", "other"} and stack:
            enclosing = stack[-1][1]
            for key in _LABEL.findall(n.text):
                cleaned_key = key.strip()
                if cleaned_key and not re.match(r"^(?:fig|eq|alg|tab):", cleaned_key, re.I):
                    labels[cleaned_key].append(enclosing)
    return numbered, labels, contents


def _readings(text: str):
    """Associate signed measurements with the metric and unit of their own cell."""
    text = _DOCUMENT_NUMBER.sub(" ", _POINTER.sub(" ", text))
    text = _si_values(_PERCENT.sub("%", _plain(text.replace(r"\\", "\n"))))
    headers = []
    for row in text.splitlines():
        cells = re.split(r"[&|]", row.strip().strip("|"))
        if len(cells) > 1 and not _NUMBER.search(row):
            if re.search(r"\w", row):
                headers = cells
            continue
        for column, cell in enumerate(cells):
            heading = headers[column] if column < len(headers) else ""
            label = cells[0] if column and not _NUMBER.search(cells[0]) else ""
            start = 0
            for number in _NUMBER.finditer(cell):
                context = " ".join([label, heading, cell[start:number.start()]])
                names = [m[0].casefold() for m in _METRICS.finditer(context)]
                unit = _UNIT.match(cell, number.end())
                end = unit.end() if unit else number.end()
                while end < len(cell) and cell[end].isspace():
                    end += 1
                if suffix := _METRICS.match(cell, end):
                    names.append(suffix[0].casefold())
                    end = suffix.end()
                if not names and (change := _DELTA.search(context)):
                    names.append(change[0].casefold().removesuffix("s"))
                inherited = "%" if "%" in heading + label else ""
                yield _numeric_value(number[0]), unit[1] if unit else inherited, names[-1] if names else ""
                start = end


def _gap(sentence: str, candidates: list[StructuralNode]) -> str:
    """Only perform necessary evidence checks. A pointer cannot prove its own claim."""
    material = []
    for node in candidates:
        body = _FORMAT.sub(" ", _BLOCK.sub(" ", _strip_groups(without_links(node.text), _LAYOUT)))
        if re.search(r"\w", _PROOF_START.sub("", body)):
            material.append((node.type, body))
    if not material:
        return "empty_target"
    if _PROOF.search(sentence):
        if not any(kind == "proof" or _PROOF_START.match(text) for kind, text in material):
            return "missing_proof"
    elif _RESULT.search(sentence):
        if not any(kind in {"proof", "equation", "table", "figure"} or _PROOF_START.match(text)
                   or _NUMBER.search(text) for kind, text in material):
            return "missing_evidence"
    # A table number or a digit in a label cannot attest a reported value,
    # nor can a different table elsewhere in the file.
    readings = [(value, unit, metric) for value, unit, metric in _readings(sentence)
                if unit or metric or _RESULT.search(sentence)]
    if readings:
        available = {obs for _, text in material for obs in _readings(text)}
        for value, unit, metric in readings:
            if any(value == v and (not unit or unit == u) and (not metric or metric == m)
                   for v, u, m in available):
                continue
            return "unsupported_quantity"
    return ""


def _pointers(sentence):
    for match in _POINTER.finditer(sentence):
        if not _EXTERNAL.match(sentence, match.end()):
            keys = _ORDINAL.findall(match["number"]) if match["number"] else match["label"].split(",")
            for key in keys:
                yield match, key.strip()


def reference_checks(nodes: list[StructuralNode], *, latex: bool) -> Iterator[ValidationCheck]:
    """Hold verified release for unresolved claims, keeping draft edits reviewable."""
    if latex:
        nodes = visible_tex_nodes(nodes)
    else:
        nodes = [n.model_copy(update={"text": visible(n.text, markdown=True)[0]}) for n in nodes]
    numbered, labels, contents = _targets(nodes)
    for node in nodes:
        if node.type in _NON_BODY | _HEADINGS | {"table", "figure", "equation"}:
            continue
        text = _BLOCK.sub(" ", node.text)
        previous = ""
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", text):
            statement = sentence
            if re.match(r"^\s*(?:see|cf\.)\s+", sentence, re.I) and not _POINTER.search(previous):
                statement = previous + " " + sentence
            previous = sentence
            for match, key in _pointers(sentence):
                name = match["name"]
                kind = "table" if name and name.lower().startswith("tab") else "section"
                targets = labels.get(key, ()) if match["label"] else numbered.get((kind, key), ())
                if not name and not targets:
                    # Untyped non-section references belong to the general label audit.
                    continue
                reason = "missing_target"
                if len(targets) > 1:
                    reason = "ambiguous_target"
                elif targets:
                    target = targets[0]
                    actual = "section" if target.type in _HEADINGS else "table"
                    if name and kind != actual:
                        reason = "wrong_target_type"
                    else:
                        reason = _gap(statement, [n for n in contents[target.id] if n.id != node.id])
                if reason:
                    yield ValidationCheck(
                        code="unsupported_reference_claim", status="WARN", anchor=node.anchor,
                        message=f"Cannot verify the evidence at {match[0]} ({reason}).",
                        details={"release_blocker": True, "reference": match[0], "target": key, "reason": reason},
                    )
