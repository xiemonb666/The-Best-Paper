"""Source-resolved LaTeX metrics. No compilation, generated pages or inferred labels."""

from __future__ import annotations

import re
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from . import latex
from ._tex_source import SourceWalker

_REGIONS = ("main_body", "references", "appendix")
_COUNTS = dict(display_environment="display_environments", equation_line="equation_lines",
               numbered_equation="numbered_equations", inline_math="inline_math",
               prose_words="prose_words", section="sections")
_WORD = re.compile(
    r"[\u3400-\u9fff]|[^\W\d_\u3400-\u9fff]+(?:[-'’‐][^\W\d_\u3400-\u9fff]+)*|\d+(?:[.,/]\d+)*"
)
_TOKENIZATION = (
    "Active TeX source. Count letter words including internal hyphens and apostrophes, "
    "individual Han characters and numeric literals. Exclude preamble, abstract, headings, "
    "metadata, floats, captions, code, footnotes, citation and reference keys, and math. "
    "Sections are top-level section commands including starred forms. The references region "
    "also covers acknowledgements and material after EndOfMain. Display rows split "
    "at explicit derivation breaks, excluding matrix, array and cases rows. Count explicit "
    "tags and unsuppressed automatic numbers, once per equation or multline. Macro-generated "
    "events point to the invocation. Page is unknown without a typeset source map."
)
_PER_ROW = set("align gather eqnarray flalign alignat xalignat xxalignat".split())
_DISPLAY = _PER_ROW | {"equation", "displaymath", "multline"}
_DERIVATION = {"aligned", "alignedat", "split", "gathered", "multlined"}
_DELIMITERS = {"$": "$", "$$": "$$", r"\(": r"\)", r"\[": r"\]"}
_INLINE = {"$", r"\(", "math", "ensuremath"}
_EXCLUDE = set((
    "abstract figure table algorithm algorithmic tabular tabularx longtable tikzpicture "
    "pgfpicture axis groupplot picture wrapfigure SCfigure wraptable sidewaysfigure sidewaystable"
).split())
_TRANSPARENT = set(latex._ENV) | set((
    "document appendices appendix thebibliography subequations quote quotation center "
    "flushleft flushright minipage enumerate itemize description multicols samepage tcolorbox"
).split())
_END_HEADINGS = {"references", "bibliography", "参考文献", "literature cited", "works cited",
                 "acknowledgements", "acknowledgments", "acknowledgement", "acknowledgment", "致谢"}
_APPENDIX_HEADING = re.compile(
    r"(?:appendix|appendices|supplement(?:ary|al)?(?:\s+(?:materials?|information|methods|"
    r"notes?|text|proofs?))?|extended data|附录|补充材料)(?:$|[ .:：—-])"
)
_SKIP_ARG = set((
    "label ref autoref eqref cref Cref pageref vref nameref cpageref url path href textcolor "
    "color colorbox includegraphics includepdf caption subcaption footnote footnotetext thanks author "
    "affiliation institute email date title icmltitle runningtitle titlerunning icmltitlerunning "
    "shorttitle abstract keywords bibitem addbibresource bibliographystyle graphicspath "
    "usepackage RequirePackage documentclass hypersetup hspace vspace phantom index "
    "typeout pagenumbering pagestyle thispagestyle"
).split())
_STYLE = set((
    "textbf textit texttt emph textrm textsc textsf textsl textup underline mbox text "
    "textnormal emph bf it rm tt sc bfseries itshape sffamily centering raggedright raggedleft "
    "small tiny normalsize large Large footnotesize scriptsize noindent indent par quad qquad "
    "hfill vfill medskip smallskip bigskip linebreak newline newpage pagebreak clearpage "
    "cleardoublepage maketitle tableofcontents protect relax xspace ldots dots LaTeX TeX "
    "S P dag ddag textsection copyright pounds textregistered texttrademark enspace thinspace "
    "begingroup endgroup makeatletter makeatother appendixpage phantomsection onecolumn twocolumn"
).split())


@dataclass
class _Math:
    name: str
    closer: str
    opening: dict
    nested: list[str] = field(default_factory=list)
    rows: list[dict] = field(default_factory=list)
    numbers: list[dict] = field(default_factory=list)
    line: dict | None = None
    first: dict | None = None
    tag: dict | None = None
    suppressed: bool = False
    braces: int = 0

    def end_row(self, group):
        if self.line:
            self.rows.append(self.line)
            self.first = self.first or self.line
            self.line = None
        if group:
            auto = self.name in _PER_ROW | {"equation", "multline"} and not self.suppressed
            if self.first and (auto or self.tag):
                self.numbers.append(self.tag or self.first)
            self.first = self.tag = None
            self.suppressed = False


def _optional_end(text, pos):
    return (latex._group(text, pos, "[") or ("", pos))[1]


class _Metrics(SourceWalker):
    def __init__(self, root, files, manuscript=None):
        super().__init__(root, files, manuscript)
        self.envs = []
        self.ignored = 0
        self.preamble = False
        self._start()

    def _start(self):
        self.region = "main_body"
        self.abstract_heading = False
        self.regions = {name: dict.fromkeys(_COUNTS.values(), 0) for name in _REGIONS}
        self.events = []
        self.sections = []
        self.section = None
        self.math = None

    def _record(self, kind, at, count=1, **extra):
        row = {**at, "region": self.region, "kind": kind, "count": count, **extra}
        if kind in _COUNTS:
            self.regions[self.region][_COUNTS[kind]] += count
        if kind == "section":
            self.section = row
            row.update(section_index=self.regions[self.region]["sections"], prose_words=0)
            self.sections.append(row)
        elif self.section:
            row["section_index"] = self.section["section_index"]
            if kind == "prose_words":
                self.section["prose_words"] += count
        self.events.append(row)

    def _boundary(self, region, at, marker):
        self.abstract_heading = False
        if region != self.region:
            self.region = region
            self.section = None
        self._record("region_transition", at, 0, marker=marker)

    def _close_math(self, m):
        self.math = None
        m.end_row(True)
        if not m.rows or m.nested or m.braces:
            self.issue(m.opening, "malformed_math", m.name)
            return
        if m.name in _INLINE:
            self._record("inline_math", m.opening, environment=m.name)
            return
        self._record("display_environment", m.opening, environment=m.name,
                     equation_lines=len(m.rows), numbered_equations=len(m.numbers))
        for i, row in enumerate(m.rows, 1):
            self._record("equation_line", row, environment=m.name, row=i)
        for number in m.numbers:
            self._record("numbered_equation", number, environment=m.name)

    def _math_token(self, cmd, literal, text, pos, at, env):
        m = self.math
        if m.name == "$" and literal == "$$":
            # Adjacent inline spans meet at two dollar signs.
            self._close_math(m)
            self.math = _Math("$", "$", {**at, "char_start": at["char_start"] + 1})
        elif ((cmd == "end" and env == m.closer)
                or (m.name in _DELIMITERS and literal == m.closer)):
            self._close_math(m)
        elif cmd == "begin":
            m.nested.append(env)
            pos = _optional_end(text, pos)
            if env.rstrip("*") not in _DERIVATION:
                m.line = m.line or at
            elif env == "alignedat" and (arg := latex._group(text, pos)):
                pos = arg[1]
        elif cmd == "end":
            if not m.nested or m.nested.pop() != env:
                self.issue(at, "mismatched_math_environment", env)
        elif cmd in {"label", "intertext", "shortintertext", "tag"}:
            if cmd == "tag":
                if m.tag:
                    self.issue(at, "duplicate_tag", m.name)
                m.tag = at
            if arg := latex._argument(text, pos + int(text.startswith("*", pos))):
                pos = arg[1]
            else:
                self.issue(at, "missing_argument", cmd)
        elif cmd in {"eqno", "leqno"}:
            m.tag = at
        elif cmd == "displaybreak":
            pos = _optional_end(text, pos)
        elif cmd in {"notag", "nonumber"}:
            m.suppressed = True
        elif cmd in {"\\", "cr", "tabularnewline"}:
            if not m.braces and all(e.rstrip("*") in _DERIVATION for e in m.nested):
                m.end_row(not m.nested and m.name.rstrip("*") in _PER_ROW)
            pos = _optional_end(text, pos + int(text.startswith("*", pos)))
        elif literal in {"{", "}"}:
            m.braces += 1 if literal == "{" else -1
        elif literal in _DELIMITERS or literal in {r"\)", r"\]"}:
            self.issue(at, "mismatched_math_delimiter", literal)
        elif literal.strip(" \t&"):
            m.line = m.line or at
        return pos

    def _environment(self, cmd, env, text, pos, at):
        name = env.rstrip("*")
        if cmd == "end":
            if name == "document":
                self.finished = True
            if not self.envs or self.envs[-1][0] != env:
                self.issue(at, "mismatched_environment", env)
            else:
                self.envs.pop()
                self.ignored -= int(name in _EXCLUDE)
            return pos
        if name == "document":
            # A preamble and its document may live in different included files.
            self._start()
            self.preamble = False
        if (not self.ignored and not self.preamble and not self.abstract_heading
                and (name in _DISPLAY or name == "math")):
            self.math = _Math(env, env, at)
            if name in {"alignat", "xalignat", "xxalignat"}:
                pos = (latex._group(text, pos) or ("", pos))[1]
            return pos
        self.envs.append((env, at))
        self.ignored += int(name in _EXCLUDE)
        if self.ignored or self.preamble:
            return pos
        if name == "thebibliography":
            self._boundary("references", at, name)
            return (latex._group(text, pos) or ("", pos))[1]
        if name in {"minipage", "multicols"}:
            return (latex._argument(text, pos) or ("", pos))[1]
        if name in {"appendices", "appendix"}:
            self._boundary("appendix", at, name)
        elif name not in _TRANSPARENT and name not in self.theorems:
            self.issue(at, "unknown_environment", env)
        return _optional_end(text, pos)

    def _heading(self, cmd, text, pos, at):
        if not (arg := latex._argument(text, pos)):
            self.issue(at, "missing_heading", cmd)
            return pos
        title, pos = arg
        normalized = title.casefold().strip().rstrip(":：")
        if cmd in {"section", "chapter", "part"}:
            self.abstract_heading = normalized in {"abstract", "摘要"}
            if self.abstract_heading:
                return pos
            if normalized in _END_HEADINGS:
                self._boundary("references", at, title)
            elif _APPENDIX_HEADING.match(normalized):
                self._boundary("appendix", at, title)
            if cmd == "section":
                self._record("section", at, title=title)
        return pos

    def consume(self, cmd, literal, text, pos, at):
        env = None
        if cmd in {"begin", "end"}:
            if not (arg := latex._group(text, pos)) or not re.fullmatch(r"[\w@*-]+", arg[0]):
                self.issue(at, "dynamic_environment", cmd)
                return arg[1] if arg else pos
            env, pos = arg
        if self.math:
            return self._math_token(cmd, literal, text, pos, at, env)
        if env:
            return self._environment(cmd, env, text, pos, at)
        if cmd == "tikz":
            return latex._tikz_end(text, pos)
        if cmd == "pgfplotstableread":
            # Both the data argument and its destination control sequence
            # describe a table, even when the read precedes a figure.
            if arg := latex._argument(text, pos):
                dest = re.compile(r"\s*\\[A-Za-z@]+").match(text, arg[1])
                if dest:
                    return dest.end()
            self.issue(at, "missing_argument", cmd)
            return pos
        if cmd == "includegraphics":
            arg = latex._argument(text, pos + int(text.startswith("*", pos)))
            if not arg:
                self.issue(at, "missing_argument", cmd)
                return pos
            # Resolution and missing-asset diagnostics belong to the execution
            # trace. Re-resolving here would lose the caller's graphics path.
            return arg[1]
        if cmd == "documentclass":
            self.preamble = True
        if self.preamble or self.ignored:
            return pos
        if (self.abstract_heading and cmd not in latex._SECTIONS
                and cmd not in {"EndOfMain", "bibliography", "printbibliography", "appendix"}):
            return pos
        if literal in _DELIMITERS:
            self.math = _Math(literal, _DELIMITERS[literal], at)
        elif literal in {r"\]", r"\)"}:
            self.issue(at, "mismatched_math_delimiter", literal)
        elif not cmd:
            if count := len(_WORD.findall(literal)):
                self._record("prose_words", at, count)
        elif cmd in {"EndOfMain", "bibliography", "printbibliography", "appendix"}:
            self._boundary("appendix" if cmd == "appendix" else "references", at, cmd)
            if cmd == "bibliography":
                pos = (latex._argument(text, pos) or ("", pos))[1]
            elif cmd == "printbibliography":
                pos = _optional_end(text, pos)
        elif cmd in latex._SECTIONS:
            pos = self._heading(cmd, text, pos + int(text.startswith("*", pos)), at)
        elif cmd in _SKIP_ARG or "cite" in cmd.lower() or cmd == "ensuremath":
            if arg := latex._argument(text, pos + int(text.startswith("*", pos))):
                pos = arg[1]
                if cmd == "ensuremath":
                    self._record("inline_math", at, environment=cmd)
            else:
                self.issue(at, "missing_argument", cmd)
        elif cmd in {"item", "allowdisplaybreaks", "\\"}:
            pos = _optional_end(text, pos)
        elif cmd.isalpha() and cmd not in _STYLE:
            if end := latex._assignment_end(text, pos, cmd):
                return end
            self.issue(at, "unknown_command", cmd)
            # Do not follow e.g. an input hidden in an unevaluated argument.
            pos = latex._args_end(text, pos)
        return pos

    def analyze(self, entry):
        self.visit(entry)
        if self.math:
            self.issue(self.math.opening, "unclosed_math", self.math.name)
        for env, at in self.envs:
            self.issue(at, "unclosed_environment", env)
        if self.preamble or (self.scopes and not self.envs and not self.math):
            self.issue(dict(file=entry, line=1, page=None), "incomplete_source",
                       "Missing document body or unclosed group")
        return {
            "status": "REVIEW_REQUIRED" if self.issues else "VERIFIED",
            "regions": self.regions,
            "drilldown": self.events,
            "section_details": self.sections,
            "uncertainties": self.issues,
            "tokenization": _TOKENIZATION,
        }


def analyze_tex_tree(root: Path, entry: str, *, files: dict[str, bytes] | None = None) -> dict:
    """Analyze a project or a sealed mapping of POSIX-relative paths to source bytes.

    A review-required result contains partial observations only. No page can be
    claimed without an independently established source-to-PDF mapping.
    """
    return _Metrics(root, files).analyze(entry)


def count_tex_prose_words(text: str) -> int:
    """Count a standalone fragment with the same tokenizer and a sealed file map."""
    report = analyze_tex_tree(Path("."), "fragment.tex", files={"fragment.tex": text.encode()})
    return report["regions"]["main_body"]["prose_words"]


def attach_tex_metrics(doc):
    """Attach the analysis and annotate only nodes with unambiguous local evidence."""
    analyzer = _Metrics(doc.root, None, doc)
    report = analyzer.analyze(doc.result.entrypoint)
    doc.result.metadata["tex_metrics"] = report
    by_source = defaultdict(list)
    for row in report["drilldown"]:
        by_source[row["file"], row["occurrence"]].append((row["char_start"], row["region"]))
    for rows in by_source.values():
        rows.sort()
    paths = {f.id: f.path for f in doc.result.files if f.occurrence_ids}
    for node in doc.result.nodes:
        anchor = node.anchor
        if anchor.source_file_id not in paths:
            continue
        occurrence = int(anchor.occurrence_id.rsplit(":", 1)[-1])
        rows = by_source.get((paths[anchor.source_file_id], occurrence), ())
        first = bisect_left(rows, (anchor.char_start,))
        last = bisect_left(rows, (anchor.char_end,))
        regions = {region for _, region in rows[first:last]}
        if len(regions) == 1:
            node.metadata["tex_region"] = regions.pop()
