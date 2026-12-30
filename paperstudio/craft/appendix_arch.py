"""Appendix Architecture, Proof-Dependency DAG, and Navigation Map engine (v11.0)."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import Field

from paperstudio.models import Schema

_SECTION_RE = re.compile(r"\\section\*?\s*\{([^{}]+)\}(?:\s*\\label\s*\{([^{}]+)\})?")
_THEOREM_RE = re.compile(
    r"\\begin\s*\{(theorem|theorem[A-Z]|lemma|proposition|corollary)\*?\}(?:\[([^\]]*)\])?"
    r"([\s\S]*?)\\end\s*\{\1\*?\}",
    re.I,
)
_PROOF_RE = re.compile(r"\\begin\s*\{proof\}(?:\[([^\]]*)\])?([\s\S]*?)\\end\s*\{proof\}", re.I)
_LABEL_RE = re.compile(r"\\label\s*\{([^{}]+)\}")
_REF_RE = re.compile(r"\\(?:eq|auto|c|C|page|app)?ref\*?\s*\{([^{}]+)\}")
_APPLINK_RE = re.compile(
    r"\\applink\*?\s*(?:\[[^]]*\]\s*)?\{([^{}#]+)\}(?:\s*\{([^{}]*)\})?"
)
_PLAIN_APP_REF_RE = re.compile(r"\bAppend(?:ix|ices)\s+([A-Z][A-Za-z0-9\-]*)\b")
_ASSUMPTION_RE = re.compile(r"\\begin\s*\{assumption\*?\}|\\paragraph\s*\{Assumptions?\b", re.I)


class AppendixSectionEntry(Schema):
    letter_or_id: str
    title: str
    label: str | None = None
    word_count: int = 0
    proof_count: int = 0
    lemma_count: int = 0
    figure_count: int = 0
    table_count: int = 0
    referenced_from_main: bool = False
    referencing_main_sections: list[str] = Field(default_factory=list)
    contains_new_assumptions: bool = False
    long_proofs_missing_roadmap: int = 0


class TheoremProofLink(Schema):
    theorem_kind: str
    theorem_label: str | None = None
    theorem_preview: str
    zone: Literal["main", "appendix"]
    has_inline_proof: bool = False
    referenced_proof_targets: list[str] = Field(default_factory=list)
    traceable: bool = False


class AppendixNavigationMap(Schema):
    has_appendix: bool
    applink_targets: list[str] = Field(default_factory=list)
    appendix_sections: list[AppendixSectionEntry] = Field(default_factory=list)
    theorem_links: list[TheoremProofLink] = Field(default_factory=list)
    orphan_appendix_sections: list[str] = Field(default_factory=list)
    untraced_main_theorems: list[str] = Field(default_factory=list)
    unlinked_plain_text_appendix_refs: list[str] = Field(default_factory=list)
    hidden_appendix_assumptions: list[str] = Field(default_factory=list)
    markdown_table: str = ""


def _split_main_and_appendix(tex: str) -> tuple[str, str]:
    clean = re.sub(r"(?<!\\)%[^\n]*", "", tex)
    m = re.search(r"\\appendix(?![a-zA-Z@])|\\begin\s*\{appendices\}", clean)
    if not m:
        return clean, ""
    return clean[: m.start()], clean[m.start() :]


def _word_count(text: str) -> int:
    plain = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?", " ", text)
    return len(re.findall(r"[A-Za-z]+(?:[-'][A-Za-z]+)*", plain))


def _applink_targets(text: str) -> set[str]:
    return {m[1].strip() for m in _APPLINK_RE.finditer(text) if m[1].strip()}


def _reference_targets(text: str) -> set[str]:
    return {
        key.strip()
        for group in _REF_RE.findall(text)
        for key in group.split(",")
        if key.strip()
    } | _applink_targets(text)


def build_appendix_navigation_map(tex_source: str) -> AppendixNavigationMap:
    """Analyze main↔appendix handoff, theorem-to-proof traceability, orphan appendices, and proof roadmaps."""
    main_tex, app_tex = _split_main_and_appendix(tex_source)
    # A spliced PDF can have link destinations but no local TeX sections to inspect.
    applinks = _applink_targets(main_tex)
    has_app = bool(app_tex.strip() or applinks)

    # Collect all clickable \ref targets and plain-text "Appendix X" mentions from main body
    main_refs = _reference_targets(main_tex)
    plain_app_mentions = sorted(set(_PLAIN_APP_REF_RE.findall(_APPLINK_RE.sub(" ", main_tex))))

    # Parse main sections for provenance of references
    main_sec_chunks: list[tuple[str, set[str], set[str]]] = []
    sec_matches = list(_SECTION_RE.finditer(main_tex))
    for i, sm in enumerate(sec_matches):
        end = sec_matches[i + 1].start() if i + 1 < len(sec_matches) else len(main_tex)
        body = main_tex[sm.start() : end]
        tags = _applink_targets(body) | set(_PLAIN_APP_REF_RE.findall(body))
        main_sec_chunks.append((sm.group(1).strip(), _reference_targets(body), tags))

    # Parse appendix sections
    app_entries: list[AppendixSectionEntry] = []
    app_labels: set[str] = set(_LABEL_RE.findall(app_tex))
    app_sec_matches = list(_SECTION_RE.finditer(app_tex))
    for i, sm in enumerate(app_sec_matches):
        end = app_sec_matches[i + 1].start() if i + 1 < len(app_sec_matches) else len(app_tex)
        body = app_tex[sm.start() : end]
        letter = chr(ord("A") + (i % 26))
        title = sm.group(1).strip()
        lbl = sm.group(2)
        sec_labels = set(_LABEL_RE.findall(body))
        if lbl:
            sec_labels.add(lbl)

        ref_main_secs: list[str] = []
        for mtitle, mrefs, tags in main_sec_chunks:
            if (mrefs & sec_labels) or letter in tags:
                ref_main_secs.append(mtitle)

        proofs = list(_PROOF_RE.finditer(body))
        long_no_roadmap = 0
        for pm in proofs:
            pw = _word_count(pm.group(2))
            if pw >= 450 and not re.search(r"\b(?:step\s+1|roadmap|overview|we\s+proceed\s+in|first,|outline)\b", pm.group(2)[:600], re.I):
                long_no_roadmap += 1

        app_entries.append(
            AppendixSectionEntry(
                letter_or_id=letter,
                title=title,
                label=lbl,
                word_count=_word_count(body),
                proof_count=len(proofs),
                lemma_count=len(re.findall(r"\\begin\s*\{lemma\*?\}", body, re.I)),
                figure_count=len(re.findall(r"\\begin\s*\{figure\*?\}", body, re.I)),
                table_count=len(re.findall(r"\\begin\s*\{table\*?\}", body, re.I)),
                referenced_from_main=bool(ref_main_secs) or bool(main_refs & sec_labels) or letter in applinks,
                referencing_main_sections=ref_main_secs,
                contains_new_assumptions=bool(_ASSUMPTION_RE.search(body)),
                long_proofs_missing_roadmap=long_no_roadmap,
            )
        )

    # Check main-body theorems for inline proof OR traceable appendix proof reference
    theorem_links: list[TheoremProofLink] = []
    untraced: list[str] = []
    for tm in _THEOREM_RE.finditer(main_tex):
        kind = tm.group(1)
        body = tm.group(3)
        lbl_m = _LABEL_RE.search(body)
        lbl = lbl_m.group(1) if lbl_m else None
        # Inspect immediate neighborhood (next 600 chars) for inline \begin{proof} or appendix pointer
        after = main_tex[tm.end() : tm.end() + 650]
        next_theorem = re.search(r"\\begin\s*\{(?:theorem[A-Z]?|lemma|proposition|corollary)\*?\}|\\section\b", after)
        if next_theorem:
            after = after[:next_theorem.start()]
        has_inline = bool(re.match(r"\s*\\begin\s*\{proof\}", after))
        scope = body + after[:400]
        refs_in_scope = _reference_targets(scope)
        plain_in_scope = _PLAIN_APP_REF_RE.findall(_APPLINK_RE.sub(" ", scope))
        app_targets = sorted(
            (refs_in_scope & app_labels) | _applink_targets(scope) | {f"Appendix {x}" for x in plain_in_scope}
        )
        # Also check if appendix explicitly proves \ref{lbl}
        proved_in_app = bool(lbl and re.search(rf"\\ref\s*\{{{re.escape(lbl)}\}}", app_tex))
        if proved_in_app and lbl:
            app_targets.append(f"appendix_proves:{lbl}")
        traceable = has_inline or bool(app_targets) or proved_in_app
        preview = re.sub(r"\s+", " ", body).strip()[:90]
        theorem_links.append(
            TheoremProofLink(
                theorem_kind=kind,
                theorem_label=lbl,
                theorem_preview=preview,
                zone="main",
                has_inline_proof=has_inline,
                referenced_proof_targets=sorted(set(app_targets)),
                traceable=traceable,
            )
        )
        if not traceable:
            untraced.append(lbl or preview[:45])

    orphans = [f"{e.letter_or_id}: {e.title}" for e in app_entries if not e.referenced_from_main]
    hidden_assumps = [f"{e.letter_or_id}: {e.title}" for e in app_entries if e.contains_new_assumptions]
    # Unlinked plain-text "Appendix X" references that should become clickable \ref{app:...}
    unlinked_plain = [
        f"Appendix {tag}"
        for tag in plain_app_mentions
        if has_app and not any(lbl.lower().endswith(tag.lower()) for lbl in main_refs)
    ]

    # Build human-readable Markdown navigation table
    rows = [
        "| Appendix | Title | Linked Main Sections | Proofs / Lemmas | Figs / Tabs | Words |",
        "|---|---|---|---:|---:|---:|",
    ]
    for e in app_entries:
        ms = ", ".join(e.referencing_main_sections[:3]) or "(unreferenced)"
        rows.append(
            f"| {e.letter_or_id} | {e.title} | {ms} | {e.proof_count} / {e.lemma_count} | "
            f"{e.figure_count} / {e.table_count} | {e.word_count} |"
        )
    md = "\n".join(rows) if app_entries else ""

    return AppendixNavigationMap(
        has_appendix=has_app,
        applink_targets=sorted(applinks),
        appendix_sections=app_entries,
        theorem_links=theorem_links,
        orphan_appendix_sections=orphans,
        untraced_main_theorems=untraced,
        unlinked_plain_text_appendix_refs=unlinked_plain,
        hidden_appendix_assumptions=hidden_assumps,
        markdown_table=md,
    )
