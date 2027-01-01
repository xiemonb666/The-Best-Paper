"""Validate the exact bytes used by the merged preview and the exporter."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from paperstudio.ingest.common import bib_keys
from paperstudio.models import PatchOp, ProjectState, Proposal, ValidationCheck, ValidationReport
from paperstudio.patch.engine import PatchError, _merge_for_review, effective_ops, is_annotation

from ._checks import attribute, finding, report
from ._measurements import percentage_basis_checks, plot_changes
from ._science import (
    _ALPHA_TOKEN, _compare_science, _edit_finding, _fenced_finding, citation_binding_changed, negation_binding_changed,
)
from ._semantics import semantic_changes
from ._syntax import expand_latex_inputs, is_structural_command, scan, visible, without_links
from ._trust import untrusted_instructions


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
    math_spans: list[tuple[int, int]] = field(default_factory=list)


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

    doc.text = files[entry] if markdown else expand_latex_inputs(entry, files, doc.issues)
    syntax = scan(doc.text, markdown)
    doc.math_spans = syntax.math_spans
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
        uncertain = code == "unverified_citation"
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
_USE_TOKEN = re.compile(r"(?<![\w\\])(?:\\[A-Za-z]+(?!\w)|\w+(?:-\w+)*)")
_MATH_PREFIX = re.compile(r"(?:\$|\\\()\s*\Z")
_DEFINING_PREFIX = re.compile(_DEFINE_BEFORE + r"\Z")
_DEFINING_SUFFIX = re.compile(_DEFINE_AFTER)
_WORD_CHAR = re.compile(r"\w")


def _definitions(text: str) -> dict[str, int]:
    definitions = {}
    for match in _DEFINITION.finditer(text):
        group = match.lastindex
        term = match[group]
        if is_structural_command(term):
            continue
        start, end = match.span(group)
        wrapped = text[max(0, start - 2):start].endswith(("$", r"\("))
        if not wrapped and term.isalpha() and not term.isupper():
            if term.casefold() in _FUNCTION_WORDS:
                continue
            if len(term) > 1 and term.islower() and not _EXPLICIT_DEFINITION.match(text, end):
                continue
        definitions.setdefault(term, start)
    return definitions


def _first_uses(text: str, terms: set[str]) -> dict[str, int]:
    """Index all requested symbols in one pass, including uses in e.g. ARC-based."""
    uses = {}
    if not terms:
        return uses
    # A defined name may itself contain hyphens, as in "GPT-4-based".
    compound_lengths: dict[str, set[int]] = {}
    for term in terms:
        if "-" in term:
            compound_lengths.setdefault(term.partition("-")[0], set()).add(len(term))

    def record(term: str, pos: int) -> None:
        if term not in terms or term in uses or is_structural_command(term):
            return
        # A mathematical $a$ does not turn every English article into a use.
        if term not in _FUNCTION_WORDS or _MATH_PREFIX.search(text, max(0, pos - 64), pos):
            uses[term] = pos

    for match in _USE_TOKEN.finditer(text):
        token, start = match[0], match.start()
        record(token, start)
        if "-" in token:
            for part in token.split("-"):
                record(part, start)
                for width in compound_lengths.get(part, ()):
                    end = start + width
                    if end == match.end() or end < match.end() and text[end] == "-":
                        record(text[start:end], start)
                start += len(part) + 1
        if len(uses) == len(terms):
            break
    return uses


def _phrase_use(term: str, text: str) -> int | None:
    """Dependency terms may also be arbitrary phrases, unlike defined symbols."""
    pos = text.find(term)
    while pos >= 0:
        if (not pos or text[pos - 1] != "\\" and not _WORD_CHAR.match(text, pos - 1)) and (
                not _WORD_CHAR.match(text, pos + len(term))):
            return pos
        pos = text.find(term, pos + 1)
    return None


def _definition_checks(before: str, after: str, definitions: dict[str, int],
                       old: dict[str, int] | None = None,
                       uses: dict[str, int] | None = None) -> list[ValidationCheck]:
    checks = []
    if old is None:
        old = definitions if before == after else _definitions(before)
    if uses is None:
        uses = _first_uses(after, old.keys() | definitions.keys())
    prior_uses = _first_uses(before, old.keys() & definitions.keys()) if before != after else uses
    for term in sorted(old.keys() | definitions.keys()):
        use = uses.get(term)
        if use is None or use >= definitions.get(term, len(after)):
            continue
        prior = prior_uses.get(term)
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


def _changes_source(op: PatchOp, originals: dict[str, bytes]) -> bool:
    a, target = op.anchor, op.target_anchor
    if a.source_file_id not in originals:
        return False
    if op.op == "insert":
        return bool(op.new_text)
    if op.op == "delete":
        if target and target.source_file_id == a.source_file_id and target.byte_start in (
                a.byte_start, a.byte_end):
            return False
        return a.byte_end > a.byte_start
    return not is_annotation(op, originals)


def _active_proposals(state: ProjectState, originals: dict[str, bytes],
                      selected_ids: set[str] | None) -> list[Proposal]:
    """A decision can select a finding, a verbatim annotation or an empty custom edit."""
    return [
        p for p in state.proposals
        if (p.id in selected_ids if selected_ids is not None else p.status in {"accept", "custom"})
        and any(_changes_source(op, originals) for op in effective_ops(p))
    ]


# Only atomic variables are renameable. In particular, changing a TeX operator,
# a function such as \sin, an index value or an English word is not a renaming.
_VARIABLE = re.compile(
    r"[A-Za-zΑ-Ωα-ω]|\\(?:alpha|beta|gamma|delta|epsilon|zeta|eta|theta|iota|kappa|lambda|"
    r"mu|nu|xi|omicron|pi|rho|sigma|tau|upsilon|phi|chi|psi|omega|varepsilon|vartheta|"
    r"varpi|varrho|varsigma|varphi|Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Upsilon|Phi|Psi|Omega)"
)


_MATH_ATOM = re.compile(r"\\[A-Za-z]+|[A-Za-zΑ-Ωα-ω]")
_TEXT_MATH = re.compile(r"\\(?:text\w*|operatorname)\s*\{")
_NAMED_MODEL = re.compile(r"\b(?:model|method|system|variant|group|algorithm)\s*(?:\$|\\\()\s*$", re.I)


def _alpha_candidate(proposal: Proposal, originals: dict[str, bytes], markdown: bool,
                     spans: dict[str, set[tuple[int, int]]]) -> dict[str, str]:
    mapping = {}
    for op in effective_ops(proposal):
        a = op.anchor
        if op.op != "replace" or op.target_anchor or a.source_file_id not in originals:
            return {}
        fid = a.source_file_id
        try:
            prior = originals[fid][a.byte_start:a.byte_end].decode("utf-8")
            if fid not in spans:
                text = without_links(visible(originals[fid].decode("utf-8"), markdown)[0])
                spans[fid] = {
                    m.span() for lo, hi in scan(text, markdown).math_spans
                    for m in _ALPHA_TOKEN.finditer(text, lo, hi) if _VARIABLE.fullmatch(m[0])
                }
        except UnicodeDecodeError:
            return {}
        if _ALPHA_TOKEN.split(prior) != _ALPHA_TOKEN.split(op.new_text):
            return {}
        for match, new in zip(_ALPHA_TOKEN.finditer(prior), _ALPHA_TOKEN.findall(op.new_text), strict=True):
            old = match[0]
            if old == new:
                continue
            where = a.char_start + match.start(), a.char_start + match.end()
            if where not in spans[fid] or not _VARIABLE.fullmatch(new):
                return {}
            if mapping.setdefault(old, new) != new:
                return {}
    return mapping


def _alpha_projection(doc: _Document, mapping: dict[str, str], *, original: bool) -> list[str] | None:
    """Compare every affected expression in reading order, including repeated inputs."""
    if any(code in {"scan_limit", "missing_source", "missing_include", "include_cycle",
                    "invalid_encoding", "math_delimiter_balance", "unclosed_fence"}
           for code, _ in doc.issues):
        return None
    source, target = set(mapping), set(mapping.values())
    expected, forbidden = (source, target) if original else (target, source)
    text = without_links(doc.text)
    expressions = []
    seen = set()
    cursor = 0
    bare = source - {"a", "A", "I"}  # English articles and pronouns outside math
    for start, end in doc.math_spans:
        # A bare occurrence outside math might be a use of the same variable.
        # Do not infer equivalence when its role is ambiguous.
        if bare.intersection(_ALPHA_TOKEN.findall(text, cursor, start)):
            return None
        cursor = end
        # Juxtaposition is multiplication in TeX. An unchanged "$xy$" is
        # still a use of x even though a prose tokenizer sees one word.
        tokens = set(_MATH_ATOM.findall(text, start, end))
        if tokens & forbidden:
            return None  # capture in the source or an unrenamed occurrence in the result
        affected = tokens & expected
        if affected:
            if (_TEXT_MATH.search(text, start, end)
                    or _NAMED_MODEL.search(text, max(0, start - 48), start)):
                return None
            seen.update(affected)
            formula = text[start:end]
            expressions.append(_MATH_ATOM.sub(lambda m: mapping.get(m[0], m[0]), formula)
                               if original else formula)
    if seen != expected or bare.intersection(_ALPHA_TOKEN.findall(text, cursor)):
        return None
    return expressions


def _verified_alpha(proposals: list[Proposal], originals: dict[str, bytes],
                    old: _Document, new: _Document, markdown: bool) -> dict[str, dict[str, str]]:
    spans = {}
    candidates = {p.id: _alpha_candidate(p, originals, markdown, spans) for p in proposals}
    mapping = {}
    for changes in candidates.values():
        for old_name, new_name in changes.items():
            if mapping.setdefault(old_name, new_name) != new_name:
                return {}
    if not mapping or len(set(mapping.values())) != len(mapping):
        return {}
    before = _alpha_projection(old, mapping, original=True)
    if before is None or before != _alpha_projection(new, mapping, original=False):
        return {}
    return {pid: changes for pid, changes in candidates.items() if changes}


def verified_alpha_renamings(state: ProjectState, originals: dict[str, bytes], merged: dict[str, bytes],
                             *, selected_ids: set[str] | None = None) -> dict[str, dict[str, str]]:
    """Return only substitutions proved globally consistent for this exact snapshot."""
    candidates = [p for p in _active_proposals(state, originals, selected_ids)
                  if p.guard_exempt_intent == "global_alpha_renaming"]
    if not candidates:
        return {}
    return _verified_alpha(candidates, originals, _document(state, originals), _document(state, merged),
                           state.project.format != "latex")


def _position(proposal: Proposal, text: str) -> int | None:
    """Use the actual merged wording. Ambiguous locations cannot prove a violation."""
    positions = []
    for op in effective_ops(proposal):
        value = op.new_text.strip()
        if value and text.count(value) == 1:
            positions.append(text.index(value))
    return min(positions, default=None)


def _dependencies(state: ProjectState, selected: set[str], text: str,
                  definitions: dict[str, int], prose: str, uses: dict[str, int]) -> list[ValidationCheck]:
    proposals = {p.id: p for p in state.proposals}
    checks = []
    for dep in state.dependencies:
        # Provenance links associate a claim with its source span. They never
        # turn a different proposal into a prerequisite for applying an edit.
        if dep.kind == "claim_evidence":
            continue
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
            if is_structural_command(term):
                continue
            use = uses.get(term)
            if term and use is None and not _USE_TOKEN.fullmatch(term):
                use = _phrase_use(term, prose)
            if term and (use is None or definitions.get(term, len(prose)) <= use):
                continue
            if term and (_DEFINING_PREFIX.search(prose, max(0, use - 128), use) or
                         _DEFINING_SUFFIX.match(prose, use + len(term))):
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
            "dependency_" + dep.kind, status, message,
            proposal_id=source, resolution_options=options,
            details={"source_proposal_id": source, "target_proposal_id": target, "kind": dep.kind,
                     "reason": dep.reason},
        ))
    return checks


_BINDING_CHECKS = {
    "negation_drift": (negation_binding_changed, "Negation now applies to a different statement."),
    "citation_binding_drift": (citation_binding_changed, "The citation now supports a different claim."),
}


def _attribute_merged(state: ProjectState, originals: dict[str, bytes], merged: dict[str, bytes],
                      active: list[Proposal], old: _Document, new: _Document,
                      checks: list[ValidationCheck]) -> None:
    """Use leave-one-out replays only for newly introduced hard findings.

    A changed diagnostic count implicates an edit even when another edit
    independently introduces the same error. Never infer authorship from
    the order of selected proposals or from their cached validation status.
    """
    hard = [check for check in checks if check.status == "BLOCK"]
    if not active or not hard:
        return

    selected = [p if p.status == "custom" else p.model_copy(update={"status": "accept"}) for p in active]

    def replay(exclude=None):
        subset = state.model_copy(update={"proposals": [p for p in selected if p.id != exclude]})
        # A blocked edit must still be replayable to identify its owner. This
        # diagnostic copy never becomes an executable patch or export.
        return _merge_for_review(subset, originals, shared_policy="all_occurrences", compute_reverse=False).merged

    owners = [[] for _ in hard]
    try:
        if replay() != merged:
            return
        for proposal in active:
            other = old if len(active) == 1 else _document(state, replay(proposal.id))
            remaining = {(c.code, c.details["key"]): c.details["count"] for c in _structure(old, other)}
            for check, contributors in zip(hard, owners, strict=True):
                if reason := check.details.get("reason"):
                    # A standalone polarity reversal need not transfer a
                    # negation between two clauses. Replay the same detector.
                    implicated = (_compare_science(old.text, other.text, "")["reason"] != reason
                                  or _compare_science(other.text, new.text, "")["reason"] == reason)
                elif check.code in _BINDING_CHECKS:
                    changed, _ = _BINDING_CHECKS[check.code]
                    implicated = not changed(old.text, other.text) or changed(other.text, new.text)
                else:
                    key = check.code, check.details["key"]
                    implicated = remaining.get(key, 0) < check.details["count"]
                if implicated:
                    contributors.append(proposal)
    except PatchError:
        # A subset may not be replayable. Keep the hard finding unattributed.
        return
    for check, contributors in zip(hard, owners, strict=True):
        attribute(check, contributors or active)


def validate_merged(state: ProjectState, originals: dict[str, bytes], merged: dict[str, bytes],
                    *, selected_ids: set[str] | None = None,
                    reviewed: dict[str, ValidationReport] | None = None) -> ValidationReport:
    """Assess the chosen revision, including pending edits only when explicitly selected."""
    active = _active_proposals(state, originals, selected_ids)
    old, new = _document(state, originals), _document(state, merged)
    checks = _structure(old, new)
    if old.text != new.text:
        for code, (changed, message) in _BINDING_CHECKS.items():
            if changed(old.text, new.text):
                checks.append(finding(code, "BLOCK", message))
    _attribute_merged(state, originals, merged, active, old, new, checks)
    candidates = [p for p in active if p.guard_exempt_intent == "global_alpha_renaming"]
    verified = _verified_alpha(candidates, originals, old, new, state.project.format != "latex") if candidates else {}
    # Recheck the assembled prose to catch changes split across transactions.
    # Keep joint findings independent of per-proposal acknowledgements.
    if old.text != new.text:
        _, _, plot_checks = plot_changes(old.text, new.text)
        basis_checks = percentage_basis_checks(old.text, new.text)
        for check in [*semantic_changes(old.text, new.text), *plot_checks, *basis_checks]:
            attribute(check, active)
            checks.append(check)
        # Compare the complete, visible revision. Only substitutions already
        # verified on this exact source and target may change a variable name.
        baseline = old.text
        if verified:
            mapping = {k: v for changes in verified.values() for k, v in changes.items()}
            baseline = _ALPHA_TOKEN.sub(lambda m: mapping.get(m[0], m[0]), baseline)
        verdict = _compare_science(baseline, new.text, state.project.entrypoint)
        if check := _edit_finding(verdict, baseline, new.text, checks):
            _attribute_merged(state, originals, merged, active, old, new, [check])
            checks.append(check)
    # Inspect raw source before any comments, verbatim content or secondary
    # files can disappear from the rendered manuscript.
    for source in state.files:
        # Ingest records non-editable SVG and plot sources with encoding=None.
        text_asset = source.path.casefold().endswith((".svg", ".tikz", ".pgf", ".tex", ".md", ".csv", ".tsv"))
        if source.id not in merged or not (source.encoding or text_asset):
            continue
        try:
            raw = merged[source.id].decode(source.encoding or "utf-8-sig", errors="replace")
        except (UnicodeError, LookupError):
            continue  # The structural scanner reports invalid source encodings.
        if source.path.casefold().endswith((".md", ".markdown")):
            previous = originals.get(source.id, b"").decode(source.encoding or "utf-8-sig", errors="replace")
            if check := _fenced_finding(previous, raw, source.id):
                attribute(check, active)
                checks.append(check)
        for check in untrusted_instructions(raw):
            check.details["source_file_id"] = source.id
            checks.append(check)
    # Only the service's fresh, digest-checked review can cover a finding,
    # and only when its unique owner accounts for that merged violation.
    if reviewed:
        covered = {(pid, c.code, c.details.get("reason")) for pid, review in reviewed.items() for c in review.checks
                   if c.proposal_id == pid and (c.code in _BINDING_CHECKS or c.details.get("reason")) and (
                       c.status == "BLOCK" or c.status == "WARN" and c.details.get("author_acknowledged") is True)}
        checks = [c for c in checks if (c.proposal_id, c.code, c.details.get("reason")) not in covered]
    if candidates:
        for proposal in candidates:
            if proposal.id not in verified:
                checks.append(finding(
                    "unverified_alpha_renaming", "BLOCK",
                    "The edit is not a consistent, capture-free renaming across the manuscript.",
                    proposal_id=proposal.id, resolution_options=["edit_self_contained"],
                ))
    after = without_links(new.text)
    before = after if old.text == new.text else without_links(old.text)
    definitions = _definitions(after)
    prior = definitions if before == after else _definitions(before)
    terms = prior.keys() | definitions.keys()
    terms.update(dep.term.strip().strip("$") for dep in state.dependencies
                 if dep.kind == "requires_definition" and dep.term)
    uses = _first_uses(after, terms)
    checks.extend(_definition_checks(before, after, definitions, prior, uses))
    checks.extend(_dependencies(state, {p.id for p in active}, new.text, definitions, after, uses))
    return report(checks)
