"""Occurrence-aware, in-memory transactions on literal LaTeX include trees.

This is a source scanner, not a TeX interpreter. Dynamic input paths are errors.
Recorder files provide an independent check of the files TeX actually opened.
"""

from __future__ import annotations

import hashlib
import posixpath
import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


def _path(name: str) -> str:
    path = posixpath.normpath(str(name).replace("\\", "/"))
    if path in ("", ".", "..") or path.startswith(("/", "../")) or ":" in path or "\0" in path:
        raise ValueError(f"Invalid project-relative file name: {name!r}")
    return path


def _file_keys(files: Mapping[str, str]) -> dict[str, str]:
    keys = {_path(name): name for name in files}
    if len(keys) != len(files):
        raise ValueError("Ambiguous file aliases in source snapshot")
    return keys


_OPAQUE = re.compile(
    r"\\[\\%]|%[^\r\n]*|\\verb\*?(?![a-zA-Z])([^\s]).*?\1"
    r"|\\begin\s*\{(verbatim\*?|lstlisting|minted|comment)\}[\s\S]*?\\end\s*\{\2\}"
)


def _visible(text: str) -> str:
    """Mask non-code without changing the source offsets of commands."""
    return _OPAQUE.sub(lambda match: re.sub(r"[^\r\n]", " ", match[0]), text)


_DIRECTIVE = re.compile(
    r"\\(?P<cmd>input|include|subfile)(?![a-zA-Z])\s*"
    r"(?:\{(?P<file>[^{}]*)\}|(?P<bare>[^{}\s\\]+))?"
    r"|(?P<appendix>\\appendix(?![a-zA-Z])|\\begin\s*\{appendices\})"
    r"|(?P<main>\\end\s*\{appendices\})"
    r"|(?P<stop>\\end\s*\{document\}|\\endinput(?![a-zA-Z]))"
    r"|(?P<partial>\\includeonly\s*\{[^}]*\})"
)
_LABEL = re.compile(r"\\label\s*\{([^{}]+)\}")
_REFERENCE = re.compile(
    r"\\(?:[cC]ref|[cC]pageref|ref|eqref|pageref|autoref|nameref)\*?\s*\{([^{}]*)\}"
)


def _refs(text: str) -> set[str]:
    return {
        key.strip()
        for group in _REFERENCE.findall(text)
        for key in group.split(",")
        if key.strip() and "#" not in key
    }


@dataclass(frozen=True)
class ExpandedNode:
    file_id: str
    source_span: tuple[int, int]
    occurrence_id: int
    include_stack: tuple[str, ...]
    zone: str
    stable_atom_id: str
    text: str


@dataclass(frozen=True)
class IncludeGraph:
    entrypoint: str
    nodes: tuple[ExpandedNode, ...]
    occurrences: tuple[str, ...]
    missing_files: tuple[str, ...]
    errors: tuple[str, ...]

    @property
    def expanded_text(self) -> str:
        # TeX ends a comment at a file boundary even without a trailing newline.
        return "\n".join(node.text for node in self.nodes)

    @property
    def repeated_files(self) -> tuple[str, ...]:
        return tuple(name for name, count in Counter(self.occurrences).items() if count > 1)

    @property
    def ok(self) -> bool:
        return not self.errors

    def assert_single_occurrence(self, file_id: str) -> None:
        count = self.occurrences.count(_path(file_id))
        if count != 1:
            raise ValueError(
                f"Unsafe edit of shared or absent file {file_id}: found {count} occurrences"
            )


def build_include_graph(files: Mapping[str, str], entrypoint: str) -> IncludeGraph:
    """Expand each inclusion separately, propagating appendix state across files."""
    keys, root = _file_keys(files), _path(entrypoint)
    nodes: list[ExpandedNode] = []
    occurrences: list[str] = []
    counts: Counter[str] = Counter()
    missing: list[str] = []
    errors: list[str] = []
    zone = "main"
    finished = False

    def resolve(parent: str, raw: str) -> str:
        if not raw or re.search(r"[\\#$~{}]", raw):
            raise ValueError(f"Unresolved include in {parent}: {raw!r}")
        names = (raw,) if posixpath.splitext(raw)[1] else (raw + ".tex", raw)
        candidates = []
        for base in (posixpath.dirname(root), "", posixpath.dirname(parent)):
            for name in names:
                try:
                    candidate = _path(posixpath.join(base, name))
                except ValueError:
                    continue
                if candidate in keys:
                    return candidate
                candidates.append(candidate)
        if not candidates:
            raise ValueError(f"Include escapes source tree: {raw!r}")
        return candidates[0]

    def visit(name: str, stack: tuple[str, ...]) -> None:
        nonlocal zone, finished
        if name in stack:
            errors.append("Include cycle: " + " -> ".join((*stack, name)))
            return
        if name not in keys:
            errors.append(f"Missing {zone} file: {name}")
            missing.append(name)
            return
        if len(stack) >= 256 or len(occurrences) >= 10000:
            raise ValueError("Include expansion exceeds safe depth or occurrence count")
        source = files[keys[name]]
        counts[name] += 1
        occurrence = counts[name]
        occurrences.append(name)
        start = 0

        def emit(end: int) -> None:
            if end <= start:
                return
            identity = (name, start, end, occurrence, stack, zone)
            digest = hashlib.sha256(repr(identity).encode()).hexdigest()
            nodes.append(
                ExpandedNode(name, (start, end), occurrence, stack, zone, digest, source[start:end])
            )

        for match in _DIRECTIVE.finditer(_visible(source)):
            emit(match.start())
            start = match.end()
            if match["cmd"]:
                raw = (match["file"] or match["bare"] or "").strip().strip('"')
                try:
                    child = resolve(name, raw)
                except ValueError as exc:
                    errors.append(str(exc))
                    continue
                visit(child, (*stack, name))
                if finished:
                    return
            elif match["stop"]:
                finished = not match["stop"].startswith(r"\endinput")
                if finished:
                    start = match.start()
                    emit(match.end())
                return
            elif match["partial"]:
                errors.append(f"Partial build via includeonly in {name}")
            else:
                zone = "appendix" if match["appendix"] else "main"
                start = match.start()
        emit(len(source))

    visit(root, ())
    return IncludeGraph(root, tuple(nodes), tuple(occurrences), tuple(missing), tuple(errors))


@dataclass(frozen=True)
class DependencyReport:
    artifacts: tuple[str, ...]
    errors: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.errors


def _check_recorder(graph: IncludeGraph, recorder: str) -> list[str]:
    """Resolve recorder paths relative to the recorded project, including Windows paths."""
    expected = set(graph.occurrences)
    root = posixpath.dirname(graph.entrypoint)
    paths = [
        posixpath.normpath(line[6:].strip().strip('"').replace("\\", "/"))
        for line in recorder.splitlines()
        if line.startswith("INPUT ")
    ]
    prefix = next(
        (path[: -len(graph.entrypoint)] for path in paths if path.endswith("/" + graph.entrypoint)),
        "",
    )
    observed: Counter[str] = Counter()
    errors = []
    for path in paths:
        local = path.removeprefix(prefix) if prefix else path
        if local.startswith("/") or re.match(r"^[A-Za-z]:/", local):
            # Ignore system packages outside the project, but accept absolute source records.
            matches = [name for name in expected if local.endswith("/" + name)]
            if matches:
                observed[max(matches, key=len)] += 1
            continue
        candidate = posixpath.normpath(posixpath.join(root, local))
        if local in expected or candidate in expected:
            observed[local if local in expected else candidate] += 1
        elif local.endswith(".tex") and not local.startswith("../"):
            errors.append(f"Unexpanded compiler input: {local}")
    for name, count in sorted((Counter(graph.occurrences) - observed).items()):
        errors.append(f"Missing compiler input: {name} ({count} occurrence(s))")
    return errors


def cross_check_compiled_dependencies(
    include_graph: IncludeGraph,
    build_dir: str | Path,
) -> DependencyReport:
    """Compare the active project with the build's recorder, labels, TOC and diagnostics."""
    directory = Path(build_dir)
    errors = list(include_graph.errors)
    artifacts: dict[str, str] = {}
    kinds = {".fls", ".aux", ".toc", ".bbl", ".log"}
    for path in sorted(directory.rglob("*")):
        if path.is_file() and path.suffix in kinds:
            artifacts[path.relative_to(directory).as_posix()] = path.read_text(
                "utf-8", errors="replace"
            )
    if not artifacts:
        errors.append("No compiler artifacts found")

    def contents(suffix: str) -> str:
        return "\n".join(text for name, text in artifacts.items() if name.endswith(suffix))

    source = _visible(include_graph.expanded_text)
    labels = Counter(_LABEL.findall(source))
    errors.extend(f"Duplicate label: {key}" for key, count in labels.items() if count > 1)
    aux, toc, bbl, log = (contents(suffix) for suffix in (".aux", ".toc", ".bbl", ".log"))
    for name, text in artifacts.items():
        if name.endswith(".fls"):
            errors.extend(_check_recorder(include_graph, text))
        if name.endswith(".aux"):
            for child in re.findall(r"\\@input\s*\{([^{}]+\.aux)\}", text):
                if (
                    child not in artifacts
                    and posixpath.join(posixpath.dirname(name), child) not in artifacts
                ):
                    errors.append(f"Missing included auxiliary file: {child}")
    recorded = set(re.findall(r"\\newlabel\s*\{([^{}]+)\}", aux))
    if any(name.endswith(".aux") for name in artifacts):
        errors.extend(f"Label missing from aux: {key}" for key in sorted(labels.keys() - recorded))
    for key in sorted((_refs(source) | _refs(toc)) - labels.keys()):
        errors.append(f"Undefined reference: {key}")
    if "??" in toc:
        errors.append("Unresolved reference in table of contents")
    if any(name.endswith(".toc") for name in artifacts):
        appendix = "\n".join(node.text for node in include_graph.nodes if node.zone == "appendix")
        for heading in re.findall(r"\\section\s*\{([^{}\\]+)\}", _visible(appendix)):
            if " ".join(heading.split()) not in " ".join(toc.split()):
                errors.append(f"Appendix section missing from TOC: {heading}")
    if any(name.endswith(".bbl") for name in artifacts):
        groups = re.findall(r"\\citation\{([^{}]+)\}", aux)
        groups += re.findall(r"\\cite[pt]?\*?\s*(?:\[[^\]]*\]\s*){0,2}\{([^{}]+)\}", source)
        cited = {key.strip() for group in groups for key in group.split(",")}
        entries = set(re.findall(r"\\(?:bibitem|entry)\s*(?:\[[^\]]*\])?\s*\{([^{}]+)\}", bbl))
        for key in sorted(cited - entries - {"*"}):
            errors.append(f"Missing bibliography entry: {key}")
    for line in log.splitlines():
        if re.search(
            r"undefined (?:references?|citations?)|(?:reference|citation).*undefined"
            r"|multiply.defin|not found|no file .*\.(?:tex|bbl)|^! |fatal error",
            line,
            re.I,
        ):
            errors.append(line.strip())
    if not any(name.endswith(".fls") for name in artifacts):
        # TeX logs record file nesting as "(./main.tex (./section.tex ...".
        opened = re.findall(r'\(\s*"?([^\s()"]+\.tex)(?=["\s)]|$)', log)
        if any(
            posixpath.basename(path.replace("\\", "/"))
            == posixpath.basename(include_graph.entrypoint)
            for path in opened
        ):
            errors.extend(
                _check_recorder(include_graph, "\n".join("INPUT " + name for name in opened))
            )
    return DependencyReport(tuple(artifacts), tuple(dict.fromkeys(errors)))


_PROOF = re.compile(
    r"\\begin\s*\{proof\}\s*(?:\[(?P<title>.*?)\])?(?P<body>.*?)\\end\s*\{proof\}", re.S
)
_THEOREM = re.compile(
    r"\\begin\s*\{(theorem|lemma|proposition|corollary|claim|thm|lem|prop)\}"
    r"(?:(?!\\end\s*\{\1\}).)*\\end\s*\{\1\}\s*$",
    re.S,
)
_ASSUMPTIONS = re.compile(
    r"\\begin\s*\{(assumptions?|hypothesis)\}.*?\\end\s*\{\1\}"
    r"|(?:\b(?:we\s+)?(?:assume|suppose|under the assumption|under assumption|assuming)\b)"
    r"[^.!?]*?(?:[.!?](?=\s|$)|$)",
    re.I | re.S,
)


def _find_proof(graph: IncludeGraph, label: str) -> tuple[ExpandedNode, int, int, str]:
    candidates = []
    prior = ""
    for node in graph.nodes:
        if node.zone != "main":
            prior = ""
            continue
        visible = _visible(node.text)
        for match in _PROOF.finditer(visible):
            before = visible[: match.start()].rstrip() or prior
            statement = _THEOREM.search(before)
            if (
                label in _LABEL.findall(match[0])
                or label in _refs(match["title"] or "")
                or (statement and label in _LABEL.findall(statement[0]))
                or before.endswith(r"\label{" + label + "}")
            ):
                if re.search(r"\\begin\s*\{proof\}", match["body"]):
                    raise ValueError("Nested proof cannot be relocated independently")
                offset = node.source_span[0]
                body = node.text[match.start("body") : match.end("body")]
                candidates.append((node, offset + match.start(), offset + match.end(), body))
        prior = visible.rstrip() or prior
    if len(candidates) != 1:
        raise ValueError(f"Missing or repeated main proof for {label!r}: found {len(candidates)}")
    return candidates[0]


def _insertion_point(text: str) -> int:
    for token in _DIRECTIVE.finditer(_visible(text)):
        if token["stop"] or token["main"]:
            return token.start()
    return len(text)


def _sketch_assumptions(body: str, sketch: str) -> str:
    """Repeat explicit premises, retaining each label only on the original proof."""
    premises = []
    for match in _ASSUMPTIONS.finditer(_visible(body)):
        premise = _LABEL.sub("", body[match.start() : match.end()]).strip()
        if premise and premise not in sketch:
            premises.append(premise)
    return "\n".join(premises)


def relocate_proof_to_appendix_atomic(
    files: Mapping[str, str],
    entrypoint: str,
    proof_label: str,
    target_appendix_file: str,
    sketch_text: str,
) -> dict[str, str]:
    """Return a new source snapshot only after validating expansion and exact undo.

    The selector names a label in the proof, its heading reference, or the
    immediately preceding theorem. Unsupported or ambiguous moves raise ValueError.
    No mutation is published to the caller's mapping, including on failure.
    """
    root, target = _path(entrypoint), _path(target_appendix_file)
    if not re.fullmatch(r"[\w.:/+@-]+", proof_label) or not target.endswith(".tex"):
        raise ValueError("Expected a literal proof label and a .tex target")
    if re.search(r"[{}%#\r\n]", target):
        raise ValueError("Unsafe appendix include name")
    sketch = _visible(sketch_text).strip()
    if not sketch or _DIRECTIVE.search(sketch) or re.search(r"\\(?:begin|end)\s*\{proof\}", sketch):
        raise ValueError("A nonempty proof sketch without structural directives is required")

    original = dict(files)
    staged = original.copy()
    keys = _file_keys(original)
    graph = build_include_graph(staged, root)
    if not graph.ok:
        raise ValueError("; ".join(graph.errors))
    keys.setdefault(target, target)
    staged.setdefault(keys[target], "")
    node, start, end, body = _find_proof(graph, proof_label)
    graph.assert_single_occurrence(node.file_id)
    if target in graph.occurrences:
        graph.assert_single_occurrence(target)
    full = staged[keys[node.file_id]][start:end]
    labels = Counter(_LABEL.findall(_visible(graph.expanded_text)))
    anchor = "appendix:proof:" + proof_label
    if labels[proof_label] != 1 or anchor in labels or any(n > 1 for n in labels.values()):
        raise ValueError("Missing or ambiguous proof label, or duplicate appendix anchor")
    premises = _sketch_assumptions(body, sketch_text)
    replacement = (
        "\\begin{proof}[Proof sketch]\n"
        + (premises + "\n" if premises else "")
        + sketch_text.strip()
        + "\n"
        + rf"The full proof is in Appendix~\ref{{{anchor}}}."
        + "\n\\end{proof}"
    )
    addition = "\n\\section{Full proof}\\label{" + anchor + "}\n" + full + "\n"
    undo: list[tuple[str, int, str, str]] = []

    def edit(name: str, left: int, right: int, insert: str) -> None:
        key = keys[name]
        old = staged[key]
        undo.append((key, left, old[left:right], insert))
        staged[key] = old[:left] + insert + old[right:]

    edit(node.file_id, start, end, replacement)
    if target not in graph.occurrences:
        main = staged[keys[root]]
        at = _insertion_point(main)
        relative = posixpath.relpath(target, posixpath.dirname(root) or ".")
        prefix = "" if any(n.zone == "appendix" for n in graph.nodes) else "\\appendix\n"
        edit(root, at, at, "\n" + prefix + rf"\input{{{relative}}}" + "\n")
    destination = staged[keys[target]]
    at = _insertion_point(destination)
    if target == root and not any(n.zone == "appendix" for n in graph.nodes):
        addition = "\n\\appendix" + addition
    edit(target, at, at, addition)

    revised = build_include_graph(staged, root)
    if not revised.ok:
        raise ValueError("; ".join(revised.errors))
    revised.assert_single_occurrence(target)
    active = _visible(revised.expanded_text)
    if Counter(_LABEL.findall(active)) != labels + Counter([anchor]):
        raise ValueError("Relocation changed existing labels or introduced duplicate labels")
    unresolved = _refs(active) - set(_LABEL.findall(active))
    if unresolved:
        raise ValueError(f"Undefined references after relocation: {sorted(unresolved)}")
    if (
        sum(
            n.text.count(full)
            for n in revised.nodes
            if n.file_id == target and n.zone == "appendix"
        )
        != 1
        or sum(
            n.text.count(replacement)
            for n in revised.nodes
            if n.file_id == node.file_id and n.zone == "main"
        )
        != 1
    ):
        raise ValueError("Expected exactly one main sketch and one complete appendix proof")

    recovered = staged.copy()
    for key, at, prior, inserted in reversed(undo):
        current = recovered[key]
        if current[at : at + len(inserted)] != inserted:
            raise ValueError("Unable to reverse proof relocation")
        recovered[key] = current[:at] + prior + current[at + len(inserted) :]
    if keys[target] not in original:
        del recovered[keys[target]]
    if recovered != original:
        raise ValueError("Proof relocation failed exact source recovery")
    return staged
