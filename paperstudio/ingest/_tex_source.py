"""Tokenize the shared active TeX stream while retaining physical source locations."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

_LEX = re.compile(r"\\([A-Za-z@]+|.)|\$\$|[{}$]|[^\\{}$\r\n]+", re.S)
_NEWLINE = re.compile(r"\r\n?|\n")


def _source_runs(events):
    """Rejoin adjacent tokens of one source span or one macro expansion."""
    first = previous = None
    start = end = 0
    for event in events:
        if previous is not None:
            same_source = previous.file == event.file and previous.occurrence == event.occurrence
            if event.macro or previous.macro:
                adjacent = (event.macro == previous.macro and event.char_start == previous.char_start
                            and event.definitions == previous.definitions)
            else:
                adjacent = (previous.char_end == event.char_start
                            and len(previous.text) == previous.char_end - previous.char_start
                            and len(event.text) == event.char_end - event.char_start)
            if not same_source or not adjacent:
                yield first, start, end
                start, first = end, None
        first = first or event
        previous = event
        end += len(event.text)
    if first is not None:
        yield first, start, end


class SourceWalker:
    """Feed a structural consumer from the same execution trace used for import."""

    def __init__(self, root: Path, files: dict[str, bytes] | None, manuscript=None):
        self.root = root
        self.files = files
        self.manuscript = manuscript
        self.scope = getattr(manuscript, "scope", None)
        self.issues: list[dict] = []
        self.finished = False
        self.occurrences = Counter()
        self.scopes: list[str] = []
        self.theorems: set[str] = set()
        self.input_lookup = None

    def issue(self, at, code, detail):
        self.issues.append({**at, "code": code, "detail": detail})

    def _pop_scope(self, at):
        if self.scopes:
            self.scopes.pop()
        else:
            self.issue(at, "unmatched_group", "Unexpected closing group")

    def visit(self, name):
        from ._tex_scope import analyze_tex

        scope = self.scope
        if scope is None:
            scope = analyze_tex(name, self.files, root=self.root, manuscript=self.manuscript,
                                input_lookup=self.input_lookup)
            self.scope = scope
        self.occurrences = scope.occurrences.copy()
        self.theorems = scope.theorems
        self.issues.extend({"page": None, **issue} for issue in scope.issues)
        text = scope.projection
        pos = 0
        # A consumer may skip a complete argument spanning events (e.g. an input
        # in a footnote). Never re-enter a skipped event or attribute its prose
        # to the next physical source. Commands can still read across events.
        for event, start, end in _source_runs(scope.events):
            if pos >= end:
                continue
            last, line = start, event.line
            pos = max(pos, start)
            while not self.finished and (token := _LEX.search(text, pos, end)):
                cmd = token[1] or ""
                offset = event.char_start
                if not event.macro:
                    line += sum(1 for _ in _NEWLINE.finditer(text, last, token.start()))
                    last = token.start()
                    offset += last - start
                at = dict(file=event.file, occurrence=event.occurrence, line=line,
                          char_start=offset, page=None)
                if event.macro and event.definitions:
                    definition = event.definitions[-1]
                    at.update(macro=event.macro, defined_in=definition.file,
                              definition_line=definition.line)
                if token[0] == "{" or cmd in {"begingroup", "begin"}:
                    self.scopes.append(token[0])
                pos = self.consume(cmd, token[0], text, token.end(), at)
                if token[0] == "}" or cmd in {"endgroup", "end"}:
                    self._pop_scope(at)
            if self.finished:
                break

    def consume(self, cmd, literal, text, pos, at):
        """Consume a token and return the cursor after any literal arguments."""
        raise NotImplementedError
