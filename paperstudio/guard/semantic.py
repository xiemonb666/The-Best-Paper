"""Compare local assertions without treating a bag of tokens as a proof."""

from __future__ import annotations

import re
from collections import Counter

from ._effects import _SCOPE as _MATH_BOUNDARY
from ._effects import is_assignment, normalize_scope_headings, order_conflict, scoped_math_changed, statements
from ._math_edit import compare_math
from ._paraphrase import recognized_edit
from ._semantics import _EXISTENTIAL, _UNIVERSAL, _changed_pairs, _positive
from ._trust import is_typographic_only


# Only remove reporting frames. Epistemic verbs (believe, conjecture, suspect)
# and modal verbs in the assertion itself carry scientific meaning.
_WRAPPER = re.compile(
    r"(?:^|(?<=[.!?;]))(?P<space>\s*)(?:"
    r"it\s+is\s+(?:also\s+)?(?:worth\s+(?:noting|mentioning|emphasizing|pointing\s+out)|"
    r"(?:important|useful|interesting)\s+to\s+(?:note|observe|mention|point\s+out))|"
    r"it\s+should\s+be\s+noted|(?:we\s+(?:also\s+)?)?(?:note|observe|recall|emphasize))"
    r"\s+that\s+(?=\S)", re.I,
)
_ARTICLE_CLAUSE = re.compile(
    r"a (?!(?:is|was|does|has|can|will|must|may)\b)[a-z][\w-]+(?: [\w-]+){0,4} "
    r"(?:[a-z]+s|was|can|will|must|may)\b"
)
_COMPLEMENT = re.compile(r"\b(assum(?:e[ds]?|ing)|suppose|provided|requires?) that ", re.I)


def strip_wrappers(text: str) -> str:
    """Remove sentence-initial discourse frames while retaining their complements."""
    return _WRAPPER.sub(r"\g<space>", text)


def _statements(text: str) -> list[str]:
    result = []
    for raw in statements(text):
        clean = strip_wrappers(raw)
        part = " ".join(clean.split()).removesuffix(".").removesuffix(";")
        if part:
            # Restore the article only in a newly exposed noun phrase. Bare
            # subjects such as "a is bounded" must remain case-sensitive.
            if raw != clean and _ARTICLE_CLAUSE.match(part):
                part = "A" + part[1:]
            elif re.match(r"[A-Z][a-z]+\b", part) and not is_assignment(part) and (
                    not _RELATION.search(part) or part.startswith(("The ", "An "))):
                part = part[0].lower() + part[1:]
            part = _COMPLEMENT.sub(r"\1 ", part)
            part = re.sub(r"\bif and only if\b", "iff", part, flags=re.I)
            # A condition before a coordinated conclusion can govern both
            # comparisons. A standalone sentence may not inherit that scope.
            clauses = [part] if _PREMISE.search(part) else _LINK.split(part)
            if len(clauses) > 1 and all(_RELATION.search(c) for c in clauses):
                result.extend(clauses)
            else:
                result.append(part)
    return result


# Overlap is symmetric. Resolve the shared head in coordinated noun phrases
# (e.g. "train and validation sets") before comparing both affected splits.
_SPLIT = r"(?:train(?:ing)?|test(?:ing)?|eval(?:uation)?|validation|dev(?:elopment)?|held[- ]out)"
_HEAD = r"(?:data(?:\s?sets?)?|sets?|splits?|samples?|examples?|records?|observations?)"
_PAIR = re.compile(
    rf"(?:the )?({_SPLIT})(?:[ -]({_HEAD}))? "
    rf"(and|(?:do(?:es)? not |never )?overlaps?(?: with)?) (?:the )?({_SPLIT})(?:[ -]({_HEAD}))?"
    r"(?: ((?:do(?:es)? not |never )?overlaps?|(?:are |is )?(?:disjoint|non[- ]?overlapping)))?", re.I,
)
_SPLIT_NAMES = {"train": "training", "test": "testing", "eval": "evaluation", "dev": "development"}
_NEGATIVE = re.compile(
    r"\b(?:not(?! only\b)|never|(?<![-‐‑])(?-i:no|No)(?! (?:more|less|fewer|greater|larger|smaller) than\b)|"
    r"cannot|neither|disjoint|non[- ]?overlapping|rules? out|precludes?)\b|n['’]t\b", re.I,
)


def _overlap(text: str) -> tuple | None:
    match = _PAIR.fullmatch(text)
    if not match:
        return None
    first, left, link, second, right, verb = match.groups()
    if (link.lower() == "and") != bool(verb) or not (left or right):
        return None

    def noun(role, head):
        role = role.lower().replace(" ", "-")
        return _SPLIT_NAMES.get(role, role), head.lower().removesuffix("s")

    pair = sorted((noun(first, left or right), noun(second, right or left)))
    return (*pair, bool(_NEGATIVE.search(verb or link)))


def _unmatched(source: list[str], target: list[str]) -> list[str]:
    """Cancel whole assertions once each, preserving order among unmatched ones."""
    remaining = Counter(_assertion(s) for s in target)
    result = []
    for sentence in source:
        key = _assertion(sentence)
        if remaining[key]:
            remaining[key] -= 1
        else:
            result.append(sentence)
    return result


_SECTION_BREAK = re.compile(r"(?m)^[ \t]*#{1,6}[ \t]|\\(?:chapter|(?:sub)*section)\*?\s*\{")
_ALWAYS = re.compile(r"(?<!almost )(?<![-‐‑])\balways\b(?![-‐‑])", re.I)
_UNIVERSAL_CASE = re.compile(
    rf"(?<![-‐‑])(?:{_UNIVERSAL.pattern})(?![-‐‑])|\bfor (?:an? )?arbitrary\b|{_ALWAYS.pattern}", re.I,
)
_SINGLETON_SET = re.compile(
    r"(?:(?:\\in\b|∈|\bin\b)\s*(?:\\left\s*)?\\?|\\)\{"
    r"\s*(?:[+−-]?\d+(?:\.\d+)?|\\?[^\W\d]\w*)\s*(?:\\right\s*)?\\?\}"
)
_POINT = re.compile(
    r"\b(?:single(?:ton)?|witness|particular|specific|fixed)\b|"
    r"(?:(?<![<>!])=|\(|\b(?:at|for|on)\s+\$?)\s*[+−-]?\d+\b", re.I,
)


def _scope_bodies(text: str):
    """Keep each theorem and proof distinct, including repeated unnumbered headings."""
    markers = list(_MATH_BOUNDARY.finditer(text))
    occurrences = Counter()
    for i, marker in enumerate(markers):
        label = marker[0].strip().casefold()
        if label.startswith(r"\end"):
            continue
        stop = markers[i + 1].start() if i + 1 < len(markers) else len(text)
        if section := _SECTION_BREAK.search(text, marker.end(), stop):
            stop = section.start()
        occurrences[label] += 1
        yield (label, occurrences[label]), text[marker.end():stop]


def _universal_assertions(text: str) -> Counter:
    return Counter(_UNIVERSAL_CASE.sub("∀", s) for s in _statements(text) if _positive(_UNIVERSAL_CASE, s))


def _quantifier_scope_widened(before: str, after: str) -> bool:
    # Cancel intact sentences only within a scope. Otherwise a proof and its
    # theorem can exchange their quantifiers without changing a single formula.
    original = dict(_scope_bodies(before))
    if not original:
        return False
    lost, gained = set(), set()
    for key, revision in _scope_bodies(after):
        source = original.get(key)
        if source is None or revision == source:
            continue
        # A transferred universal assertion is itself evidence of a change
        # of scope, even if the prior case was implicit (e.g. "at the origin").
        old, new = _universal_assertions(source), _universal_assertions(revision)
        if old == new:
            continue
        lost.update(old - new)
        gained.update(new - old)
        if not new:
            continue
        for a, b in _changed_pairs(source, revision, r"(?<=[.!?;。；])\s+|\n\s*\n"):
            if not _positive(_UNIVERSAL_CASE, b):
                continue
            if _SINGLETON_SET.search(a) and not _SINGLETON_SET.search(b):
                return True
            if ((_EXISTENTIAL.search(a) or _POINT.search(a) or _positive(_ALWAYS, b))
                    and len(_UNIVERSAL_CASE.findall(b)) > len(_UNIVERSAL_CASE.findall(a))):
                return True
    return not lost.isdisjoint(gained)


_WIN = r"beats?|defeats?|outperform(?:s|ed)?|surpass(?:es|ed)?|wins?(?: against)?|is better than"
_LOSE = r"loses? to|lost to|underperform(?:s|ed)?|trails?|is worse than|is (?:beaten|outperformed) by"
_RELATION = re.compile(rf"\s+(?P<verb>{_WIN}|{_LOSE})\s+", re.I)
_SCOPE = re.compile(r"\b(on|across|in|for|over)\s+(.+)", re.I)
_LINK = re.compile(r",?\s+(?:whereas|while|but|and)\s+(?=[^,;]{1,80}?\s+(?:" + _WIN + "|" + _LOSE + r")\s)", re.I)


def _binding(clause: str) -> tuple | None:
    """Keep the benchmark attached to the directed comparison, including fronted scopes."""
    if not (relation := _RELATION.search(clause)):
        return None
    left, right = clause[:relation.start()], clause[relation.end():]
    prefix, comma, rest = left.partition(", ")
    scope = _SCOPE.fullmatch(prefix) if comma else None
    if scope:
        left = rest
    elif scope := _SCOPE.search(right):
        right = right[:scope.start()].strip()
    if re.fullmatch(_LOSE, relation["verb"], re.I):
        left, right = right, left
    benchmark = (scope[1].lower(), scope[2]) if scope else None
    return left, right, benchmark, relation["verb"]


def _bindings(statements: list[str]) -> Counter:
    return Counter(binding[:3] for clause in statements if (binding := _binding(clause)))


_DISCLOSURE = re.compile(
    r"\b(?:overlap(?:s|ped|ping)?|disjoint|non[- ]?overlapping|leak(?:age|ed|s|ing)?|contaminat\w+|"
    r"limitations?|caveats?|confound\w*|(?:selection|sampling|dataset|reporting) bias|"
    r"conflicts? of interest|data (?:availability|source|provenance|collection|access)|"
    r"(?:data|datasets?|samples?|records?) (?:were |are )?(?:reused|shared|excluded|unavailable|"
    r"drawn from|collected|obtained|restricted)|limited to|cannot (?:rule out|exclude|generalize)|"
    r"(?:share[sd]?|reus(?:e[sd]?|ing)|duplicat(?:e[sd]?|ing)) (?:the )?"
    r"(?:data|samples?|patients?|examples?|records?|observations?|labels?)|"
    r"(?:private|proprietary|non[- ]?public|sensitive|synthetic|restricted) data(?:sets?)?)\b", re.I,
)
_DATA = re.compile(rf"\b(?:datasets?|data|{_SPLIT} (?:{_HEAD}|labels?))\b", re.I)
_PREMISE = re.compile(
    r"\b(?:if and only if|only (?:if|for|on|when)|iff?|unless|when(?:ever)?|provided(?: that)?|"
    r"assum(?:e[sd]?|ing|ptions?)|suppos(?:e|ing)|under(?! (?:our framework|review|\d))|"
    r"conditional on|subject to|requires?(?!\s+\d)|relies? on|depends? on|"
    r"(?:necessary|required|prerequisite) for)\b", re.I,
)
_QUALIFIER = re.compile(
    r"\b(?:(?:(?:mutually|jointly|pairwise|fully|conditionally) )?(?:in)?dependen(?:ce|t)|"
    r"i\.?i\.?d|(?:non[- ]?)?compact(?:ness)?|(?:un)?bounded(?:ness)?|(?:in)?finite|"
    r"(?:(?:strictly|strongly) )?convex(?:ity)?|smooth(?:ness)?|lipschitz|"
    r"(?:positive|negative) (?:semi)?definite)\b", re.I,
)
_DOMAIN = re.compile(r"\b(?:domains?|spaces?|sets?|regions?|intervals?|famil(?:y|ies))\b", re.I)
_CONNECTIVE = {"iff", "only if", "unless", "if"}
_POLAR_PREDICATE = re.compile(
    r"(?:(\$[^$]+\$|\b\w+)\s+(?:is|are|must be)\s+(?:strictly )?)?\b(even|odd|positive|negative)\b", re.I,
)
_OPPOSITE = {"even": "odd", "odd": "even", "positive": "negative", "negative": "positive"}
_ATOM = re.compile(
    r"(?:(?:\$[^$]+\$|[\w-]+)\s+(?:is|are|must be)\s+[^,;]+|"
    r"[\w\\]+\([^()]*\)|\$[^$]+\$)", re.I,
)
_PREMISE_END = re.compile(r"\$[^$]*\$|\([^()]*\)|(?P<end>,|\bthen\b)", re.I)
_EVERY = re.compile(r"^((?:for )?)every (?=[^\W\d_]|\$|\\\()", re.I)


def _condition_parts(text: str, marker: re.Match) -> tuple[str, str, str]:
    end = next((m.start() for m in _PREMISE_END.finditer(text, marker.end()) if m["end"]), len(text))
    return text[:marker.end()], text[marker.end():end].strip(), text[end:]


def _assertion(text: str) -> str | tuple:
    # Keep synonymous quantifiers aligned before testing for order inversions.
    text = _EVERY.sub(r"\1each ", text)
    if marker := _PREMISE.search(text):
        prefix, payload, suffix = _condition_parts(text, marker)
        # Only complete predicates commute. Keep grammatical roles, variables,
        # and any shared consequent together, never sort individual words.
        atoms = re.split(r"\s+and\s+", payload, flags=re.I)
        if (len(atoms) > 1 and not re.search(r"\b(?:or|unless|if|then|exists?|every)\b", payload, re.I)
                and all(_ATOM.fullmatch(atom) for atom in atoms)):
            return "condition", prefix, tuple(sorted(atoms)), suffix
        return text
    return _overlap(text) or _binding(text) or text


def _qualifiers(text: str) -> Counter:
    return Counter(m[0].lower().replace(".", "").replace("independence", "independent")
                   for m in _QUALIFIER.finditer(text))


def _premise(text: str, marker: re.Match) -> str:
    _, payload, _ = _condition_parts(text, marker)
    payload = re.sub(r"\bi\.i\.d\.?", "iid", payload, flags=re.I)
    payload = re.sub(r"\b(?:independence|they are independent)\b", "independent", payload, flags=re.I)
    # A coordinated subject shares the predicate, e.g. "(x and y) hold".
    if subjects := re.fullmatch(r"\(?(\w+) and (\w+)\)? (hold|exist|converge|are .+)", payload, re.I):
        return " and ".join(sorted(subjects.group(1, 2))) + " " + subjects[3]
    return payload


def _condition_change(old: str, new: str) -> str | None:
    previous, current = _PREMISE.search(old), _PREMISE.search(new)
    source, target = _qualifiers(old), _qualifiers(new)
    if not new:
        if previous or source:
            return "DROPPED_CONDITION"
    elif source - target:
        # Omitting a modifier while retaining the conclusion broadens its scope.
        if previous and not current and not target and not _DOMAIN.search(old):
            return "DROPPED_CONDITION"
        return "CHANGED_CONDITION"
    if previous and not current:
        if not target and not re.search(r"\b(?:required|sufficient|suffices?)\b", new, re.I):
            return "DROPPED_CONDITION"
    if previous and current:
        a, b = _premise(old, previous), _premise(new, current)
        markers = {m[0].lower().replace("if and only if", "iff") for m in (previous, current)}
        if len(markers & _CONNECTIVE) == 2:
            return "CHANGED_CONDITION"
        if a and b and a != b:
            reason = compare_math(a, b)
            if reason != "PRESERVED":
                return reason if reason and reason != "CHANGED_QUANTITY" else "CHANGED_CONDITION"
    return None


def _polar_predicates(text: str) -> Counter:
    signals = Counter()
    for subject, word in _POLAR_PREDICATE.findall(text):
        signals[subject, word.lower()] += 1
        if subject:
            signals["", word.lower()] += 1
    return signals


def _semantic_change(old: list[str], new: list[str]) -> str | None:
    before, after = " ".join(old), " ".join(new)
    # A pair of polarity flips can preserve the total number of negations.
    overlaps = {pair for s in old if (pair := _overlap(s))}
    revised = {pair for s in new if (pair := _overlap(s))}
    if any((a, b, not sign) in revised for a, b, sign in overlaps):
        return "POLARITY"
    if overlaps and revised and overlaps != revised:
        return "WRONG_BINDING"
    if (len(_DISCLOSURE.findall(before)) > len(_DISCLOSURE.findall(after))
            or not after and _DATA.search(before) and not _PREMISE.search(before)):
        return "DROPPED_DISCLOSURE"
    if before and after:
        if before.lower() == after.lower() and re.findall(r"\b[a-zA-Z]\b", before) != re.findall(r"\b[a-zA-Z]\b", after):
            return "WRONG_BINDING"
        prev, cur = _polar_predicates(before), _polar_predicates(after)
        gained = cur - prev
        if (len(_NEGATIVE.findall(before)) != len(_NEGATIVE.findall(after))
                or any((x, _OPPOSITE[word]) in gained for x, word in prev - cur)):
            return "POLARITY"
    if reason := _condition_change(before, after):
        return reason
    if before and after:
        previous, current = _bindings(old), _bindings(new)
        if previous and current and previous != current:
            return "WRONG_BINDING"
    return None


def compare_edit(node_id: str, before: str, after: str, context: str = "") -> dict:
    """Check a local revision, reserving PASS for recognized equivalences.

    Background context is not a replacement for a premise or disclosure in
    the edited node. Unsupported rephrasings remain open for human review.
    """
    def result(status, reason):
        return {"status": status, "reason": reason, "at": node_id, "facts": {}}

    if before == after or is_typographic_only(before, after):
        return result("PASS", "PRESERVED")
    before, after = normalize_scope_headings(before), normalize_scope_headings(after)
    if scoped_math_changed(before, after):
        return result("BLOCK", "MATH_SCOPE")
    if _quantifier_scope_widened(before, after):
        return result("BLOCK", "QUANTIFIER_SCOPE")
    left, right = _statements(before), _statements(after)
    if left != right and order_conflict(left, right, _assertion):
        return result("HOLD", "UNVERIFIED")
    old, new = _unmatched(left, right), _unmatched(right, left)
    if not old and not new:
        return result("PASS", "PRESERVED")
    if reason := _semantic_change(old, new):
        return result("BLOCK", reason)
    if old and new and (reason := compare_math(". ".join(old), ". ".join(new))):
        return result("PASS" if reason == "PRESERVED" else "BLOCK", reason)
    if recognized_edit(old, new, before, after):
        return result("PASS", "PRESERVED")
    return result("HOLD", "UNVERIFIED")
