"""Order constraints for scientific prose, algorithms and scoped formulas."""

from __future__ import annotations

import re
from collections import Counter, defaultdict, deque
from collections.abc import Callable, Hashable
from dataclasses import dataclass

from ._syntax import _HTML_COMMENT, _INLINE_CODE, scan


_ID = r"(?:\\[A-Za-z]+|[^\W\d]\w*)"
_INDEX = r"(?:\s*\[[^\[\];\n]+\])*"
_OP = r"(?::=|←|≔|<-|\\(?:gets|leftarrow|coloneqq)\b|[-+*/]?=(?!=))"
_ASSIGN = re.compile(rf"(?P<var>{_ID})(?P<index>{_INDEX})\s*(?P<op>{_OP})\s*(?P<rhs>.+)")
_NAME = re.compile(_ID)
_GROUPED_NAME = re.compile(rf"((?:\(\s*)+)({_ID})((?:\s*\))+)")
_REFERENCE = re.compile(rf"({_ID})({_INDEX})")
_LITERAL_INDEX = re.compile(r"\s*\[\s*(0|[1-9][0-9]*)\s*\]")
_CODE = re.compile(rf"(?m)^[ \t]*[$\x60]*{_ID}{_INDEX}[ \t]*{_OP}|\\State\b", re.I)
_STEP = re.compile(r"\\(?:Statex?|STATE|item)\b")
_CAPTION = re.compile(r"(\\(?:sub)?caption\*?(?:\[[^\]]*\])?\s*\{)")
_FRAME = re.compile(r"(?m)^[ \t]*(?:\x60{3,}|~{3,})[^\n]*|\\(?:begin|end)\{algorithmic\}")
_FENCED = re.compile(r"(?ms)^[ \t]*(\x60{3,}|~{3,})[^\n]*\n(.*?)(?:^[ \t]*\1[ \t]*$|\Z)")
_BOUNDARY = re.compile(r"(?<!\bi\.i\.d\.)(?<=[.!?。])\s+|(?<=[;；])\s*|\n\s*\n", re.I)
_SCOPE = re.compile(
    r"\\(?:begin|end)\s*\{(?:theorem|thm|lemma|corollary|proposition|proof|definition|claim)\*?\}"
    r"|(?:^|(?<=[.!?])\s+)[ \t]*(?:\#{1,6}\s*|\*{1,2}|\\(?:textbf|paragraph)\s*\{)?"
    r"(?:theorem|lemma|proposition|corollary|proof|claim|definition)\b"
    r"(?:[ \t]+(?:\d+(?:\.\d+)*|[A-Z]))?(?:[ \t]*\([^()\n]*\))?"
    r"(?:(?P<separator>[ \t]+[-–—](?=\s|$)|[ \t]*:)|[ \t]*(?:\.|\*{1,2}|\}|$))", re.I | re.M,
)


def normalize_scope_headings(text: str) -> str:
    """Give a heading the same scope and sentence boundary for a colon, spaced dash or stop."""
    if ":" not in text and not re.search(r"[ \t][-–—](?=\s|$)", text):
        return text
    return _SCOPE.sub(lambda m: m[0].removesuffix(m["separator"]) + "." if m["separator"] else m[0], text)


def statements(text: str) -> list[str]:
    """Keep executable lines distinct even in a caption or pseudocode block."""
    if _CODE.search(text) or _FRAME.search(text):
        text = _FRAME.sub(r"\n\n\g<0>\n\n", text)
        text = _STEP.sub(r"\n\n\g<0> ", text).replace("\n", "\n\n")
    text = _CAPTION.sub(r"\1\n\n", text)
    # Preserve the wrapper and the closing brace as fixed tokens. Do not
    # let them become part of the first and last step, respectively.
    text = re.sub(r"(?<=[.!?;])(?=\})", "\n\n", text)
    return _BOUNDARY.split(text)


def _body(statement: str) -> str:
    body = _STEP.sub("", statement).strip().strip("$\x60").strip()
    if body.startswith(r"\(") and body.endswith(r"\)"):
        return body[2:-2].strip()
    return body


def is_assignment(statement: str) -> bool:
    """Assignment names are case-sensitive, including at sentence boundaries."""
    return _ASSIGN.fullmatch(_body(statement)) is not None


def _assignment_parts(match: re.Match) -> tuple[str, str, str, str]:
    name, index, op, rhs = match.group("var", "index", "op", "rhs")
    # Grouping a name preserves object identity. A tuple, copy or expression
    # must not acquire that identity just because it also has parentheses.
    if (group := _GROUPED_NAME.fullmatch(rhs)) and group[1].count("(") == group[3].count(")"):
        rhs = group[2]
    return name, index, op, rhs


def _step_key(statement: str, key: Callable[[str], Hashable] = str) -> Hashable:
    # Grouping and spaces around the operator cannot hide an alias or an inversion.
    if match := _ASSIGN.fullmatch(_body(statement)):
        return "assignment", _assignment_parts(match)
    return key(statement)


def reordered_steps(before: str, after: str) -> bool:
    """Recognize intact operations in captions and code after dependency checks."""
    if not (_CODE.search(before) or _CAPTION.search(before) or ";" in before):
        return False

    def steps(text: str) -> list[str]:
        return [s.strip().removesuffix(";") for s in statements(text) if s.strip()]

    left, right = steps(before), steps(after)
    return (left != right and Counter(map(_step_key, left)) == Counter(map(_step_key, right))
            and all(a == b or is_assignment(a) or _local_passive(a.removesuffix("."))
                    for a, b in zip(left, right)))


def fenced_algorithms(text: str) -> list[str]:
    """Review steps masked by Markdown code fences or inline backticks."""
    def inline(fragment: str):
        for match in _INLINE_CODE.finditer(_HTML_COMMENT.sub("", fragment)):
            code = match[0].strip("\x60").strip()
            if _CODE.search(code):
                yield code

    steps = []
    end = 0
    for match in _FENCED.finditer(text):
        steps.extend(inline(text[end:match.start()]))
        if _CODE.search(match[2]) or any(_ACTION.match(s.strip()) for s in match[2].splitlines()):
            steps.append(match[2])
        end = match.end()
    steps.extend(inline(text[end:]))
    return steps


def scoped_math_changed(before: str, after: str) -> bool:
    """Bind formula occurrences to their enclosing sequence of theorem/proof boundaries."""
    def bindings(text: str) -> Counter:
        markers = iter(_SCOPE.finditer(text))
        marker = next(markers, None)
        index = 0
        scope = ""
        result = Counter()
        for start, end in scan(text).math_spans:
            while marker and marker.start() < start:
                index += 1
                scope = marker[0].strip().casefold()
                marker = next(markers, None)
            result[index, scope, " ".join(text[start:end].split())] += 1
        return result

    if not (_SCOPE.search(before) or _SCOPE.search(after)):
        return False
    left, right = bindings(before), bindings(after)
    # Require a relocation, so ordinary notational changes still go to the
    # arithmetic checker, including equivalent rewrites inside a proof.
    lost = {formula for _, _, formula in left - right}
    return any(formula in lost for _, _, formula in right - left)


_SEQUENCE = re.compile(
    r"^(?:then|therefore|thus|hence|consequently|this|these|it|they|otherwise|"
    r"first|second|third|next|finally|now|afterwards?|subsequently|before|after|step)\b"
    r"|\b(?:followed by|previous(?:ly)?|afterwards?|subsequently|then|before|after|"
    r"(?:must|shall|should|needs? to) (?:now|first|next)|in sequence|sequentially|"
    r"depends? on|relies? on|preceding (?:step|result|output))\b", re.I,
)
_LOCAL_PASSIVE = re.compile(
    r"(?:the )?(?P<subject>[\w-]+(?: [\w-]+){0,3}) "
    r"(?:is|are|was|were|gets?|got|(?:has|have|had) been) "
    r"(?:(?:independently|separately|also) )?(?P<verb>set|cut|split|cast|reset)"
    r"(?: (?P<argument>(?:to|at|in|into|by|as|from|using|with) [\w .%/+*-]+|independently|separately))?",
    re.I,
)
_SPLIT_OUTPUT = re.compile(r"into (?:[\w-]+ )*?([\w-]+s)(?=$| (?:of|by|at|using|with|from|in|for) )")
_PASSIVE = re.compile(
    r"\b(?:is|are|was|were|be|been|being|gets?|got|has|have|had)\s+"
    r"(?:(?:being|been|first|then|next|last|now|also|already|\w+ly)\s+)*"
    r"(?P<verb>set|cut|split|cast|reset|put|run|fed|feed|draw|held|hold|built|build|"
    r"kept|keep|sent|send|taken|take|written|write|read|clip|fit|hit|let|spread|"
    r"bound|lost|made|found|left|brought|spent|met|shut|cost|[a-z]+(?:ed|en|wn|ung))\b", re.I,
)
_PROPERTY = frozenset(
    "fixed bounded unbounded connected disconnected closed open known unknown given "
    "red green brown dashed dotted shaded colored labelled labeled unchanged distributed "
    "defined well-defined oriented associated correlated aligned calibrated".split()
)
_ACTION = re.compile(
    r"\b(?:freeze|score|divide|add|subtract|multiply|randomize|measure|train|test|evaluate|"
    r"split|normalize|scale|filter|sort|sample|fit|update|draw|compute|apply|initialize|"
    r"remove|drop|run|set|assign|clip|project|collect|wait|stop|verify|check|encrypt|"
    r"decrypt|compress|hash|decode|encode|select|shuffle|partition|pad|calibrate|prune|"
    r"merge|swap|invert|take|pick|choose|solve|fix|let|define|repeat|return|output|"
    r"write|read|load|save|build|compile|execute|install|start|finish|replace|delete|"
    r"insert|move|copy|rename|extract|parse|render|strip|mask|trim|crop|clamp|halve|"
    r"square|double|triple|reset|cut|cast|put|feed|keep|send|increment|decrement|"
    r"store|overwrite|push|pop|clear|send|transform|rotate|reverse|shift|append)(?:s|d|ed|es|ing)?\b", re.I,
)
_PREDICATE = re.compile(
    r"\b(?:is|are|was|were|be|been|has|have|had|can|could|may|might|must|shall|should|will|would|"
    r"does|do|did|exists?|holds?|converges?|diverges?|remains?|equals?|satisfies?|implies?|"
    r"overlaps?|requires?|depends?|relies?|exceeds?|beats?|defeats?|outperforms?|surpasses?|"
    r"wins?|loses?|trails?|underperforms?|fails?|works?|succeeds?|causes?|correlates?|"
    r"denotes?|shows?|depicts?|represents?|indicates?|marks?|labels?|appears?|vary|varies|"
    r"achieve[ds]?|attain(?:s|ed)?|reach(?:es|ed)?)\b|[<>≤≥≠]", re.I,
)
_SCALE = re.compile(r"(?P<subject>(?:the )?\w+) (?:is|was) (?:doubled|tripled|halved)", re.I)
_NAVIGATION = re.compile(
    r"(?:this|the) (?:discussion|paragraph|section|example) (?:belongs|appears|is located)"
    r" (?:with|in|under|near) (?:the )?[\w -]+", re.I,
)


# Variable bindings and mutable contents are separate resources. A fresh
# binding gets its statement number as identity. Direct aliases share it.
_Object = str | int
_Resource = str | tuple[_Object, str | None]


@dataclass(frozen=True)
class Effect:
    reads: frozenset[_Resource] = frozenset()
    writes: frozenset[_Resource] = frozenset()
    barrier: bool = False
    scale: str = ""
    products: frozenset[str] = frozenset()


def _cell(name: str, index: str, aliases: dict[str, _Object]) -> _Resource:
    # Only distinct non-negative literal offsets prove disjointness. A slice,
    # negative offset, symbolic index or whole-list use can touch every cell.
    literal = _LITERAL_INDEX.fullmatch(index)
    return aliases.get(name, name), literal[1] if literal else None


def _references(text: str, aliases: dict[str, _Object]) -> set[_Resource]:
    reads: set[_Resource] = set()
    for name, index in _REFERENCE.findall(text):
        reads.add(name)
        reads.add(_cell(name, index, aliases))
        reads.update(_NAME.findall(index))
    return reads


def _assignment(match: re.Match, aliases: dict[str, _Object], origin: int) -> Effect:
    name, index, op, rhs = _assignment_parts(match)
    reads = _references(rhs, aliases)
    writes: set[_Resource] = set()
    augmented = op in {"+=", "-=", "*=", "/="}
    if index:
        # Indexing looks up the binding but mutates only the referenced cell.
        reads.add(name)
        reads.update(_references(index, aliases))
        writes.add(_cell(name, index, aliases))
        if augmented:
            reads.update(writes)
    else:
        writes.add(name)
        if augmented:
            # In-place list operations can be visible through another name.
            reads.add(name)
            writes.add(_cell(name, "", aliases))
        else:
            aliases[name] = aliases.get(rhs, rhs) if _NAME.fullmatch(rhs) else origin
    opaque = bool(re.search(r"\w\s*\(|[:=;]|\\(?:gets|leftarrow)|←", rhs))
    return Effect(frozenset(reads), frozenset(writes), opaque)


def _local_passive(body: str) -> re.Match | None:
    return _LOCAL_PASSIVE.fullmatch(body.replace("$", "").replace("\x60", "").casefold())


def _product_names(plural: str) -> frozenset[str]:
    """Keep the explicit output and common singular references to one member."""
    names = {plural, plural[:-1]}
    if plural.endswith(("ches", "shes", "sses", "xes", "zes")):
        names.add(plural[:-2])
    if plural.endswith("ies"):
        names.add(plural[:-3] + "y")
    if plural == "halves":
        names.add("half")
    return frozenset(names)


def _effect(statement: str, aliases: dict[str, _Object], origin: int) -> Effect:
    body = _body(statement)
    if re.fullmatch(r"\\(?:sub)*section\*?\{[^{}]+\}|#{1,6} [^#]+", body):
        # Moving a self-contained description across an ordinary heading
        # does not exchange two steps. Theorem/proof scope is checked first.
        return Effect()
    if match := _ASSIGN.fullmatch(body):
        return _assignment(match, aliases, origin)
    if match := _SCALE.fullmatch(body):
        name = match["subject"].casefold().removeprefix("the ")
        return Effect(frozenset({name}), frozenset({name}), scale=name)
    if _SEQUENCE.search(body) or _STEP.search(statement) or _SCOPE.search(body):
        return Effect(barrier=True)
    if match := _local_passive(body):
        subject, argument = match["subject"], match["argument"] or ""
        # In "the clock is reset to its initial state", the possessive
        # belongs to the target. Other pronouns still need a context check.
        if match["verb"] == "reset":
            argument = re.sub(r"^(?:(?:to|at) its |[a-z]+ its own )", "", argument)
        if (re.search(r"\b(?:and|or|it|they|this|that|these|those|its|their|if|unless|when)\b",
                      subject + " " + argument) or _PREDICATE.search(argument)):
            return Effect(barrier=True)
        products = frozenset()
        if match["verb"] in {"cut", "split"} and (output := _SPLIT_OUTPUT.match(argument)):
            products = _product_names(output[1])
            argument = argument[:output.start(1)] + argument[output.end(1):]
        # Keep the full target ("left buffer" vs "right buffer"). A source
        # named in the complement is a read, including multiword targets.
        words = _NAME.findall(argument)
        reads = {" ".join(words[i:i+n]) for i in range(len(words)) for n in range(1, 5)}
        reads.update(subject.split())
        return Effect(frozenset(reads), frozenset({subject}), products=products)
    # A passive construction can express a property. Do not infer mutation
    # from the suffix of an adjective, or independence from an auxiliary.
    if any(m["verb"].casefold() not in _PROPERTY for m in _PASSIVE.finditer(body)):
        return Effect(barrier=True)
    first = _PREDICATE.search(body)
    if not first or _ACTION.match(body) and not re.match(
            r"(?:training|test|testing|validation) (?:and |data|records|samples|set|error|accuracy)", body, re.I):
        return Effect(barrier=True)
    action = _ACTION.match(body, first.end() + 1)
    if action and action[0].casefold() not in _PROPERTY:
        return Effect(barrier=True)
    # Active verbs can precede an auxiliary in a relative clause.
    if re.match(r"^(?:we|you|they|i)\b", body, re.I) and _ACTION.search(body):
        return Effect(barrier=True)
    return Effect(frozenset(_references(body, aliases)))


class _AccessLog:
    """Latest destinations for exact accesses and all accesses per object."""

    def __init__(self) -> None:
        self.exact: dict[_Resource, int] = {}
        self.any_cell: dict[_Object, int] = {}

    def latest(self, resource: _Resource) -> int:
        if isinstance(resource, str):
            return self.exact.get(resource, -1)
        obj, index = resource
        if index is None:
            return self.any_cell.get(obj, -1)
        return max(self.exact.get(resource, -1), self.exact.get((obj, None), -1))

    def record(self, resource: _Resource, index: int) -> None:
        self.exact[resource] = max(index, self.exact.get(resource, -1))
        if not isinstance(resource, str):
            obj, _ = resource
            self.any_cell[obj] = max(index, self.any_cell.get(obj, -1))


def order_conflict(left: list[str], right: list[str], key: Callable[[str], Hashable]) -> bool:
    """Test only inverted occurrences, retaining dependencies across other edits.

    For each resource the latest destination of any previous writer and
    reader suffices to detect RAW, WAR or WAW inversions in one linear pass.
    An operation with unknown side effects is an ordering barrier.
    """
    destinations = defaultdict(deque)
    for i, sentence in enumerate(right):
        destinations[_step_key(sentence, key)].append(i)
    latest = barrier = -1
    writes, reads, products = _AccessLog(), _AccessLog(), _AccessLog()
    aliases: dict[str, _Object] = {}
    scales: dict[str, int] = {}
    def repeats_heading(sentences: list[str], index: int) -> bool:
        if not index or not sentences[index - 1].startswith("#"):
            return False
        heading = sentences[index - 1].lstrip("# ").casefold()
        return heading == sentences[index].casefold() and not _ACTION.match(heading)

    for origin, sentence in enumerate(left):
        candidates = destinations[_step_key(sentence, key)]
        if not candidates:
            continue
        index = candidates.popleft()
        if _NAVIGATION.fullmatch(sentence):
            # Moving an editorial cross-reference cannot execute a step.
            continue
        # A short heading echoed as its own body travels with that heading.
        # Do not assign this interpretation if the echo became detached.
        if repeats_heading(left, origin) and repeats_heading(right, index):
            effect = Effect()
        else:
            effect = _effect(sentence, aliases, origin)
        if index < barrier or effect.barrier and index < latest:
            return True
        # Two sheets can independently produce strips. Only a step that
        # uses or mutates the strips must stay ordered with their creation.
        for name in effect.reads | effect.writes | effect.products:
            if index < writes.latest(name) or not effect.scale and index < scales.get(name, -1):
                return True
            if (name in effect.writes or name in effect.products) and index < reads.latest(name):
                return True
            if (name in effect.reads or name in effect.writes) and index < products.latest(name):
                return True
        if effect.scale:
            scales[effect.scale] = max(index, scales.get(effect.scale, -1))
        else:
            for resources, seen in ((effect.reads, reads), (effect.writes, writes), (effect.products, products)):
                for name in resources:
                    seen.record(name, index)
        if effect.barrier:
            barrier = index
        latest = max(latest, index)
    return False
