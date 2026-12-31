"""Offline citation evidence for one exact source tree, independent of project caches."""

from __future__ import annotations

import posixpath
import re
from collections import Counter
from collections.abc import Mapping
from typing import Any

from paperstudio.docgraph.models import MeasurementStatus as Status
from paperstudio.guard._syntax import _CITE_CMD, _links, visible
from paperstudio.ingest.latex import (
    _CONDITIONALS, _MACROS, _NEW_IF, _conditional_bounds, _macro_end, _structure_arg,
)
from paperstudio.release import source_snapshot_sha256

from .layers import _field, measure_citation_layers
from .verifier import CitationEntryAudit, _entry, _parse_sources


_COMMAND = re.compile(r"\\([A-Za-z@]+)\*?")
_DOCUMENT = re.compile(r"\s*\{document\}")
_BIB_BOUNDARY = re.compile(r"\\(begin|end)\s*\{thebibliography\}")
_LINK_COMMAND = re.compile(rf"\\(?:{_CITE_CMD}|bibitem)(?![A-Za-z@])")
_DEPENDENCY = re.compile(r"\\(?:input|include|bibliography|addbibresource|bibitem|[a-z]*cite\w*)\b", re.I)
_FRONT = re.compile(r"\A---[ \t]*\r?\n(.*?)^(?:---|\.\.\.)[ \t]*\r?$", re.M | re.S)


class _Tree:
    """Follow literal dependencies only. Never consult the host's TeX search path."""

    def __init__(self, tree, entry, encodings):
        self.tree = tree
        self.entry = entry
        self.encodings = encodings
        self.errors: list[str] = []
        self.bib_errors: list[str] = []
        self.sources: Counter[str] = Counter()
        self.bibs: dict[str, str] = {}
        self.include_only: set[str] | None = None
        self.dynamic_macros: set[str] = set()
        self.conditionals = _CONDITIONALS.copy()
        self.finished = False
        self.expanded_bytes = 0
        self.occurrences = 0

    def read(self, path, errors):
        if path not in self.tree:
            errors.append(f"Missing source file {path}.")
            return ""
        try:
            return self.tree[path].decode(self.encodings.get(path) or "utf-8").removeprefix("\ufeff")
        except (UnicodeError, LookupError):
            errors.append(f"Cannot decode {path}.")
            return ""

    def resolve(self, path, name, *, bib=False):
        name = name.strip()
        if name and "\\" not in name and not name.startswith("/") and ":" not in name:
            exts = (".bib",) if bib and not name.lower().endswith(".bib") else ("",)
            if not bib and not posixpath.splitext(name)[1]:
                exts = (".tex", "")
            for base in (posixpath.dirname(self.entry), posixpath.dirname(path)):
                for ext in exts:
                    target = posixpath.normpath(posixpath.join(base, name + ext))
                    if target in self.tree:
                        return target
        kind = "bibliography" if bib else "include"
        (self.bib_errors if bib else self.errors).append(f"Unresolved {kind} {name!r} in {path}.")
        return None

    def bibliography(self, path, name):
        target = self.resolve(path, name, bib=True)
        if target and target not in self.bibs:
            self.bibs[target] = self.read(target, self.bib_errors)

    def markdown(self):
        text = self.read(self.entry, self.errors)
        self.sources[self.entry] += 1
        if front := _FRONT.match(text):
            lines = front[1].splitlines()
            for i, line in enumerate(lines):
                if match := re.match(r"^bibliography\s*:\s*(.*)$", line):
                    raw = match[1].strip()
                    names = raw.strip("[]").split(",") if raw else []
                    if not raw:
                        for item in lines[i + 1:]:
                            if not (value := re.match(r"^\s*-\s+(.+)$", item)):
                                break
                            names.append(value[1])
                    if not names:
                        self.bib_errors.append("Cannot resolve Markdown bibliography.")
                    for name in names:
                        self.bibliography(self.entry, name.strip().strip("'\""))
            text = text[front.end():]
        text, open_fence = visible(text, markdown=True)
        if open_fence:
            self.errors.append("Unclosed Markdown code fence.")
        return text

    def latex(self, path, stack=()):
        if path in stack:
            self.errors.append(f"Include cycle at {path}.")
            return ""
        self.occurrences += 1
        self.expanded_bytes += len(self.tree.get(path, b""))
        if len(stack) >= 64 or self.occurrences > 4096 or self.expanded_bytes > 32_000_000:
            self.errors.append("Citation scan exceeded the include expansion limit.")
            self.finished = True
            return ""
        self.sources[path] += 1
        text = visible(self.read(path, self.errors), markdown=False)[0]
        chunks = []
        pos = start = 0
        skip_else = {}
        while not self.finished and (token := _COMMAND.search(text, pos)):
            cmd, pos = token[1], token.end()
            replacement = ""
            if cmd in _MACROS:
                end = _macro_end(text, pos, cmd)
                definition = text[pos:end]
                if _DEPENDENCY.search(definition) and (name := _COMMAND.search(definition)):
                    self.dynamic_macros.add(name[1])
                pos = end
            elif cmd in self.dynamic_macros:
                self.errors.append(f"Cannot expand citation macro {cmd} in {path}.")
            elif cmd == "newif" and (switch := _NEW_IF.match(text, pos)):
                self.conditionals.add(switch[1])
                pos = switch.end()
            elif cmd in self.conditionals:
                bounds = _conditional_bounds(text, pos, cmd, self.conditionals)
                if not bounds:
                    self.errors.append(f"Unclosed conditional in {path}.")
                    pos = len(text)
                else:
                    otherwise, close = bounds
                    if cmd == "iftrue":
                        if otherwise:
                            skip_else[otherwise.start()] = close.end()
                    elif cmd == "iffalse":
                        pos = otherwise.end() if otherwise else close.end()
                    else:
                        if _DEPENDENCY.search(text, pos, close.start()):
                            self.errors.append(f"Conditional citation dependencies in {path}.")
                        pos = close.end()
            elif token.start() in skip_else:
                pos = skip_else[token.start()]
            elif cmd == "endinput" or (cmd == "end" and _DOCUMENT.match(text, pos)):
                self.finished = cmd == "end"
                chunks.append(text[start:token.start()])
                return "\n".join(chunks)
            elif cmd in {"input", "include", "includeonly", "bibliography", "addbibresource"}:
                arg = _structure_arg(text, pos, cmd)
                if not arg:
                    errors = self.bib_errors if cmd in {"bibliography", "addbibresource"} else self.errors
                    errors.append(f"Unresolved {cmd} argument in {path}.")
                else:
                    name, pos = arg
                    if cmd == "includeonly":
                        if "\\" in name:
                            self.errors.append(f"Dynamic includeonly declaration in {path}.")
                        self.include_only = {n.strip().removesuffix(".tex") for n in name.split(",")}
                    elif cmd in {"bibliography", "addbibresource"}:
                        for resource in name.split(","):
                            self.bibliography(path, resource)
                    elif (cmd == "input" or self.include_only is None
                          or name.strip().removesuffix(".tex") in self.include_only):
                        if target := self.resolve(path, name):
                            replacement = self.latex(target, (*stack, path))
            else:
                continue
            chunks.extend((text[start:token.start()], replacement))
            start = pos
        if not self.finished:
            chunks.append(text[start:])
        return "\n".join(chunks)


def _source_audit(scan: _Tree, markdown: bool):
    text = scan.markdown() if markdown else scan.latex(scan.entry)
    if not text.strip():
        scan.errors.append("No readable manuscript.")
    counts, inline, nocite = Counter(), Counter(), set()
    commands = 0
    recognized = set()
    boundaries = iter(_BIB_BOUNDARY.finditer(text))
    boundary = next(boundaries, None)
    in_bibliography = False
    for start, _, op, keys in _links(text, markdown):
        if op != "bibitem" and "cite" not in op:
            continue
        while boundary and boundary.start() < start:
            in_bibliography = boundary[1] == "begin"
            boundary = next(boundaries, None)
        recognized.add(start)
        if not keys or any("#" in key or re.search(r"\s", key) for key in keys):
            errors = scan.bib_errors if op in {"bibitem", "nocite"} else scan.errors
            errors.append(f"Unresolved {op} key.")
            continue
        if op == "bibitem":
            inline.update(keys)
        elif op == "nocite":
            nocite.update(keys)
        elif not in_bibliography:
            counts.update(keys)
            commands += 1
    for match in _LINK_COMMAND.finditer(text):
        if match.start() not in recognized:
            errors = scan.bib_errors if match[0].lower() in {r"\bibitem", r"\nocite"} else scan.errors
            errors.append(f"Unresolved citation command {match[0]}.")
    entries = [_entry(kind, key, fields, counts[key])
               for kind, key, fields in _parse_sources(scan.bibs.items(), scan.bib_errors)]
    if scan.bibs and not entries and not scan.bib_errors:
        scan.bib_errors.append("No entries could be parsed from the declared bibliography.")
    entries.extend(CitationEntryAudit(key=key, entry_type="bibitem", cite_count=counts[key],
                                      cited_in_body=bool(counts[key])) for key in inline.elements())
    defined = Counter(e.key for e in entries)
    duplicate = sorted(k for k, n in defined.items() if n > 1)
    requested = counts.keys() | (nocite - {"*"})
    unresolved = sorted(requested - defined.keys())
    errors = list(dict.fromkeys(scan.errors))
    bib_errors = list(dict.fromkeys(errors + scan.bib_errors))
    undefined = [] if bib_errors else unresolved
    observed = {"commands": commands, "keys": len(counts), "key_mentions": sum(counts.values())}
    links = _field(
        Status.EXTRACTION_FAILED if errors else Status.MEASURED if counts else Status.VERIFIED_ABSENT,
        observed if counts and not errors else None, reason=" ".join(errors) or None,
        source_keys=dict(counts), source_occurrences=dict(scan.sources), observed=observed,
        scope="Static source citation commands and bracketed Pandoc citations.",
    )
    conflicts = []
    if undefined:
        conflicts.append(f"Undefined citation keys {undefined}.")
    if duplicate:
        conflicts.append(f"Multiple definitions for {duplicate}.")
    bib_status = (Status.EVIDENCE_CONFLICT if conflicts else Status.EXTRACTION_FAILED if bib_errors
                  else Status.MEASURED if defined else Status.VERIFIED_ABSENT)
    bib = _field(
        bib_status, {"entries": len(entries)} if bib_status == Status.MEASURED else None,
        reason=" ".join(bib_errors + conflicts) or None, defined_keys=sorted(defined),
        undefined_keys=undefined, unresolved_keys=unresolved, duplicate_keys=duplicate,
        bibliography_files=list(scan.bibs), inline_keys=sorted(inline), nocite_keys=sorted(nocite),
        observed_entries=len(entries), complete=not bib_errors,
    )
    no_links = links["status"] == Status.VERIFIED_ABSENT
    absent = no_links and bib_status == Status.VERIFIED_ABSENT
    layers = {
        "in_text_links": links, "bib_presence": bib,
        "external_metadata": _field(
            Status.STRUCTURALLY_NA if absent else Status.EXTRACTION_FAILED,
            reason="No citations or references." if absent else "Offline audit. Registry metadata not checked.",
            checked=False,
        ),
        "claim_text_support": _field(
            Status.STRUCTURALLY_NA if no_links else Status.EXTRACTION_FAILED,
            reason="No citation claims." if no_links else "No claim-to-source passage verification was performed.",
            checked=False,
        ),
    }
    return {
        "citation_layers": layers, "total_bib_entries": None if bib_errors else len(entries),
        "total_cited_keys": None if errors else len(counts), "undefined_keys": undefined,
        "duplicate_keys": duplicate, "unused_keys": [] if bib_errors else sorted(defined.keys() - counts.keys()),
        "entries": [e.model_dump(mode="json") for e in entries], "warnings": bib_errors + conflicts,
    }


def tree_citation_audit(
    tree: Mapping[str, bytes], entry: str, *, encodings: Mapping[str, str | None] | None = None,
) -> dict[str, Any]:
    """Recompute the active manuscript's four citation layers from this snapshot alone."""
    digest = source_snapshot_sha256(tree)
    files = {p.replace("\\", "/"): data for p, data in tree.items()}
    entry = entry.replace("\\", "/")
    if entry.lower().endswith(".pdf"):
        layers = measure_citation_layers(pdf_data=files.get(entry, b""))
        bib = layers["bib_presence"] = layers.pop("bibliography")
        layers["claim_text_support"] = layers.pop("text_support")
        links = layers["in_text_links"]
        destinations = links["evidence"]["destination_fragments"]
        report = {
            "citation_layers": layers,
            "total_bib_entries": bib["value"]["entries"] if bib["status"] == Status.MEASURED else bib["value"],
            "total_cited_keys": (len(destinations) if destinations and links["status"] == Status.MEASURED
                                 else 0 if links["status"] == Status.VERIFIED_ABSENT else None),
            "undefined_keys": [], "duplicate_keys": [], "unused_keys": [], "entries": [],
            "warnings": ["PDF destinations cannot establish bibliography key closure."],
        }
    else:
        scan = _Tree(files, entry, {p.replace("\\", "/"): enc for p, enc in (encodings or {}).items()})
        markdown = entry.lower().endswith((".md", ".markdown", ".txt"))
        if not markdown and not entry.lower().endswith((".tex", ".ltx")):
            scan.errors.append("Unsupported manuscript format for citation extraction.")
        report = _source_audit(scan, markdown)
    return {"mode": "offline", "entrypoint": entry, "source_snapshot_sha256": digest, **report}


def measure_tree_citation_layers(
    tree: Mapping[str, bytes], entry: str, *, encodings: Mapping[str, str | None] | None = None,
) -> dict[str, dict[str, Any]]:
    return tree_citation_audit(tree, entry, encodings=encodings)["citation_layers"]
