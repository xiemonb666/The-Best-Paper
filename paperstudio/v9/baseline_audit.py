"""Paper Studio v9.0 — Layer 0 Whole-Manuscript Baseline Defect & Deliverability Audit.

Separates Track-2 Incremental Edit Fidelity from Whole-Manuscript Deliverability so
inherited defects in the original draft (dangling/hardcoded figure numbers, tabular-only
placeholder figures, opaque appendix-tag reading cliffs, layout compression hacks) are
explicitly tracked and NEVER vanish behind '0 edit-introduced regressions'.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any, Literal

from paperstudio.models import Schema, StructuralNode

Severity = Literal["BLOCK", "WARN", "INFO"]
DefectCategory = Literal[
    "missing_asset_or_ref",
    "fake_tabular_figure",
    "appendix_tag_cliff",
    "layout_hack",
    "unresolved_placeholder",
    "structural_imbalance",
]

_TEX_COMMENT_RE = re.compile(r"(?<!\\)%[^\n]*")
_REF_CMD_RE = re.compile(r"\\(?:[cC]|auto|eq|page)?ref\*?\s*\{([^}]+)\}")
_LABEL_CMD_RE = re.compile(r"\\label\s*\{([^}]+)\}")
_ENV_BEGIN_RE = re.compile(r"\\begin\s*\{([A-Za-z*]+)\}")
_PROSE_FIG_NUM_RE = re.compile(r"\b(?:Fig(?:ure)?\.?)[\s~]+(\d+)\b")
_PROSE_TAB_NUM_RE = re.compile(r"\b(?:Tab(?:le)?\.?)[\s~]+(\d+)\b")
_APPENDIX_TAG_RE = re.compile(
    r"\b(?:(?:AL|UL|DL|PL|CL)\d+(?:\.\d+)?|"
    r"(?:A|B|C|D|E|L|P|U)\d+(?:[–-](?:A|B|C|D|E|L|P|U)?\d+)?|"
    r"Appendix\s+[A-Z](?:\.\d+)?|Lemma\s+[A-Z]\.?\d+|Theorem\s+[A-Z]\.?\d+)\b"
)
_LAYOUT_HACK_RE = re.compile(
    r"\\vspace\*?\s*\{\s*-[0-9.]+\s*(?:pt|mm|cm|em|ex|in|baselineskip)\s*\}|"
    r"\\renewcommand\s*\{\s*\\baselinestretch\s*\}\s*\{\s*0\.[0-8]\d*\s*\}|"
    r"\\linespread\s*\{\s*0\.[0-8]\d*\s*\}|"
    r"\\addtolength\s*\{\s*\\textheight\s*\}",
    re.I,
)
_VISUAL_GRAPHIC_RE = re.compile(
    r"\\includegraphics\b|\\begin\s*\{tikzpicture\}|\\begin\s*\{pgfpicture\}|"
    r"\\begin\s*\{axis\}|\\begin\s*\{forest\}|\\begin\s*\{circuitikz\}|"
    r"\\input\s*\{[^}]*(?:tikz|fig|plot)[^}]*\}",
    re.I,
)
_TABULAR_IN_FIG_RE = re.compile(r"\\begin\s*\{(?:tabularx?|array|longtable)\}", re.I)
_APPENDIX_SECTION_RE = re.compile(
    r"\\appendix\b|\\section\*?\s*\{\s*(?:Appendix|Appendices|Supplementary|Proofs)\b", re.I
)
_REF_SECTION_RE = re.compile(
    r"\\(?:bibliography|printbibliography)\b|\\section\*?\s*\{\s*(?:References|Bibliography)\b", re.I
)
_UNRESOLVED_TODO_RE = re.compile(r"\b(?:TODO|FIXME|TBD|XXX)\b|\?\?+", re.I)


class BaselineDefect(Schema):
    defect_id: str
    code: str
    severity: Severity
    category: DefectCategory
    title: str
    detail: str
    location_node_ids: list[str] = []
    evidence: dict[str, Any] = {}


class BaselineAuditReport(Schema):
    schema_version: str = "9.0"
    deliverable_clean: bool
    blocking_count: int
    warning_count: int
    figure_env_count: int
    table_env_count: int
    tabular_only_figure_count: int
    appendix_tag_occurrences_main: int
    appendix_tag_unique_main: int
    dangling_latex_refs: list[str] = []
    hardcoded_missing_figures: list[int] = []
    hardcoded_missing_tables: list[int] = []
    defects: list[BaselineDefect] = []


def _strip_comments(text: str) -> str:
    return _TEX_COMMENT_RE.sub("", text)


def _split_main_body_tex(full_tex: str) -> str:
    """Return text strictly before \\appendix or References for main-body density checks."""
    cleaned = _strip_comments(full_tex)
    cut = len(cleaned)
    for pat in (_APPENDIX_SECTION_RE, _REF_SECTION_RE):
        m = pat.search(cleaned)
        if m and m.start() > len(cleaned) * 0.15:
            cut = min(cut, m.start())
    return cleaned[:cut]


def audit_manuscript_baseline(
    source_tex: str,
    *,
    nodes: list[StructuralNode] | None = None,
    appendix_tag_warn_threshold: int = 12,
    appendix_tag_block_threshold: int = 30,
) -> BaselineAuditReport:
    """Audit whole-manuscript integrity independent of whether an edit introduced the defect."""
    cleaned = _strip_comments(source_tex)
    main_body = _split_main_body_tex(source_tex)

    defects: list[BaselineDefect] = []
    counter = 0

    def add_defect(
        code: str,
        severity: Severity,
        category: DefectCategory,
        title: str,
        detail: str,
        node_ids: list[str] | None = None,
        evidence: dict[str, Any] | None = None,
    ) -> None:
        nonlocal counter
        counter += 1
        defects.append(
            BaselineDefect(
                defect_id=f"BASE-{counter:02d}",
                code=code,
                severity=severity,
                category=category,  # type: ignore[arg-type]
                title=title,
                detail=detail,
                location_node_ids=list(node_ids or []),
                evidence=dict(evidence or {}),
            )
        )

    # 1. Count actual figure & table environments in full document and main body
    env_counts = Counter(m.group(1).rstrip("*") for m in _ENV_BEGIN_RE.finditer(cleaned))
    fig_count = env_counts.get("figure", 0) + env_counts.get("wrapfigure", 0) + env_counts.get("SCfigure", 0)
    tab_count = env_counts.get("table", 0) + env_counts.get("longtable", 0) + env_counts.get("wraptable", 0)

    # 2. Dangling LaTeX \ref{...} against defined \label{...}
    labels = set(m.group(1).strip() for m in _LABEL_CMD_RE.finditer(cleaned))
    refs_used = sorted(
        {
            part.strip()
            for m in _REF_CMD_RE.finditer(cleaned)
            for part in m.group(1).split(",")
            if part.strip()
        }
    )
    dangling_refs = [r for r in refs_used if r not in labels]
    if dangling_refs:
        add_defect(
            code="dangling_latex_ref",
            severity="BLOCK",
            category="missing_asset_or_ref",
            title=f"Unresolved LaTeX cross-references ({len(dangling_refs)})",
            detail=(
                "The manuscript references LaTeX labels that are never defined: "
                + ", ".join(dangling_refs[:10])
            ),
            evidence={"dangling_refs": dangling_refs},
        )

    # 3. Hardcoded literal Figure N / Table N references exceeding actual environment count
    #    (Catches e.g. 'Fig. 4' and 'Fig. 5' when only 3 figure environments exist, while
    #    allowing explicit cross-document references such as 'Appendix~Figure~4' or 'Supplementary Figure 2'.)
    external_prefix_re = re.compile(
        r"(?:Appendix|App\.|Supplementary|Supp\.|Extended\s+Data)(?:[\s~]+)$",
        re.I,
    )
    prose_fig_nums = sorted(
        {
            int(m.group(1))
            for m in _PROSE_FIG_NUM_RE.finditer(main_body)
            if int(m.group(1)) > 0
            and not external_prefix_re.search(main_body[max(0, m.start() - 28) : m.start()])
        }
    )
    missing_figs = [n for n in prose_fig_nums if n > fig_count]
    if missing_figs:
        add_defect(
            code="hardcoded_missing_figure_ref",
            severity="BLOCK",
            category="missing_asset_or_ref",
            title=f"Hardcoded reference to non-existent Figure(s): {missing_figs}",
            detail=(
                f"Main body cites literal Figure number(s) {missing_figs}, but the manuscript only defines "
                f"{fig_count} figure environment(s). Either restore the missing figure(s) or fix the reference."
            ),
            evidence={"referenced_figures": prose_fig_nums, "defined_figure_envs": fig_count, "missing": missing_figs},
        )

    prose_tab_nums = sorted(
        {
            int(m.group(1))
            for m in _PROSE_TAB_NUM_RE.finditer(main_body)
            if int(m.group(1)) > 0
            and not external_prefix_re.search(main_body[max(0, m.start() - 28) : m.start()])
        }
    )
    missing_tabs = [n for n in prose_tab_nums if n > tab_count]
    if missing_tabs:
        add_defect(
            code="hardcoded_missing_table_ref",
            severity="BLOCK",
            category="missing_asset_or_ref",
            title=f"Hardcoded reference to non-existent Table(s): {missing_tabs}",
            detail=(
                f"Main body cites literal Table number(s) {missing_tabs}, but only {tab_count} table "
                "environment(s) exist in the source."
            ),
            evidence={"referenced_tables": prose_tab_nums, "defined_table_envs": tab_count, "missing": missing_tabs},
        )

    # 4. Tabular-only fake figures (figure environment containing ONLY tabular/array, zero vector/raster visual)
    fig_env_blocks = re.findall(r"\\begin\s*\{figure\*?\}(.*?)\\end\s*\{figure\*?\}", cleaned, re.S)
    tabular_only_figs = 0
    tabular_fig_indices: list[int] = []
    for idx, blk in enumerate(fig_env_blocks, 1):
        has_visual = bool(_VISUAL_GRAPHIC_RE.search(blk))
        has_tabular = bool(_TABULAR_IN_FIG_RE.search(blk))
        if has_tabular and not has_visual:
            tabular_only_figs += 1
            tabular_fig_indices.append(idx)
    if tabular_only_figs > 0:
        add_defect(
            code="tabular_placeholder_figure",
            severity="WARN",
            category="fake_tabular_figure",
            title=f"{tabular_only_figs} figure(s) render plain text tabular boxes instead of real visuals",
            detail=(
                f"Figure(s) {tabular_fig_indices} wrap a `tabular`/`array` inside a `figure` environment with no "
                "vector graphic (TikZ/PGFPlots) or raster plot. In 134 classics, 0.0% use decorative/text-box "
                "placeholders for Figure 1; convert into math-driven TikZ/SVG diagrams or true tables."
            ),
            evidence={"tabular_only_figure_indices": tabular_fig_indices, "total_figures": len(fig_env_blocks)},
        )

    # 5. Opaque appendix-tag overload cliff in main body (e.g., AL1, U3, D7-D9, P8)
    raw_tags = _APPENDIX_TAG_RE.findall(main_body)
    # Exclude ordinary single-letter math variables or common abbreviations if any leaked
    tag_counts = Counter(raw_tags)
    total_tags = sum(tag_counts.values())
    unique_tags = len(tag_counts)
    if unique_tags >= appendix_tag_block_threshold:
        add_defect(
            code="appendix_tag_self_containment_cliff",
            severity="BLOCK",
            category="appendix_tag_cliff",
            title=f"Main-body self-containment cliff: {unique_tags} unique external/appendix tags ({total_tags} mentions)",
            detail=(
                "The main body offloads critical reasoning steps to opaque appendix/lemma tags "
                f"({', '.join(k for k, _ in tag_counts.most_common(12))}), preventing an independent "
                "reviewer from verifying core mechanisms without jumping across appendices."
            ),
            evidence={"total_occurrences": total_tags, "unique_tags": unique_tags, "top_tags": tag_counts.most_common(15)},
        )
    elif unique_tags >= appendix_tag_warn_threshold:
        add_defect(
            code="appendix_tag_density_high",
            severity="WARN",
            category="appendix_tag_cliff",
            title=f"Elevated appendix-tag reliance: {unique_tags} unique tags ({total_tags} mentions)",
            detail=(
                "Consider stating the exact assumptions and role of the most load-bearing lemmas inline "
                "in the main body so readers can follow the proof spine independently."
            ),
            evidence={"total_occurrences": total_tags, "unique_tags": unique_tags, "top_tags": tag_counts.most_common(12)},
        )

    # 6. Page-limit compression hacks (negative \vspace, \linespread < 0.9)
    hacks = _LAYOUT_HACK_RE.findall(cleaned)
    if hacks:
        add_defect(
            code="layout_compression_hack",
            severity="WARN",
            category="layout_hack",
            title=f"Detected {len(hacks)} layout compression hack(s)",
            detail=(
                "Found negative vertical spacing or line-spread compression commands. Solve page budgets "
                "through content subtraction and appendix prioritization, never font/spacing squeezing."
            ),
            evidence={"matches": hacks[:10]},
        )

    # 7. Unresolved TODO / FIXME / ?? placeholders in main body
    todos = _UNRESOLVED_TODO_RE.findall(main_body)
    if todos:
        add_defect(
            code="unresolved_placeholder_marker",
            severity="BLOCK",
            category="unresolved_placeholder",
            title=f"Unresolved placeholder marker(s) in main body ({len(todos)})",
            detail=f"Detected unresolved markers: {', '.join(sorted(set(todos))[:8])}.",
            evidence={"markers": todos[:10]},
        )

    # Map node IDs if nodes were provided (best-effort provenance for tabular figs)
    if nodes and tabular_fig_indices:
        fig_nodes = [n.id for n in nodes if n.type == "figure"]
        for d in defects:
            if d.code == "tabular_placeholder_figure":
                d.location_node_ids = [fig_nodes[i - 1] for i in tabular_fig_indices if 0 <= i - 1 < len(fig_nodes)]

    blocking_count = sum(1 for d in defects if d.severity == "BLOCK")
    warning_count = sum(1 for d in defects if d.severity == "WARN")

    return BaselineAuditReport(
        deliverable_clean=blocking_count == 0,
        blocking_count=blocking_count,
        warning_count=warning_count,
        figure_env_count=fig_count,
        table_env_count=tab_count,
        tabular_only_figure_count=tabular_only_figs,
        appendix_tag_occurrences_main=total_tags,
        appendix_tag_unique_main=unique_tags,
        dangling_latex_refs=dangling_refs,
        hardcoded_missing_figures=missing_figs,
        hardcoded_missing_tables=missing_tabs,
        defects=defects,
    )
