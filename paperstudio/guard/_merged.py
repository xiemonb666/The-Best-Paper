"""Validate the exact bytes used by the merged preview and the exporter."""

from __future__ import annotations

import posixpath
import re
from collections import Counter
from dataclasses import dataclass, field

from paperstudio.ingest.common import bib_keys
from paperstudio.models import ProjectState, Proposal, ValidationCheck, ValidationReport

from ._checks import finding, report
from ._syntax import scan, visible, without_links


_INCLUDE = re.compile(r"\\(?:input|include)\b\s*(?:\{([^{}\\]+)\}|([^\\{}\s%]+))")
_TERM = r"(?:\\[A-Za-z]+|[A-Za-z][A-Za-z0-9_-]*)"
# In "Let X denote the audit score", only X is defined. Accept imperative
# "Denote ..." or "we denote ...", but never consume the predicate as a second definition.
_DEFINE_BEFORE = (r"(?:(?:\b(?i:let|define|introduce|write|call)|"
                  r"(?im:^[ \t]*denote|(?<=[.!?;])[ \t]+denote|\bwe\s+denote))"
                  r"\s+(?:(?i:the)\s+)?|令|定义|记)"
                  r"\s*(?:\$|\\\(|\\(?:textbf|emph)\{|\*{1,2})?")
_DEFINE_AFTER = (r"(?:\$|\\\)|\}|\*{1,2})?\s*(?:(?i:denotes?|represents?|is defined as|stands for)\b"
                 r"|:=|≔|\\(?:coloneqq|triangleq)\b|表示)")
_DEFINITION = re.compile(
    rf"{_DEFINE_BEFORE}({_TERM})\b|(?<!\w)({_TERM}){_DEFINE_AFTER}"
    rf"|\\(?:newcommand|providecommand|DeclareMathOperator|def)\*?\s*\{{?\s*(\\[A-Za-z]+)"
    r"|\b[A-Za-z][\w-]+(?:\s+[A-Za-z][\w-]+){1,8}\s+\(([A-Z][A-Z0-9-]{1,})\)"
)
_MESSAGES = {
    "brace_balance": "Unmatched grouping brace",
    "math_delimiter_balance": "Unmatched math delimiter",
    "environment_balance": "Unmatched or misnested TeX environment",
    "unclosed_fence": "Unclosed Markdown code fence",
    "duplicate_label": "Duplicate label",
    "missing_reference": "Unresolved reference",
    "missing_citation": "Citation absent from the project bibliography",
    "unverified_citation": "No local bibliography for citation",
    "missing_include": "Unresolved input file",
    "include_cycle": "Circular file inclusion",
    "scan_limit": "Include expansion exceeded the safety limit",
    "invalid_encoding": "Source cannot be decoded",
    "missing_source": "Source bytes are missing",
}


@dataclass
class _Document:
    text: str = ""
    issues: Counter[tuple[str, str]] = field(default_factory=Counter)
    bibliography: set[str] = field(default_factory=set)


def _document(state: ProjectState, data: dict[str, bytes]) -> _Document:
    doc = _Document()
    entry = state.project.entrypoint.replace("\\", "/")
    markdown = state.project.format != "latex"
    files = {}
    bibliography = set()
    has_bib = False
    for source in state.files:
        path = source.path.replace("\\", "/")
        if source.id not in data:
            doc.issues["missing_source", path] += 1
            continue
        if not source.encoding or (markdown and path != entry and not path.endswith(".bib")):
            continue
        try:
            text = data[source.id].decode(source.encoding)
        except (LookupError, UnicodeError):
            doc.issues["invalid_encoding", path] += 1
            continue
        if path.casefold().endswith(".bib"):
            has_bib = True
            bibliography.update(bib_keys(data[source.id]))
        else:
            files[path], unclosed = visible(text, markdown)
            if unclosed:
                doc.issues["unclosed_fence", path] += 1
    if not has_bib:
        bibliography.update(state.bib_keys)
    if entry not in files:
        doc.issues["missing_source", entry] = 1
        return doc

    # Expand only static names found in the provided in-memory project. The
    # compiler's search path and files on the local filesystem are never read.
    occurrences = 0
    expanded_size = 0

    def expand(path: str, chain: tuple[str, ...]) -> str:
        nonlocal occurrences, expanded_size
        if path in chain:
            doc.issues["include_cycle", path] += 1
            return ""
        occurrences += 1
        expanded_size += len(files[path])
        if len(chain) > 100 or occurrences > 10000 or expanded_size > 32_000_000:
            doc.issues["scan_limit", entry] = 1
            return ""

        def include(match):
            name = (match[1] or match[2]).strip()
            extensions = ("",) if posixpath.splitext(name)[1] else (".tex", "")
            for base in ("", posixpath.dirname(path)):
                for ext in extensions:
                    key = posixpath.normpath(posixpath.join(base, name + ext))
                    if key in files:
                        return "\n" + expand(key, chain + (path,)) + "\n"
            doc.issues["missing_include", name] += 1
            return ""

        return _INCLUDE.sub(include, files[path])

    doc.text = files[entry] if markdown else expand(entry, ())
    syntax = scan(doc.text, markdown)
    for issue, count in syntax.issues.items():
        doc.issues[issue, ""] += count
    for label, count in syntax.labels.items():
        if count > 1:
            doc.issues["duplicate_label", label] += count - 1
    for key, count in syntax.refs.items():
        if key not in syntax.labels:
            doc.issues["missing_reference", key] += count
    bibliography.update(syntax.bibitems)
    doc.bibliography = bibliography
    issue = "missing_citation" if has_bib or bibliography else "unverified_citation"
    for key, count in syntax.cites.items():
        if key not in bibliography:
            doc.issues[issue, key] += count
    return doc


def _structure(old: _Document, new: _Document) -> list[ValidationCheck]:
    checks = []
    for (code, key), count in sorted(new.issues.items()):
        if code == "unverified_citation" and key in old.bibliography:
            code = "missing_citation"
        introduced = count > old.issues[code, key]
        uncertain = code in {"unclosed_fence", "unverified_citation", "scan_limit"}
        status = "BLOCK" if introduced and not uncertain else "WARN"
        message = _MESSAGES[code] + (f" ({key})" if key else "") + "."
        if not introduced:
            message = "Pre-existing issue. " + message
        checks.append(finding(code, status, message, details={
            "key": key, "count": count, "pre_existing": not introduced,
        }))
    return checks


def validate_structure(state: ProjectState, originals: dict[str, bytes],
                       merged: dict[str, bytes]) -> ValidationReport:
    """Check post-export syntax against the original project's diagnostics."""
    return report(_structure(_document(state, originals), _document(state, merged)))


_FUNCTION_WORDS = frozenset("""
a an the this our it us that we and or not no to of in on at by for from with as is are
was were be been being its their his her my your which who whom whose what where when
while if then than so but yet also only just even more most some any all each every
both such same other another first second new one two three here there below above now
hence thus hereby into onto over under between through about after before during without
within these those they you he she them how why nor either neither
""".split())
_EXPLICIT_DEFINITION = re.compile(
    r"(?:\}|\*{1,2})?\s*(?:(?i:denotes?|is defined as)\b|:=|\\(?:coloneqq|triangleq)\b|\u2254|\u8868\u793a)"
)


def _definitions(text: str) -> dict[str, int]:
    definitions = {}
    for match in _DEFINITION.finditer(text):
        group = match.lastindex
        term = match[group]
        start, end = match.span(group)
        wrapped = text[max(0, start - 2):start].endswith(("$", r"\("))
        if not wrapped and term.isalpha() and not term.isupper():
            if term.casefold() in _FUNCTION_WORDS:
                continue
            if len(term) > 1 and term.islower() and not _EXPLICIT_DEFINITION.match(text, end):
                continue
        definitions.setdefault(term, start)
    return definitions


def _first_use(term: str, text: str) -> int | None:
    pattern = rf"(?<![\w\\]){re.escape(term)}(?!\w)"
    if term in _FUNCTION_WORDS:
        # A mathematical $a$ does not turn every English article into a use.
        pattern = rf"(?:\$|\\\()\s*(?P<symbol>{pattern})"
        found = re.search(pattern, text)
        return found.start("symbol") if found else None
    if found := re.search(pattern, text):
        return found.start()
    return None


def _definition_checks(before: str, after: str, definitions: dict[str, int]) -> list[ValidationCheck]:
    checks = []
    old = _definitions(before)
    for term in sorted(old.keys() | definitions.keys()):
        use = _first_use(term, after)
        if use is None or use >= definitions.get(term, len(after)):
            continue
        prior = _first_use(term, before)
        existing = term in old and prior is not None and prior < old[term] and term in definitions
        missing = term not in definitions
        message = (f"The definition of {term} was removed but a use remains." if missing else
                   f"{term} is used before its definition. Move the definition earlier.")
        checks.append(finding(
            "undefined_symbol" if missing else "symbol_before_definition", "WARN", message,
            details={"term": term, "use_offset": use, "definition_offset": definitions.get(term),
                     "pre_existing": existing},
            resolution_options=["edit_self_contained"],
        ))
    return checks


def _position(proposal: Proposal, text: str) -> int | None:
    """Use the actual merged wording. Ambiguous locations cannot prove a violation."""
    ops = proposal.custom_ops if proposal.status == "custom" else proposal.suggested_ops
    positions = []
    for op in ops:
        value = op.new_text.strip()
        if value and text.count(value) == 1:
            positions.append(text.index(value))
    return min(positions, default=None)


def _dependencies(state: ProjectState, selected: set[str], text: str,
                  definitions: dict[str, int]) -> list[ValidationCheck]:
    proposals = {p.id: p for p in state.proposals}
    prose = without_links(text)
    checks = []
    for dep in state.dependencies:
        source, target = dep.source_proposal_id, dep.target_proposal_id
        status = "BLOCK"
        options = ["accept_dependencies", "edit_self_contained"]
        if dep.kind == "co_required" and source not in selected:
            source, target = target, source
        if source not in selected:
            continue
        if dep.kind == "conflicts_with":
            if target not in selected:
                continue
            options = ["reject_conflict", "edit_self_contained"]
            message = f"{source} conflicts with {target}. Select at most one."
        elif dep.kind == "ordering" and target in selected:
            consumer = _position(proposals[source], text) if source in proposals else None
            provider = _position(proposals[target], text) if target in proposals else None
            if consumer is None or provider is None:
                status = "WARN"
                message = f"Verify that {target} precedes {source}. The text location is ambiguous."
            elif provider < consumer:
                continue
            else:
                message = f"Move {target} before {source}."
            options = ["reorder", "edit_self_contained"]
        elif dep.kind == "requires_definition" and dep.term:
            term = dep.term.strip().strip("$")
            use = _first_use(term, prose) if term else None
            if term and (use is None or definitions.get(term, len(prose)) <= use):
                continue
            if term and (re.search(_DEFINE_BEFORE + r"\Z", prose[:use]) or
                         re.match(_DEFINE_AFTER, prose[use+len(term):])):
                continue
            if target in selected:
                # A recognized definition provably follows its consumer. If
                # wording is unrecognized, request review without guessing.
                status = "BLOCK" if term in definitions else "WARN"
                message = f"Verify that {target} defines {term} before its use in {source}."
                options = ["reorder", "edit_self_contained"]
            else:
                message = f"{source} uses {term}. Accept {target} or define {term} before use."
        elif target in selected:
            continue
        else:
            message = f"{source} requires {target}. Accept it or make the edit self-contained."
        checks.append(finding(
            "dependency_" + dep.kind, status, message + (f" {dep.reason}" if dep.reason else ""),
            proposal_id=source, resolution_options=options,
            details={"source_proposal_id": source, "target_proposal_id": target, "kind": dep.kind},
        ))
    return checks


def validate_merged(state: ProjectState, originals: dict[str, bytes], merged: dict[str, bytes],
                    *, selected_ids: set[str] | None = None) -> ValidationReport:
    """Assess the chosen revision, including pending edits only when explicitly selected."""
    selected = (selected_ids if selected_ids is not None else
                {p.id for p in state.proposals if p.status in {"accept", "custom"}})
    old, new = _document(state, originals), _document(state, merged)
    checks = _structure(old, new)
    before, after = without_links(old.text), without_links(new.text)
    definitions = _definitions(after)
    checks.extend(_definition_checks(before, after, definitions))
    checks.extend(_dependencies(state, selected, new.text, definitions))
    return report(checks)
