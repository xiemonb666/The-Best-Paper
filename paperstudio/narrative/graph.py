"""Whole-paper continuity & dependency graph linking Title -> Abstract -> Running Example -> Notation -> Theorems -> Proofs -> Figures -> Closing (§5.2)."""

from __future__ import annotations

import re
from collections import defaultdict, deque
from typing import Literal

from pydantic import Field

from paperstudio.models import Schema

ContinuityNodeKind = Literal[
    "title_promise",
    "abstract_claim",
    "running_example",
    "term_or_symbol",
    "assumption",
    "theorem",
    "equation",
    "construction",
    "figure",
    "table",
    "data_or_script",
    "citation",
    "counterexample",
    "proof",
    "closing_takeaway",
]

ContinuityEdgeKind = Literal[
    "PROPOSES",
    "DEFINES",
    "DEPENDS_ON",
    "PROVES",
    "REFUTES",
    "EXPLAINS",
    "USES",
    "CALLBACKS",
]


class ContinuityNode(Schema):
    node_id: str
    kind: ContinuityNodeKind
    label: str
    location: str
    zone: Literal["frontmatter", "main", "appendix", "references"] = "main"
    symbols: list[str] = Field(default_factory=list)
    summary: str = ""


class ContinuityEdge(Schema):
    source_id: str
    target_id: str
    kind: ContinuityEdgeKind
    note: str = ""


class RippleCheckReport(Schema):
    changed_node_ids: list[str]
    upstream_dependencies: list[str] = Field(default_factory=list)
    downstream_impacts: list[str] = Field(default_factory=list)
    dangling_promises: list[str] = Field(default_factory=list)
    symbol_rename_collisions: list[str] = Field(default_factory=list)
    required_checklist: list[str] = Field(default_factory=list)
    passed: bool = True


class PaperContinuityGraph(Schema):
    schema_version: str = "12.0"
    nodes: dict[str, ContinuityNode] = Field(default_factory=dict)
    edges: list[ContinuityEdge] = Field(default_factory=list)

    def add_node(self, node: ContinuityNode) -> None:
        self.nodes[node.node_id] = node

    def add_edge(self, source_id: str, target_id: str, kind: ContinuityEdgeKind, note: str = "") -> None:
        if source_id not in self.nodes or target_id not in self.nodes:
            raise KeyError(f"Unknown node in edge {source_id} -> {target_id}")
        self.edges.append(ContinuityEdge(source_id=source_id, target_id=target_id, kind=kind, note=note))

    def analyze_ripple(
        self,
        changed_node_ids: list[str],
        *,
        renamed_symbols: dict[str, str] | None = None,
    ) -> RippleCheckReport:
        """Compute upstream prerequisites and downstream dependents impacted by an edit batch (§5.2)."""
        fwd: dict[str, list[ContinuityEdge]] = defaultdict(list)
        rev: dict[str, list[ContinuityEdge]] = defaultdict(list)
        for e in self.edges:
            fwd[e.source_id].append(e)
            rev[e.target_id].append(e)

        upstream: set[str] = set()
        downstream: set[str] = set()

        q_down = deque(changed_node_ids)
        while q_down:
            cur = q_down.popleft()
            for e in fwd.get(cur, []):
                if e.target_id not in downstream and e.target_id not in changed_node_ids:
                    downstream.add(e.target_id)
                    q_down.append(e.target_id)

        q_up = deque(changed_node_ids)
        while q_up:
            cur = q_up.popleft()
            for e in rev.get(cur, []):
                if e.source_id not in upstream and e.source_id not in changed_node_ids:
                    upstream.add(e.source_id)
                    q_up.append(e.source_id)

        # Check dangling title/abstract promises lacking PROVES / EXPLAINS / USES / CALLBACKS downstream
        dangling: list[str] = []
        for nid, node in self.nodes.items():
            if node.kind in {"title_promise", "abstract_claim"}:
                resolved = [
                    e for e in self.edges
                    if (e.target_id == nid and e.kind in {"PROVES", "EXPLAINS", "CALLBACKS"})
                    or (e.source_id == nid and e.kind in {"PROPOSES", "USES", "EXPLAINS"})
                ]
                if not resolved:
                    dangling.append(f"{nid} ({node.label}): unlinked promise/claim with no downstream fulfillment.")

        # Check cross-zone symbol rename collisions (e.g. main renames \mathcal{C} -> C while appendix retains \mathcal{C}!)
        collisions: list[str] = []
        if renamed_symbols:
            app_symbols = {
                sym: n.node_id
                for n in self.nodes.values()
                if n.zone == "appendix"
                for sym in n.symbols
            }
            main_symbols = {
                sym: n.node_id
                for n in self.nodes.values()
                if n.zone == "main"
                for sym in n.symbols
            }
            for old_sym, new_sym in renamed_symbols.items():
                if old_sym in app_symbols:
                    collisions.append(
                        f"Cross-zone symbol break: '{old_sym}' renamed to '{new_sym}' in main, "
                        f"but appendix node '{app_symbols[old_sym]}' still uses '{old_sym}'."
                    )
                if new_sym in main_symbols and new_sym != old_sym:
                    collisions.append(
                        f"Symbol collision: new symbol '{new_sym}' already bound by main node '{main_symbols[new_sym]}'."
                    )

        checklist: list[str] = []
        changed_kinds = {self.nodes[nid].kind for nid in changed_node_ids if nid in self.nodes}
        if changed_kinds & {"title_promise", "abstract_claim"}:
            checklist.append("Verify Abstract, opening paragraph, Fig. 1, main theorem, and closing fulfill the exact same promise.")
        if changed_kinds & {"running_example", "figure"}:
            checklist.append("Verify values, coordinates, colors, variables, edge cases, and later callbacks match identically.")
        if changed_kinds & {"equation", "theorem", "proof", "assumption"}:
            checklist.append("Verify domain, quantifiers (a.e., i.i.d.), normalization, constants, limits, refs, and verification scripts.")
        if changed_kinds & {"table", "data_or_script"}:
            checklist.append("Verify denominator, comparison set (one control vs all rules), peak vs mean budget, and confidence intervals.")

        return RippleCheckReport(
            changed_node_ids=list(changed_node_ids),
            upstream_dependencies=sorted(upstream),
            downstream_impacts=sorted(downstream),
            dangling_promises=dangling,
            symbol_rename_collisions=collisions,
            required_checklist=checklist,
            passed=(not dangling and not collisions),
        )


def build_continuity_graph_from_tex(
    tex_source: str,
    *,
    appendix_symbols: list[str] | None = None,
) -> PaperContinuityGraph:
    """Extract a concrete starter continuity graph directly from a LaTeX manuscript."""
    clean = re.sub(r"(?<!\\)%[^\n]*", "", tex_source)
    graph = PaperContinuityGraph()

    # Title
    m_title = re.search(r"\\(?:icml)?title(?:\[[^\]]*\])?\{([^}]+)\}", clean)
    if m_title:
        graph.add_node(
            ContinuityNode(
                node_id="title:main",
                kind="title_promise",
                label=m_title.group(1).strip(),
                location="frontmatter",
                zone="frontmatter",
            )
        )

    # Abstract
    m_abs = re.search(r"\\begin\{abstract\}([\s\S]*?)\\end\{abstract\}", clean)
    if m_abs:
        graph.add_node(
            ContinuityNode(
                node_id="abstract:main",
                kind="abstract_claim",
                label="Abstract claims",
                location="frontmatter",
                zone="frontmatter",
                summary=m_abs.group(1).strip()[:240],
            )
        )
        if "title:main" in graph.nodes:
            graph.add_edge("title:main", "abstract:main", "PROPOSES")

    # Environments with labels
    env_kinds: dict[str, ContinuityNodeKind] = {
        "theorem": "theorem",
        "proposition": "theorem",
        "lemma": "theorem",
        "corollary": "theorem",
        "assumption": "assumption",
        "equation": "equation",
        "figure": "figure",
        "table": "table",
        "algorithm": "construction",
        "proof": "proof",
    }
    app_pos = clean.find(r"\appendix")
    label_to_id: dict[str, str] = {}

    for env, nkind in env_kinds.items():
        pat = re.compile(rf"\\begin\{{{env}\*?\}}([\s\S]*?)\\end\{{{env}\*?\}}")
        for idx, m in enumerate(pat.finditer(clean), 1):
            body = m.group(1)
            zone: Literal["main", "appendix"] = "appendix" if (app_pos != -1 and m.start() > app_pos) else "main"
            mlbl = re.search(r"\\label\{([^}]+)\}", body)
            lbl = mlbl.group(1).strip() if mlbl else f"{env}_{idx}"
            nid = f"{nkind}:{lbl}"
            # E13: Extract BOTH calligraphic/fraktur/blackboard commands AND ordinary single-letter/subscripted math symbols!
            macro_syms = set(re.findall(r"\\(?:mathcal|mathfrak|mathbb)\{[A-Za-z]\}(?:_(?:\{[^}]+\}|[A-Za-z0-9]+))?", body))
            plain_syms: set[str] = set()
            math_chunks = [body] if env in ("equation", "align") else re.findall(r"\$([^$]+)\$", body)
            for chunk in math_chunks:
                stripped = re.sub(r"\\[A-Za-z]+", " ", chunk)
                for tok in re.findall(r"\b([A-Za-z](?:_(?:\{[A-Za-z0-9,]+\}|[A-Za-z0-9]+))?)\b", stripped):
                    if tok not in {"in", "if", "on", "of", "to", "or", "is", "by", "at", "as", "for", "and", "the", "with"}:
                        plain_syms.add(tok)
            syms = sorted(macro_syms | plain_syms)
            graph.add_node(
                ContinuityNode(
                    node_id=nid,
                    kind=nkind,
                    label=lbl,
                    location=f"{zone}:{env}#{idx}",
                    zone=zone,
                    symbols=syms,
                    summary=re.sub(r"\s+", " ", body)[:160],
                )
            )
            if mlbl:
                label_to_id[lbl] = nid

    # Link references between labeled environments
    for env in env_kinds:
        pat = re.compile(rf"\\begin\{{{env}\*?\}}([\s\S]*?)\\end\{{{env}\*?\}}")
        for idx, m in enumerate(pat.finditer(clean), 1):
            body = m.group(1)
            mlbl = re.search(r"\\label\{([^}]+)\}", body)
            src_id = label_to_id.get(mlbl.group(1).strip()) if mlbl else f"{env_kinds[env]}:{env}_{idx}"
            if not src_id or src_id not in graph.nodes:
                continue
            for ref in re.findall(r"\\(?:eq)?ref\{([^}]+)\}", body):
                tgt_id = label_to_id.get(ref.strip())
                if tgt_id and tgt_id != src_id:
                    ekind: ContinuityEdgeKind = "PROVES" if env == "proof" else "DEPENDS_ON"
                    graph.add_edge(src_id, tgt_id, ekind)

    # Link abstract to first main theorem & figure when present
    if "abstract:main" in graph.nodes:
        for nid, node in graph.nodes.items():
            if node.zone == "main" and node.kind in {"theorem", "figure"}:
                graph.add_edge("abstract:main", nid, "EXPLAINS")
                break

    # Register frozen external appendix symbols (for Mode B-Preserve spliced PDFs!)
    if appendix_symbols:
        graph.add_node(
            ContinuityNode(
                node_id="appendix:preserved_symbols",
                kind="term_or_symbol",
                label="Preserved PDF Appendix Symbols",
                location="appendix:preserved_pdf",
                zone="appendix",
                symbols=sorted(set(appendix_symbols)),
            )
        )

    return graph
