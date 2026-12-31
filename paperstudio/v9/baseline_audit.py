"""Paper Studio v10.0 (upgraded from v9.0) — Layer 0 Whole-Manuscript Baseline Defect & Deliverability Audit.

Separates Track-2 Incremental Edit Fidelity from Whole-Manuscript Deliverability so
inherited defects in the original draft (dangling/hardcoded figure numbers, tabular-only
placeholder figures, trivial TikZ bypasses, missing graphic assets, unresolved citations,
included-file defects, opaque appendix-tag cliffs, layout compression hacks) are explicitly
tracked across ALL \\input/\\include files and NEVER vanish behind '0 edit-introduced regressions'.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from pathlib import Path
from typing import Any, Literal

from paperstudio.citation import measure_citation_layers
from paperstudio.guard._syntax import citation_spans
from paperstudio.models import Schema, StructuralNode

Severity = Literal["BLOCK", "WARN", "INFO"]
DefectCategory = Literal[
    "missing_asset_or_ref",
    "fake_tabular_figure",
    "appendix_tag_cliff",
    "layout_hack",
    "unresolved_placeholder",
    "structural_imbalance",
    "coverage_incomplete",
]
CoverageStatus = Literal["complete", "partial_missing_includes", "entrypoint_only"]

_TEX_COMMENT_RE = re.compile(r"(?<!\\)%[^\n]*")
_REF_CMD_RE = re.compile(r"\\(?:[cC]|auto|eq|page)?ref\*?\s*\{([^}]+)\}")
_LABEL_CMD_RE = re.compile(r"\\label\s*\{([^}]+)\}")
_ENV_BEGIN_RE = re.compile(r"\\begin\s*\{([A-Za-z*]+)\}")
_PROSE_FIG_NUM_RE = re.compile(r"\b(?:Fig(?:ure)?\.?)[\s~]+(\d+)\b")
_PROSE_TAB_NUM_RE = re.compile(r"\b(?:Tab(?:le)?\.?)[\s~]+(\d+)\b")
_APPENDIX_TAG_RE = re.compile(
    r"\b(?:(?:AL|UL|DL|PL|CL)\d+(?:\.\d+)?|"
    # Bare C1–C4 denote local contracts. Keep explicit Appendix C1 / Lemma C1.
    r"(?!C[1-4]\b)[ABCDELPU]\d+(?:[–-][ABCDELPU]?\d+)?|"
    r"Appendix[\s~]+[A-Z](?:\.?\d+)?|(?:Lemma|Theorem)[\s~]+[A-Z]\.?\d+)\b"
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
_TIKZ_BLOCK_RE = re.compile(r"\\begin\s*\{tikzpicture\}(.*?)\\end\s*\{tikzpicture\}", re.S | re.I)
_TIKZ_PRIMITIVE_RE = re.compile(
    r"\\(?:node|draw|path|fill|filldraw|shade|shadedraw|addplot|coordinate|pic|plot)\b"
)
_INCLUDE_TEX_RE = re.compile(r"\\(?:input|include|subfile)\s*\{([^}]+)\}")
_INCLUDEGRAPHICS_RE = re.compile(r"\\includegraphics(?:\[[^\]]*\])?\s*\{([^}]+)\}")
_BIBITEM_RE = re.compile(r"\\bibitem(?:\[[^\]]*\])?\s*\{([^}]+)\}")
_BIB_ENTRY_KEY_RE = re.compile(r"@\w+\s*\{\s*([^,\s]+)\s*,")
_BIBLIOGRAPHY_CMD_RE = re.compile(r"\\(?:bibliography|addbibresource)\s*\{([^}]+)\}")
_APPENDIX_SECTION_RE = re.compile(
    r"\\appendix\b|\\section\*?\s*\{\s*(?:Appendix|Appendices|Supplementary|Proofs)\b", re.I
)
_REF_SECTION_RE = re.compile(
    r"\\(?:bibliography|printbibliography)\b|\\section\*?\s*\{\s*(?:References|Bibliography)\b", re.I
)
_DISCLOSURE_MARKER_RE = re.compile(r"\[(?:AI-DISCLOSURE-PENDING|AUTHOR-RESEARCH-DISCLOSURE-REQUIRED)\]", re.I)
_UNRESOLVED_TODO_RE = re.compile(r"\b(?:TODO|FIXME|TBD|XXX)\b|\?\?+|" + _DISCLOSURE_MARKER_RE.pattern, re.I)
_GRAPHIC_EXTENSIONS = ("", ".pdf", ".png", ".jpg", ".jpeg", ".eps", ".svg")


class BaselineDefect(Schema):
    defect_id: str
    stable_key: str = ""
    code: str
    severity: Severity
    category: DefectCategory
    title: str
    detail: str
    location_node_ids: list[str] = []
    evidence: dict[str, Any] = {}


class BaselineAuditReport(Schema):
    schema_version: str = "10.0"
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
    missing_graphic_assets: list[str] = []
    unresolved_citations: list[str] = []
    citation_layers: dict[str, dict[str, Any]] = {}
    coverage_status: CoverageStatus = "complete"
    included_files: list[str] = []
    missing_included_files: list[str] = []
    defects: list[BaselineDefect] = []


def _strip_comments(text: str) -> str:
    return _TEX_COMMENT_RE.sub("", text)


def _norm_rel(path: str) -> str:
    return path.replace("\\", "/").lstrip("./")


def expand_latex_includes(
    source_tex: str,
    *,
    source_files: dict[str, str] | None = None,
    entrypoint: str = "",
    project_root: Path | None = None,
    max_depth: int = 12,
) -> tuple[str, list[str], list[str], CoverageStatus]:
    """Expand static \\input/\\include/\\subfile directives in reading order.

    Returns (expanded_tex, included_files, missing_files, coverage_status).
    Prevents Exploit C1 (hiding blocking defects inside \\input{body}).
    """
    norm_files: dict[str, str] = {}
    if source_files:
        for k, v in source_files.items():
            norm_files[_norm_rel(k)] = v
    has_file_context = bool(norm_files or project_root is not None)
    included: list[str] = []
    missing: list[str] = []
    entry_dir = Path(_norm_rel(entrypoint)).parent if entrypoint else Path(".")

    def _resolve_target(raw_target: str, current_dir: Path) -> tuple[str | None, str | None]:
        t = _norm_rel(raw_target.strip())
        if not t or t.startswith("\\"):
            return None, None
        candidates: list[str] = []
        for base_dir in (current_dir, Path(".")):
            joined = _norm_rel(str((base_dir / t).as_posix()))
            candidates.append(joined)
            if not joined.lower().endswith(".tex"):
                candidates.append(joined + ".tex")
        seen_c: set[str] = set()
        for cand in candidates:
            if cand in seen_c:
                continue
            seen_c.add(cand)
            if cand in norm_files:
                return cand, norm_files[cand]
            if project_root is not None:
                p = (project_root / cand).resolve()
                try:
                    p.relative_to(project_root.resolve())
                except ValueError:
                    continue
                if p.is_file():
                    return cand, p.read_text(encoding="utf-8", errors="replace")
        return None, None

    def _expand(tex: str, cur_dir: Path, stack: frozenset[str], depth: int) -> str:
        if depth > max_depth:
            return tex
        stripped = _strip_comments(tex)
        out_parts: list[str] = []
        last = 0
        for m in _INCLUDE_TEX_RE.finditer(stripped):
            out_parts.append(stripped[last : m.start()])
            target = m.group(1).strip()
            resolved_key, content = _resolve_target(target, cur_dir)
            if resolved_key is not None and content is not None:
                if resolved_key not in stack:
                    if resolved_key not in included:
                        included.append(resolved_key)
                    out_parts.append("\n")
                    out_parts.append(
                        _expand(
                            content,
                            Path(resolved_key).parent,
                            stack | {resolved_key},
                            depth + 1,
                        )
                    )
                    out_parts.append("\n")
            else:
                if target not in missing:
                    missing.append(target)
                out_parts.append(m.group(0))
            last = m.end()
        out_parts.append(stripped[last:])
        return "".join(out_parts)

    initial_stack = frozenset({_norm_rel(entrypoint)}) if entrypoint else frozenset()
    expanded = _expand(source_tex, entry_dir, initial_stack, 0)
    if missing:
        status: CoverageStatus = (
            "partial_missing_includes" if has_file_context else "entrypoint_only"
        )
    else:
        status = "complete"
    return expanded, included, missing, status


def _is_substantive_tikz(block: str) -> bool:
    """Reject 1-primitive empty/degenerate TikZ shims (DECOY_1 bypass inside tabular figures)."""
    tikz_blocks = _TIKZ_BLOCK_RE.findall(block)
    if not tikz_blocks:
        return False
    for tb in tikz_blocks:
        prims = _TIKZ_PRIMITIVE_RE.findall(tb)
        has_node_label = bool(re.search(r"\\node\b[^{]*\{[^}]*[A-Za-z0-9\\][^}]*\}", tb))
        has_plot = bool(re.search(r"\\(?:addplot|plot)\b", tb))
        # Substantive TikZ inside a tabular-containing figure must have either a plot,
        # labeled nodes + >=2 primitives, or >=3 distinct drawing primitives.
        if has_plot or (has_node_label and len(prims) >= 2) or len(prims) >= 3:
            return True
    return False


def _split_main_body_tex(full_tex: str) -> str:
    """Return text strictly before \\appendix or References for main-body density checks."""
    cleaned = _strip_comments(full_tex)
    cut = len(cleaned)
    for pat in (_APPENDIX_SECTION_RE, _REF_SECTION_RE):
        m = pat.search(cleaned)
        # Never require >15% of file length: in 45-100p papers with huge appendices,
        # an 8-page main body can easily be <15% of total characters!
        if m and m.start() > 200:
            cut = min(cut, m.start())
    return cleaned[:cut]


def _collect_known_bib_keys(
    expanded_tex: str,
    *,
    source_files: dict[str, str] | None = None,
    project_root: Path | None = None,
    explicit_bib_keys: set[str] | None = None,
) -> tuple[set[str], bool]:
    """Collect bibliography keys from embedded \\bibitem and available .bib files."""
    keys: set[str] = set(m.group(1).strip() for m in _BIBITEM_RE.finditer(expanded_tex))
    has_bib_source = bool(keys)
    if explicit_bib_keys is not None:
        keys.update(explicit_bib_keys)
        has_bib_source = True
    if source_files:
        for path, content in source_files.items():
            if path.lower().endswith(".bib"):
                has_bib_source = True
                keys.update(m.group(1).strip() for m in _BIB_ENTRY_KEY_RE.finditer(content))
    if project_root is not None:
        for m in _BIBLIOGRAPHY_CMD_RE.finditer(expanded_tex):
            for raw in m.group(1).split(","):
                name = raw.strip()
                if not name:
                    continue
                cand = name if name.lower().endswith(".bib") else f"{name}.bib"
                p = (project_root / cand).resolve()
                if not p.is_relative_to(project_root.resolve()):
                    continue
                if p.is_file():
                    has_bib_source = True
                    txt = p.read_text(encoding="utf-8", errors="replace")
                    keys.update(km.group(1).strip() for km in _BIB_ENTRY_KEY_RE.finditer(txt))
    return keys, has_bib_source


def _asset_exists(
    raw_asset: str,
    *,
    known_paths: set[str],
    project_root: Path | None,
) -> bool:
    asset = _norm_rel(raw_asset.strip())
    if not asset or asset.startswith("\\"):
        return True
    for ext in _GRAPHIC_EXTENSIONS:
        cand = asset if (ext and asset.lower().endswith(ext)) else f"{asset}{ext}"
        if cand in known_paths:
            return True
        if project_root is not None:
            p = (project_root / cand).resolve()
            try:
                p.relative_to(project_root.resolve())
            except ValueError:
                continue
            if p.is_file():
                return True
    return False


def audit_manuscript_baseline(
    source_tex: str,
    *,
    nodes: list[StructuralNode] | None = None,
    pdf_path: Path | None = None,
    source_files: dict[str, str] | None = None,
    entrypoint: str = "",
    project_root: Path | None = None,
    asset_paths: set[str] | None = None,
    bib_keys: set[str] | None = None,
    verify_assets_and_citations: bool | None = None,
    appendix_tag_warn_threshold: int = 12,
    appendix_tag_block_threshold: int | None = None,
) -> BaselineAuditReport:
    """Audit whole-manuscript integrity across all included files, assets, and citations."""
    expanded, included_files, missing_includes, coverage_status = expand_latex_includes(
        source_tex,
        source_files=source_files,
        entrypoint=entrypoint,
        project_root=project_root,
    )
    cleaned = _strip_comments(expanded)
    main_body = _split_main_body_tex(expanded)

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
        key_material: str = "",
    ) -> None:
        nonlocal counter
        counter += 1
        sig = hashlib.sha1(f"{code}|{key_material or title}".encode("utf-8")).hexdigest()[:8]
        defects.append(
            BaselineDefect(
                defect_id=f"BASE-{counter:02d}",
                stable_key=f"{code}:{sig}",
                code=code,
                severity=severity,
                category=category,  # type: ignore[arg-type]
                title=title,
                detail=detail,
                location_node_ids=list(node_ids or []),
                evidence=dict(evidence or {}),
            )
        )

    # 0. Missing \input / \include files break whole-manuscript coverage!
    if missing_includes:
        sev: Severity = "BLOCK" if (source_files is not None or project_root is not None) else "WARN"
        add_defect(
            code="unresolved_latex_include",
            severity=sev,
            category="coverage_incomplete",
            title=f"Unresolved LaTeX include file(s): {', '.join(missing_includes[:6])}",
            detail=(
                "Whole-manuscript audit could not resolve one or more \\input/\\include directives. "
                "Included files may contain defects invisible to entrypoint-only scanning."
            ),
            evidence={"missing_includes": missing_includes, "coverage_status": coverage_status},
            key_material=",".join(sorted(missing_includes)),
        )

    # 1. Count actual figure & table environments in full expanded document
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
            key_material=",".join(dangling_refs),
        )

    # 2b. Verify \includegraphics assets & \cite keys (closes Exploit C3!)
    should_verify_assets = (
        verify_assets_and_citations
        if verify_assets_and_citations is not None
        else (source_files is not None or project_root is not None or asset_paths is not None)
    )
    known_paths: set[str] = set()
    if source_files:
        known_paths.update(_norm_rel(k) for k in source_files.keys())
    if asset_paths:
        known_paths.update(_norm_rel(k) for k in asset_paths)

    referenced_graphics = sorted(
        {
            m.group(1).strip()
            for m in _INCLUDEGRAPHICS_RE.finditer(cleaned)
            if m.group(1).strip() and "#" not in m.group(1)
        }
    )
    missing_graphics: list[str] = []
    if referenced_graphics and (should_verify_assets or verify_assets_and_citations is not False):
        if should_verify_assets:
            missing_graphics = [
                g
                for g in referenced_graphics
                if not _asset_exists(g, known_paths=known_paths, project_root=project_root)
            ]
        else:
            # Standalone string mode: still flag obviously unresolved local filenames when no
            # project root / file map was provided, instead of silently certifying deliverable_clean!
            missing_graphics = list(referenced_graphics)
    if missing_graphics:
        add_defect(
            code="missing_graphic_asset",
            severity="BLOCK",
            category="missing_asset_or_ref",
            title=f"Unverified or missing graphic asset(s) ({len(missing_graphics)})",
            detail=(
                "The manuscript invokes \\includegraphics for asset(s) not present in the project: "
                + ", ".join(missing_graphics[:8])
            ),
            evidence={"missing_assets": missing_graphics, "asset_context_supplied": should_verify_assets},
            key_material=",".join(missing_graphics),
        )

    cited_keys = sorted({key for _, _, keys in citation_spans(cleaned)
                         for key in keys if not key.startswith("\\")})
    known_bib_keys, has_bib_source = _collect_known_bib_keys(
        cleaned,
        source_files=source_files,
        project_root=project_root,
        explicit_bib_keys=bib_keys,
    )
    citation_layers = measure_citation_layers(
        nodes=nodes or (), pdf_path=pdf_path, source_text=cleaned or None,
        bib_keys=known_bib_keys if has_bib_source else None,
        source_errors=[f"Unresolved input {name}" for name in missing_includes],
    )
    for layer in ("in_text_links", "bibliography"):
        measurement = citation_layers[layer]
        if measurement["status"] in {"EXTRACTION_FAILED", "EVIDENCE_CONFLICT"}:
            add_defect(
                code=f"citation_{layer}_coverage", severity="WARN", category="coverage_incomplete",
                title=f"Citation coverage requires review ({layer})",
                detail=measurement["reason"], evidence={"status": measurement["status"]},
            )
    unresolved_cites: list[str] = []
    if cited_keys and (has_bib_source or verify_assets_and_citations is True):
        unresolved_cites = [k for k in cited_keys if k not in known_bib_keys]
    elif cited_keys and (source_files is not None or project_root is not None):
        # Project context was supplied, citations exist, yet NO .bib / \bibitem defines them!
        unresolved_cites = list(cited_keys)
    if unresolved_cites:
        add_defect(
            code="unresolved_citation_key",
            severity="BLOCK",
            category="missing_asset_or_ref",
            title=f"Unresolved bibliography citation key(s) ({len(unresolved_cites)})",
            detail=(
                "Cited key(s) are not defined in any available .bib file or \\bibitem entry: "
                + ", ".join(unresolved_cites[:10])
            ),
            evidence={"unresolved_citations": unresolved_cites, "has_bib_source": has_bib_source},
            key_material=",".join(unresolved_cites),
        )

    # 3. Hardcoded literal Figure N / Table N references exceeding actual environment count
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
            key_material=",".join(str(x) for x in missing_figs),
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
            key_material=",".join(str(x) for x in missing_tabs),
        )

    # 4. Tabular-only fake figures (AND reject trivial 1mm empty TikZ bypass shims!)
    fig_env_blocks = re.findall(r"\\begin\s*\{figure\*?\}(.*?)\\end\s*\{figure\*?\}", cleaned, re.S)
    tabular_only_figs = 0
    tabular_fig_indices: list[int] = []
    trivial_bypass_indices: list[int] = []
    for idx, blk in enumerate(fig_env_blocks, 1):
        has_tabular = bool(_TABULAR_IN_FIG_RE.search(blk))
        if not has_tabular:
            continue
        has_non_tikz_visual = bool(
            re.search(
                r"\\includegraphics\b|\\begin\s*\{pgfpicture\}|\\begin\s*\{axis\}|"
                r"\\begin\s*\{forest\}|\\begin\s*\{circuitikz\}|\\input\s*\{[^}]*(?:tikz|fig|plot)[^}]*\}",
                blk,
                re.I,
            )
        )
        has_tikz = bool(_TIKZ_BLOCK_RE.search(blk))
        if not has_non_tikz_visual:
            if not has_tikz:
                tabular_only_figs += 1
                tabular_fig_indices.append(idx)
            elif not _is_substantive_tikz(blk):
                tabular_only_figs += 1
                tabular_fig_indices.append(idx)
                trivial_bypass_indices.append(idx)
    if tabular_only_figs > 0:
        detail = (
            f"Figure(s) {tabular_fig_indices} wrap a `tabular`/`array` inside a `figure` environment with no "
            "substantive vector graphic (TikZ/PGFPlots) or raster plot."
        )
        if trivial_bypass_indices:
            detail += (
                f" Figure(s) {trivial_bypass_indices} contain only a degenerate/empty TikZ shim alongside "
                "a tabular box (anti-Goodhart shim rejection)."
            )
        add_defect(
            code="tabular_placeholder_figure",
            severity="WARN",
            category="fake_tabular_figure",
            title=f"{tabular_only_figs} figure(s) render plain text tabular boxes instead of real visuals",
            detail=detail,
            evidence={
                "tabular_only_figure_indices": tabular_fig_indices,
                "trivial_tikz_bypass_indices": trivial_bypass_indices,
                "total_figures": len(fig_env_blocks),
            },
            key_material=",".join(str(x) for x in tabular_fig_indices),
        )

    # 5. Opaque appendix-tag reliance diagnostic (v11: raw tag count alone is WARN unless
    # caller explicitly supplies appendix_tag_block_threshold; real self-containment is judged by
    # claim/proof dependency rather than penalizing rigorous theory papers with 40+ lemmas!)
    raw_tags = _APPENDIX_TAG_RE.findall(main_body)
    tag_counts = Counter(raw_tags)
    total_tags = sum(tag_counts.values())
    unique_tags = len(tag_counts)
    if appendix_tag_block_threshold is not None and unique_tags >= appendix_tag_block_threshold:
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
            key_material=f"cliff:{unique_tags}",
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
            key_material=f"high:{unique_tags}",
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
            key_material=f"hacks:{len(hacks)}",
        )

    # 7. Unresolved TODO / FIXME / ?? placeholders in main body (AND included files!)
    todos = _UNRESOLVED_TODO_RE.findall(main_body)
    # Disclosure statements can also follow the bibliography or appendix.
    todos.extend(_DISCLOSURE_MARKER_RE.findall(cleaned[len(main_body):]))
    if todos:
        add_defect(
            code="unresolved_placeholder_marker",
            severity="BLOCK",
            category="unresolved_placeholder",
            title=f"Unresolved placeholder marker(s) in manuscript ({len(todos)})",
            detail=f"Detected unresolved markers: {', '.join(sorted(set(todos))[:8])}.",
            evidence={"markers": todos[:10]},
            key_material=",".join(sorted(set(todos))),
        )

    # Map node IDs if nodes were provided
    if nodes and tabular_fig_indices:
        fig_nodes = [n.id for n in nodes if n.type == "figure"]
        for d in defects:
            if d.code == "tabular_placeholder_figure":
                d.location_node_ids = [fig_nodes[i - 1] for i in tabular_fig_indices if 0 <= i - 1 < len(fig_nodes)]

    blocking_count = sum(1 for d in defects if d.severity == "BLOCK")
    warning_count = sum(1 for d in defects if d.severity == "WARN")

    return BaselineAuditReport(
        deliverable_clean=blocking_count == 0 and coverage_status != "partial_missing_includes",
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
        missing_graphic_assets=missing_graphics,
        unresolved_citations=unresolved_cites,
        citation_layers=citation_layers,
        coverage_status=coverage_status,
        included_files=included_files,
        missing_included_files=missing_includes,
        defects=defects,
    )
