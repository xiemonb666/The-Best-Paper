"""Source-order manuscript regions and the semantic graph of structural nodes."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from enum import StrEnum, auto
from graphlib import CycleError, TopologicalSorter
from typing import Any


class RegionKind(StrEnum):
    TITLE = auto()
    ABSTRACT = auto()
    MAIN_PROSE = auto()
    MAIN_EQUATION = auto()
    MAIN_FIGURE = auto()
    MAIN_TABLE = auto()
    MAIN_CAPTION = auto()
    MAIN_FOOTNOTE = auto()
    MANDATORY_STATEMENT = auto()
    ACKNOWLEDGEMENTS = auto()
    REFERENCES = auto()
    APPENDIX = auto()
    METHODS = auto()
    EXTENDED_DATA = auto()
    SUPPLEMENT = auto()
    REPORTING_FORM = auto()
    HEADER_FOOTER = auto()
    UNKNOWN = auto()


class EdgeKind(StrEnum):
    CONTAINS = auto()
    DEFINES = auto()
    ASSUMES = auto()
    PROVES = auto()
    DEPENDS_ON = auto()
    SUPPORTS = auto()
    QUALIFIES = auto()
    REFERS_TO = auto()
    RENDERED_AS = auto()
    DERIVED_FROM = auto()
    REPLACES = auto()
    RELOCATED_TO = auto()


_CLAIMS = {"theorem", "lemma", "proposition", "corollary", "claim", "conjecture"}
_REGIONS = {region.value: region for region in RegionKind}
_APPENDIX = re.compile(r"\\(?:appendix(?![a-zA-Z@])|begin\s*\{appendices\})")
_OPAQUE = re.compile(r"\\\\|\\%|\\verb\*?([^a-zA-Z\s]).*?\1|%[^\r\n]*")
_SECTION = re.compile(r"\\(?:part|chapter|(?:sub)*section)\*?\s*(?:\[[^]]*\]\s*)?\{([^{}]*)\}")
_REF = re.compile(r"\\(?:eq|auto|page|c|C|name|v)?ref\*?\s*\{([^{}]*)\}")
_LABEL = re.compile(r"\\label\s*\{([^{}]*)\}")
_PROOF_TITLE = re.compile(r"\\begin\s*\{proof\*?\}\s*\[([^]]*)\]")
_HEADINGS = {
    "references": RegionKind.REFERENCES,
    "bibliography": RegionKind.REFERENCES,
    "acknowledgements": RegionKind.ACKNOWLEDGEMENTS,
    "acknowledgments": RegionKind.ACKNOWLEDGEMENTS,
    "impact statement": RegionKind.MANDATORY_STATEMENT,
    "broader impact": RegionKind.MANDATORY_STATEMENT,
    "ethics statement": RegionKind.MANDATORY_STATEMENT,
    "data availability": RegionKind.MANDATORY_STATEMENT,
    "methods": RegionKind.METHODS,
    "materials and methods": RegionKind.METHODS,
    "extended data": RegionKind.EXTENDED_DATA,
    "supplement": RegionKind.SUPPLEMENT,
    "supplementary material": RegionKind.SUPPLEMENT,
    "supplementary information": RegionKind.SUPPLEMENT,
    "reporting form": RegionKind.REPORTING_FORM,
    "reporting summary": RegionKind.REPORTING_FORM,
}
_KIND_REGIONS = {
    "running_title": RegionKind.HEADER_FOOTER,
    "equation": RegionKind.MAIN_EQUATION,
    "figure": RegionKind.MAIN_FIGURE,
    "table": RegionKind.MAIN_TABLE,
    "caption": RegionKind.MAIN_CAPTION,
    "footnote": RegionKind.MAIN_FOOTNOTE,
    "bibliography": RegionKind.REFERENCES,
    "comment": RegionKind.UNKNOWN,
    "other": RegionKind.UNKNOWN,
    "code": RegionKind.UNKNOWN,
}


def node_field(node: Any, name: str, default: Any = None) -> Any:
    """Read a structural node or its serialized form, including parser metadata."""
    get = node.get if isinstance(node, Mapping) else lambda key: getattr(node, key, None)
    value = get(name)
    if value is not None:
        return value
    metadata = get("metadata")
    return metadata.get(name, default) if isinstance(metadata, Mapping) else default


def node_text(node: Any) -> str:
    if isinstance(node, str):
        return node
    return str(node_field(node, "text", node_field(node, "raw_text", "")))


def node_kind(node: Any) -> str:
    return str(node_field(node, "type", node_field(node, "kind", "other"))).lower()


def _active_text(node: Any) -> str:
    if (
        node_kind(node) in {"comment", "code"}
        or node_field(node, "macro")
        or node_field(node, "conditional")
        or node_field(node, "environment") == "comment"
        or node_field(node, "kind_detail") == "after_document"
    ):
        return ""
    return _OPAQUE.sub(" ", node_text(node))


def iter_node_regions(nodes: Iterable[Any]) -> Iterator[tuple[Any, RegionKind]]:
    """Retain section context and the persistent appendix switch across includes."""
    appendix = False
    sections: list[tuple[int, RegionKind]] = []
    for node in nodes:
        kind = node_kind(node)
        text = _active_text(node)
        zone = str(node_field(node, "zone", "")).lower()
        if (
            zone == "appendix"
            or node_field(node, "zone_transition") == "appendix"
            or kind == "appendix"
            or _APPENDIX.search(text)
        ):
            appendix = True
        if appendix:
            yield node, RegionKind.APPENDIX
            continue
        if kind == "section":
            level = int(node_field(node, "level", 2))
            while sections and sections[-1][0] >= level:
                sections.pop()
            match = _SECTION.search(text)
            title = node_field(node, "title") or (match[1] if match else text)
            inherited = sections[-1][1] if sections else RegionKind.MAIN_PROSE
            sections.append((level, _HEADINGS.get(str(title).strip().casefold(), inherited)))
        if zone in _REGIONS:
            region = _REGIONS[zone]
        elif sections and sections[-1][1] != RegionKind.MAIN_PROSE:
            region = sections[-1][1]
        elif re.match(
            r"\s*\\(?:bibliography\b|printbibliography\b|begin\s*\{thebibliography\})", text
        ):
            region = RegionKind.REFERENCES
        elif re.match(r"\s*\\caption\b", text):
            region = RegionKind.MAIN_CAPTION
        else:
            region = _REGIONS.get(kind, _KIND_REGIONS.get(kind, RegionKind.MAIN_PROSE))
        yield node, region


@dataclass(frozen=True)
class GraphNode:
    id: str
    kind: str
    zone: RegionKind
    text: str = ""
    labels: tuple[str, ...] = ()
    refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class SemanticEdge:
    source: str
    target: str
    kind: EdgeKind

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", EdgeKind(self.kind))


@dataclass
class ManuscriptGraph:
    nodes: dict[str, GraphNode] = field(default_factory=dict)
    edges: list[SemanticEdge] = field(default_factory=list)
    unresolved_refs: dict[str, tuple[str, ...]] = field(default_factory=dict)
    ambiguous_labels: set[str] = field(default_factory=set)

    def add_edge(self, source: str, target: str, kind: EdgeKind | str) -> None:
        self.edges.append(SemanticEdge(source, target, EdgeKind(kind)))

    def check_proof_dag_acyclic(self) -> bool:
        """A proved statement relies on its proof, which relies on its premises."""
        graph = TopologicalSorter()
        for edge in self.edges:
            if edge.kind == EdgeKind.PROVES:
                graph.add(edge.target, edge.source)
            elif edge.kind in {EdgeKind.DEPENDS_ON, EdgeKind.ASSUMES}:
                graph.add(edge.source, edge.target)
        try:
            graph.prepare()
        except CycleError:
            return False
        return True


def _keys(*values: Any) -> tuple[str, ...]:
    keys = {}
    for value in values:
        if value is None:
            continue
        items = value if isinstance(value, Iterable) and not isinstance(value, str) else [value]
        for item in items:
            for key in str(item).split(","):
                if key.strip():
                    keys[key.strip()] = None
    return tuple(keys)


def build_manuscript_graph_from_nodes(nodes: Iterable[Any]) -> ManuscriptGraph:
    """Resolve forward references after indexing every label and source occurrence."""
    graph = ManuscriptGraph()
    sources = {}
    labels: dict[str, set[str]] = defaultdict(set)
    for index, (node, zone) in enumerate(iter_node_regions(nodes)):
        key = str(node_field(node, "id", node_field(node, "node_id", f"node-{index}")))
        if key in graph.nodes:
            raise ValueError(f"duplicate manuscript node id: {key}")
        sources[key] = node
        text = _active_text(node)
        declared = _keys(
            node_field(node, "labels"), node_field(node, "label"), _LABEL.findall(text)
        )
        refs = _keys(node_field(node, "refs"), _REF.findall(text))
        graph.nodes[key] = GraphNode(key, node_kind(node), zone, node_text(node), declared, refs)
        parent = str(node_field(node, "parent_id", ""))
        # Split floats are indexed both at their opening and at a nested label.
        owner = graph.nodes.get(parent)
        for label in declared:
            nested_label = owner and (
                label in owner.labels
                or (owner.kind in {"figure", "table"} and _LABEL.fullmatch(text.strip()))
            )
            labels[label].add(parent if nested_label else key)
    graph.ambiguous_labels = {label for label, ids in labels.items() if len(ids) > 1}
    targets = {label: next(iter(ids)) for label, ids in labels.items() if len(ids) == 1}

    previous_claim = None
    proof_owner: dict[str, str] = {}
    for key, node in graph.nodes.items():
        source = sources[key]
        parent = str(node_field(source, "parent_id", ""))
        if parent in graph.nodes:
            graph.add_edge(parent, key, EdgeKind.CONTAINS)
        missing = tuple(ref for ref in node.refs if ref not in targets)
        if missing:
            graph.unresolved_refs[key] = missing
        for ref in node.refs:
            if ref in targets:
                graph.add_edge(key, targets[ref], EdgeKind.REFERS_TO)
        for kind in EdgeKind:
            for name in _keys(node_field(source, kind.value)):
                target = targets.get(name, name)
                if target in graph.nodes:
                    graph.add_edge(key, target, kind)

        body_refs = node.refs
        if parent in proof_owner:
            proof_owner[key] = proof_owner[parent]
        if node.kind in _CLAIMS:
            previous_claim = key
        elif node.kind == "section" or _APPENDIX.search(_active_text(source)):
            previous_claim = None
        elif node.kind == "proof":
            # Proof headings identify the conclusion. Body citations can be premises.
            proof_owner[key] = key
            text = _active_text(source)
            heading = _PROOF_TITLE.search(text)
            conclusions = _keys(
                node_field(source, "proves"), _REF.findall(heading[1]) if heading else ()
            )
            for label in conclusions:
                target = targets.get(label, label)
                if target in graph.nodes and graph.nodes[target].kind in _CLAIMS:
                    graph.add_edge(key, target, EdgeKind.PROVES)
            if not conclusions and previous_claim is not None:
                graph.add_edge(key, previous_claim, EdgeKind.PROVES)
            previous_claim = None
            if heading:
                in_heading = _keys(_REF.findall(heading[1]))
                body_refs = _keys(
                    [ref for ref in node.refs if ref not in in_heading],
                    _REF.findall(text[heading.end() :]),
                )
        if key in proof_owner:
            # An input inside a proof creates children in other source files.
            for ref in body_refs:
                target = targets.get(ref)
                if target is not None and graph.nodes[target].kind in _CLAIMS | {
                    "assumption",
                    "limitation",
                    "limitations",
                }:
                    graph.add_edge(proof_owner[key], target, EdgeKind.DEPENDS_ON)
    graph.edges = list(dict.fromkeys(graph.edges))
    return graph
