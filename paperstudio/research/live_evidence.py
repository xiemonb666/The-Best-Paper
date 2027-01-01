"""Build the research view from immutable source objects, never the working tree."""

from __future__ import annotations

import hashlib
import re
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from paperstudio.models import ProjectState, SourceFile, StructuralNode
from paperstudio.patch.engine import is_comparison


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


_TAGS = {
    "table": r"\\begin\{(?:table|tabular|longtable)\*?\}",
    "figure": r"\\(?:begin\{figure\*?\}|includegraphics)|!\[",
    "caption": r"\\caption\b|!\[",
    "footnote": r"\\footnote(?:text)?\b|\[\^[^\]]+\]:",
    "proof": r"\\begin\{proof\*?\}|\bproof\b",
    "ablation": r"\bablat(?:e[ds]?|ions?)\b|消融",
    "negative_result": r"\b(?:negative results?|fail(?:ed|s)? to|did not|no (?:gain|improvement)|worse)\b|负结果|未能",
    "appendix": r"\\appendix\b|\bappendi(?:x|ces)\b|附录",
}
_UNITS = re.compile(
    r"(?<![A-Za-z])(?:ms|[μµu]s|ns|s|sec|minutes?|hours?|[kMGTP]i?B(?:/s)?|[kMG]Hz|"
    r"(?:[kMGT])?FLOPs?|mW|W|kWh|J|tokens?/s|samples?/s|requests?/s|bps|pp)\b|\\?%|×"
)
_DENOMINATOR = re.compile(
    r"\b(?:per\s+[\w-]+|out of\s+\d+|n\s*=\s*\d+|denominator\s*[:=]?\s*[\w-]+|\d+\s*/\s*\d+)\b", re.I
)


def _describe(text: str, kind: str, appendix: bool) -> dict:
    tags = {kind} | {tag for tag, pattern in _TAGS.items() if re.search(pattern, text, re.I)}
    if appendix:
        tags.add("appendix")
    headers = []
    if "table" in tags:
        for line in text.splitlines():
            if ("&" in line or "|" in line or "," in line or "\t" in line) and not re.fullmatch(
                r"[-:|\s]+", line
            ):
                headers.append(line)
                if r"\multicolumn" not in line and r"\multirow" not in line:
                    break
    return dict(tags=sorted(tags), headers=headers, units=list(dict.fromkeys(_UNITS.findall(text))),
                denominators=list(dict.fromkeys(_DENOMINATOR.findall(text))))


@dataclass
class Inventory:
    files: list[dict] = field(default_factory=list)
    units: dict[str, dict] = field(default_factory=dict)
    gaps: dict[str, str] = field(default_factory=dict)
    # A projected macro expansion cannot witness a verbatim source quotation.
    originals: dict[str, str] = field(default_factory=dict)

    def add(self, source: SourceFile, text: str, original: str, start: int, end: int,
            occurrence: int, node: StructuralNode | None = None, *, kind: str = "other") -> None:
        if not text.strip():
            return
        uid = f"u{len(self.units) + 1}"
        kind = node.type if node else kind
        in_appendix = bool(node and node.metadata.get("zone") == "appendix")
        self.units[uid] = dict(
            unit_id=uid, node_id=node.id if node else None, kind=kind, source_file=source.path,
            source_file_id=source.id, source_sha256=source.sha256, occurrence=occurrence,
            char_start=start, char_end=end, page=node.anchor.pdf_page if node else None,
            active_scope=True, text=text, quote_sha256=digest(text),
            **_describe(text, kind, in_appendix),
        )
        self.originals[uid] = original


def _tex_units(inv: Inventory, state: ProjectState, files: dict[str, SourceFile],
               data: dict[str, bytes], nodes: list[StructuralNode]) -> set[str]:
    from paperstudio.ingest._tex_scope import analyze_tex

    scope = analyze_tex(state.project.entrypoint, data)
    spans = defaultdict(dict)
    by_id = {file.id: file for file in files.values()}
    for node in nodes:
        anchor = node.anchor
        file = by_id[anchor.source_file_id]
        try:
            occurrence = file.occurrence_ids.index(anchor.occurrence_id) + 1
        except ValueError:
            inv.gaps[node.id] = "unknown_occurrence"
            continue
        table = spans[file.path, occurrence]
        table[anchor.char_start] = node
        table.setdefault(anchor.char_end, None)
    boundaries = {key: sorted(table) for key, table in spans.items()}
    originals = {path: data[path].decode("utf-8") for path in scope.occurrences}
    # Expanded events preserve include order even inside a table or another
    # node. Splitting them at structural boundaries prevents forward leaks.
    current = None
    fragments: list[str] = []
    start = end = 0
    node_map = {node.id: node for node in nodes}

    def flush():
        if current:
            (path, occurrence), node_id = current
            original = originals[path][start:end]
            inv.add(files[path], "".join(fragments), original, start, end, occurrence,
                    node_map.get(node_id))
        fragments.clear()

    for event in scope.events:
        key = event.file, event.occurrence
        if event.file not in files:
            inv.gaps[f"event:{event.file}"] = "unknown_source"
            continue
        points = boundaries.get(key, [])
        left, right = event.char_start, event.char_end
        exact_span = len(event.text) == right - left
        cut = bisect_right(points, left)
        stops = points[cut:bisect_right(points, right - 1)] if exact_span else []
        for stop in [*stops, right]:
            index = bisect_right(points, left) - 1
            node = spans[key][points[index]] if index >= 0 else None
            group = key, node.id if node else None
            if group != current:
                flush()
                current, start, end = group, left, left
            fragments.append(event.text[left - event.char_start:stop - event.char_start]
                             if exact_span else event.text)
            end = max(end, stop)
            left = stop
    flush()
    for i, issue in enumerate(scope.issues):
        inv.gaps[f"scope:{i}"] = issue.get("code", "unresolved_scope")
    active = set(scope.occurrences)
    for dep in scope.assets:
        if not dep.path:
            inv.gaps[f"asset:{dep.file}:{dep.occurrence}:{dep.char_start}"] = "missing_asset"
        elif dep.path not in active:
            active.add(dep.path)
            if PurePosixPath(dep.path).suffix.casefold() in {".csv", ".dat", ".tsv", ".txt", ".table", ".data"}:
                try:
                    table = data[dep.path].decode("utf-8")
                except (KeyError, UnicodeError):
                    inv.gaps[f"asset:{dep.path}"] = "unreadable_table"
                else:
                    inv.add(files[dep.path], table, table, 0, len(table), 1, kind="table")
            else:
                inv.gaps[f"asset:{dep.path}"] = "visual_content_not_evaluated"
    return active


def build_inventory(state: ProjectState, read_object) -> Inventory:
    """Account for every source and keep comparison/private sidecars out of prompts."""
    inv = Inventory()
    files = {file.path: file for file in state.files if not is_comparison(file.path)}
    data = {path: read_object(file.sha256) for path, file in files.items()}
    by_id = {file.id: file for file in files.values()}
    nodes = sorted((n for n in state.nodes if n.anchor.source_file_id in by_id),
                   key=lambda n: n.order_index)
    for node in nodes:
        anchor = node.anchor
        file = by_id[anchor.source_file_id]
        span = data[file.path][anchor.byte_start:anchor.byte_end]
        if (anchor.source_sha256 != file.sha256 or anchor.node_id not in (node.id, None)
                or hashlib.sha256(span).hexdigest() != anchor.original_span_sha256
                or node.text.encode("utf-8") != span):
            raise ValueError("Evidence anchor does not match the source snapshot")
    if state.project.format == "latex":
        active = _tex_units(inv, state, files, data, nodes)
    else:
        active = set()
        markdown = {
            path: re.sub(r"<!--.*?(?:-->|\Z)", lambda m: " " * len(m[0]), raw.decode("utf-8"), flags=re.S)
            for path, raw in data.items() if state.project.format == "markdown" and path == state.project.entrypoint
        }
        for node in nodes:
            file = by_id[node.anchor.source_file_id]
            active.add(file.path)
            if node.type == "comment":
                continue
            start, end = node.anchor.char_start, node.anchor.char_end
            text = markdown[file.path][start:end] if file.path in markdown else node.text
            inv.add(file, text, node.text, start, end, 1, node)
            if node.type == "figure" or node.metadata.get("lossy"):
                inv.gaps[f"visual:{node.id}"] = "visual_content_not_evaluated" if node.type == "figure" else "lossy_pdf"
    for file in state.files:
        scope = "comparison" if is_comparison(file.path) else "active" if file.path in active else "support"
        inv.files.append(dict(path=file.path, source_file_id=file.id, sha256=file.sha256,
                              size_bytes=file.size_bytes, scope=scope))
    if not inv.units:
        inv.gaps["manuscript"] = "no_active_evidence"
    return inv
