"""Order constraints for scientific prose, algorithms and scoped formulas."""

from __future__ import annotations

import re
from collections import Counter, defaultdict, deque
from collections.abc import Callable, Hashable
from dataclasses import dataclass

from ._syntax import scan


_ID = r"(?:\\[A-Za-z]+|[^\W\d]\w*)"
_INDEX = r"(?:\s*\[[^\[\];\n]+\])*"
_OP = r"(?::=|←|≔|<-|\\(?:gets|leftarrow|coloneqq)\b|[-+*/]?=(?!=))"
_ASSIGN = re.compile(rf"(?P<var>{_ID})(?P<index>{_INDEX})\s*(?P<op>{_OP})\s*(?P<rhs>.+)")
_NAME = re.compile(_ID)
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
    r"(?:\s+(?:\d+(?:\.\d+)*|[A-Z]))?\s*(?:[.:]|\*{1,2}|\}|$)", re.I | re.M,
)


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


def fenced_algorithms(text: str) -> list[str]:
    """Review computational steps separately from prose and literal examples."""
    return [m[2] for m in _FENCED.finditer(text)
            if _CODE.search(m[2]) or any(_ACTION.match(s.strip()) for s in m[2].splitlines())]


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
    r"first|second|third|next|finally|afterwards?|subsequently|before|after|step)\b"
    r"|\b(?:followed by|previous(?:ly)?|afterwards?|subsequently|then)\b", re.I,
)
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


@dataclass(frozen=True)
class Effect:
    reads: frozenset[str] = frozenset()
    writes: frozenset[str] = frozenset()
    barrier: bool = False
    scale: str = ""


def _effect(statement: str) -> Effect:
    body = _STEP.sub("", statement).strip().strip("$\x60").strip()
    if re.fullmatch(r"\\(?:sub)*section\*?\{[^{}]+\}|#{1,6} [^#]+", body):
        # Moving a self-contained description across an ordinary heading
        # does not exchange two steps. Theorem/proof scope is checked first.
        return Effect()
    if body.startswith(r"\(") and body.endswith(r"\)"):
        body = body[2:-2].strip()
    if match := _ASSIGN.fullmatch(body):
        name = match["var"]
        # Symbolic indices may alias. Record both the base write and the
        # index reads, so changing i also conflicts with a write to a[i].
        rhs = match["rhs"]
        reads = set(_NAME.findall(match["index"] + " " + rhs))
        if match["op"] in {"+=", "-=", "*=", "/="}:
            reads.add(name)
        opaque = bool(re.search(r"\w\s*\(|[:=;]|\\(?:gets|leftarrow)|←", rhs))
        return Effect(frozenset(reads), frozenset({name}), opaque)
    if match := _SCALE.fullmatch(body):
        name = match["subject"].casefold().removeprefix("the ")
        return Effect(frozenset({name}), frozenset({name}), scale=name)
    if _SEQUENCE.search(body) or _STEP.search(statement) or _SCOPE.search(body):
        return Effect(barrier=True)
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
    return Effect(frozenset(_NAME.findall(body)))


def order_conflict(left: list[str], right: list[str], key: Callable[[str], Hashable]) -> bool:
    """Test only inverted occurrences, retaining dependencies across other edits.

    For each resource the latest destination of any previous writer and
    reader suffices to detect RAW, WAR or WAW inversions in one linear pass.
    An operation with unknown side effects is an ordering barrier.
    """
    destinations = defaultdict(deque)
    for i, sentence in enumerate(right):
        destinations[key(sentence)].append(i)
    latest = barrier = -1
    writes: dict[str, int] = {}
    reads: dict[str, int] = {}
    scales: dict[str, int] = {}
    def repeats_heading(sentences: list[str], index: int) -> bool:
        if not index or not sentences[index - 1].startswith("#"):
            return False
        heading = sentences[index - 1].lstrip("# ").casefold()
        return heading == sentences[index].casefold() and not _ACTION.match(heading)

    for origin, sentence in enumerate(left):
        candidates = destinations[key(sentence)]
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
            effect = _effect(sentence)
        if index < barrier or effect.barrier and index < latest:
            return True
        for name in effect.reads | effect.writes:
            if index < writes.get(name, -1) or not effect.scale and index < scales.get(name, -1):
                return True
            if name in effect.writes and index < reads.get(name, -1):
                return True
        if effect.scale:
            scales[effect.scale] = max(index, scales.get(effect.scale, -1))
        else:
            for resources, seen in ((effect.reads, reads), (effect.writes, writes)):
                for name in resources:
                    seen[name] = max(index, seen.get(name, -1))
        if effect.barrier:
            barrier = index
        latest = max(latest, index)
    return False
