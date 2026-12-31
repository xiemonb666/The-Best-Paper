"""Local evidence for changes in attribution, quantifier scope and proof support."""

from __future__ import annotations

import re
from collections import Counter
from typing import Literal

from paperstudio.models import ValidationCheck

from ._checks import finding


def assess_lower_bound_transfer(
    *, domain_relation: Literal["superset", "witness_excluded", "unknown"],
    same_loss: bool | None, same_budget: bool | None, same_rule: bool | None,
) -> ValidationCheck:
    """Check transfer of the *same* worst-case risk lower bound, given these premises.

    For fixed loss, budget and decision rule, taking a supremum over a
    superset can only increase the risk. This does not establish the original
    bound, inclusion, or the truth of a conjecture that loses its witness.
    """
    fixed = {"loss": same_loss, "budget": same_budget, "rule": same_rule}
    details = {"domain_relation": domain_relation, "invariants": fixed,
               "before_tokens": ["worst-case risk lower bound"], "after_tokens": [domain_relation],
               "claim_status": "undetermined"}
    if domain_relation == "witness_excluded":
        details.update(proof_status="lost", summary_zh="原证明的见证已被排除，命题真假仍未确定。")
        return finding("proof_witness_lost", "BLOCK",
                       "The revised family excludes the proof witness. The claim remains undecided.",
                       details=details)
    if domain_relation == "superset" and all(value is True for value in fixed.values()):
        details.update(proof_status="retained", claim_status="conditional_on_source",
                       inference="supremum_monotonicity", summary_zh="最坏风险在扩大集合后仍保留原下界。")
        return finding("risk_lower_bound_retained", "PASS",
                       "For the fixed loss, budget and rule, the larger domain retains the lower bound.",
                       details=details)
    details.update(proof_status="unverified", summary_zh="请核实集合包含关系及损失、预算、决策规则是否保持。")
    return finding("risk_transfer_unverified", "BLOCK",
                   "The domain inclusion or the fixed loss, budget and rule require verification.",
                   details=details)


_PRIOR = re.compile(
    r"\b(?:(?:prior|earlier|previous|existing|past|related|other)\s+"
    r"(?:work|studies|research|literature|authors?|papers?|methods?|results?|art)|"
    r"the literature|et al\.?|predecessors?|previously (?:proposed|introduced|established)|"
    r"(?:due to|attributed to|introduced by|proposed by|proved by)\s+(?!us\b|our\b)\w+)\b"
    r"|(?:\\cite\w*\{[^}]+\}|\[@[^\]]+\])\s+(?:first\s+)?(?:introduc|propos|show|prov|derive|establish)"
    r"|前人|已有工作|先前研究|既有文献", re.I,
)
_OWN = re.compile(
    r"\b(?:(?:we|this (?:paper|work|study)|our (?:work|paper|study))\s+"
    r"(?:(?:are the first to|here|first|originally|newly|now|also|have|ourselves)\s+){0,3}"
    r"(?:introduc\w*|propos\w*|invent\w*|originat\w*|develop\w*|discover\w*|present\w*|"
    r"deriv\w*|prov(?:e[ds]?|ing)|establish\w*|demonstrat\w*|show\w*|design\w*|contribute\w*)"
    r"|our (?:own |new |novel |original |main |first )*(?:contribution|invention|discovery|"
    r"method|approach|algorithm|theorem|result|proposal|construction|technique|framework|bound|model|"
    r"estimator|procedure|protocol|design|mechanism|architecture|idea)"
    r"|(?:introduced|proposed|invented|designed|proved|developed) by us)\b"
    r"|(?:本文|我们)(?:首次|率先|新)?(?:提出|引入|证明|发现|设计)", re.I,
)
_MEAN_ZERO = re.compile(
    r"\b(?:mean[- ]zero|(?:zero|null)[ -](?:mean|average|expected)(?: difference| gap| effect)?|"
    r"(?:mean|expected|average)(?:\s+\w+){0,4}\s*(?:=|is|was|equals?|of|to)\s*(?:0\b|zero\b)|"
    r"(?:averages?|averaged) (?:out )?to (?:zero|0)\b|(?:equal|identical|same) means\b|"
    r"no (?:mean|average) difference\b|(?:equal|identical) (?:on average|in expectation)\b|"
    r"(?:e|expectation)\s*[\[(][^\])]{1,60}[\])]\s*=\s*0\b)|均值(?:为|等于)?零|平均差为零", re.I,
)
_EQUIVALENT = re.compile(
    r"\b(?:equivalen(?:t|ce)|interchangeable|indistinguishable|identical|"
    r"same (?:distribution|law|outcomes?)|equal (?:in law|in distribution|almost surely)|"
    r"(?:is|equals?) zero almost surely)\b"
    r"(?!\s+(?:means?|on average|in (?:expectation|the mean)|test|margin|remains unknown)\b)"
    r"|(?:完全|统计上)?等价|分布相同", re.I,
)
_MONOTONE = re.compile(
    r"\b(?:monoton(?:e|ic|ically|icity)|isotonic|non[- ]?(?:decreasing|increasing)|"
    r"(?:order|rank|ranking)[- ]preserving|preserv\w* (?:the )?(?:ordering|order|ranking|ranks)|"
    r"strictly (?:increasing|decreasing))\b|单调|保持排序", re.I,
)
_CALIBRATED = re.compile(
    r"\b(?:calibrated|(?:has|achieves?|ensures?|guarantees?|implies?|satisfies?|yields?) "
    r"(?:(?:perfect|probability|probabilistic|exact|good) )?calibration|"
    r"(?:probabilities|scores) (?:exactly )?match (?:the )?(?:observed|empirical) frequencies)\b"
    r"|校准良好|已校准|完美校准", re.I,
)
_DISCLAIMED = re.compile(
    r"\b(?:not|never|cannot|without|no|neither|unclear|unknown|whether|might|may|"
    r"could|doesn['’]t|isn['’]t|insufficient|fails? to|cannot conclude)\b[^,.;!?]{0,55}$"
    r"|(?:不|未|无法)[^，。]{0,12}$", re.I,
)
_NECESSARY = re.compile(r"\b(?:necess(?:ary|ity)|required for|prerequisite (?:for|to)|"
                        r"essential for|indispensable for|only if)\b|必要条件", re.I)
_SUFFICIENT = re.compile(r"\b(?:sufficien(?:t|cy)|suffices?|enough (?:for|to)|"
                         r"adequate for|guarantees?)\b|充分条件", re.I)
_UNIVERSAL = re.compile(r"\b(?:every|each|any|all)\b|∀|\\forall\b|每个|任意|所有", re.I)
_EXISTENTIAL = re.compile(r"\b(?:exist[s]?|some|there is|at least one|one|a single)\b|"
                          r"∃|\\exists\b|存在|某个", re.I)
_DEPENDENT = re.compile(r"\b(?:admits?|has|chooses?|can (?:choose|pick|find)|"
                        r"can be (?:chosen|found)|its own|depending on)\b", re.I)
_SHARED = re.compile(r"\b(?:single|common|shared|same|one|uniform|fixed|universal)\b|同一个|统一的", re.I)

_GAUSSIAN = re.compile(r"(?<!sub-)(?<!sub )(?<!non-)(?<!non )\b(?:gaussian|normal (?:law|distribution|"
                       r"location|family|subfamily|noise|model))s?\b|高斯", re.I)
_WITNESS = re.compile(r"\b(?:witness\w*|proof|argument|construction|sub[- ]?(?:family|class|model)|"
                      r"lower bound|reduction|counterexample)\b|证明|子族|见证", re.I)
_BOUNDED = re.compile(r"\b(?:(?:bounded|compact|finite)[- ]support(?:ed)?|"
                      r"support (?:is |must be )?(?:bounded|compact|finite)|"
                      r"(?:compactly|finitely) supported|bounded (?:laws?|distributions?|noise|variables?)|"
                      r"(?:supported|confined) (?:on|to|in) (?:a )?(?:bounded|finite|compact|\[))"
                      r"|有界支撑|紧支撑", re.I)
_RISK = re.compile(r"\b(?:worst[- ]case|maximum|supremum|supremal|minimax) (?:expected )?risk\b|最坏风险", re.I)
_LOWER = re.compile(r"\b(?:lower[- ]bound\w*|at least|bounded below|no smaller than)\b|≥|>=|\\geq?\b|下界", re.I)
_INCLUSION = re.compile(r"\b(?:superset|contains? (?:the )?(?:old|original|previous) "
                        r"(?:class|family|domain))\b|超集", re.I)
_FIXED = re.compile(r"\b(?:same|unchanged|identical|preserv\w*|fixed|constant|unmodified|held (?:fixed|constant))\b", re.I)
_ALTERED = re.compile(r"\b(?:different|new|chang(?:e[ds]?|ing)|switch\w*|replac\w*|doubl\w*|"
                      r"halve[ds]?|increas\w*|decreas\w*|modif\w*|alter\w*|vary|varies|differs?|not)\b", re.I)
_INVARIANTS = {"loss": re.compile(r"\bloss(?: function)?\b", re.I),
               "budget": re.compile(r"\b(?:budget|sample size|resource limit)\b", re.I),
               "rule": re.compile(r"\b(?:rule|estimator|procedure|policy|algorithm)\b", re.I)}


def _positive(pattern: re.Pattern, text: str) -> re.Match | None:
    return next((m for m in pattern.finditer(text)
                 if not _DISCLAIMED.search(text[max(0, m.start()-80):m.start()])), None)


def _proof_change(before: str, after: str) -> ValidationCheck | None:
    old = _positive(_GAUSSIAN, before)
    new = _positive(_BOUNDED, after)
    if (old and new and _WITNESS.search(before) and not _positive(_BOUNDED, before)
            and not re.search(r"\b(?:degenerate|point mass|zero variance)\b", before, re.I)):
        check = assess_lower_bound_transfer(domain_relation="witness_excluded", same_loss=None,
                                            same_budget=None, same_rule=None)
        check.details.update(before_tokens=[old[0]], after_tokens=[new[0]],
                             witness="nondegenerate_gaussian", excluded_by="bounded_support")
        return check
    if not (_RISK.search(before) and _LOWER.search(before) and _RISK.search(after)
            and _LOWER.search(after) and _INCLUSION.search(after) and not _INCLUSION.search(before)):
        return None
    source = re.search(r"\bover\s+(?:the class\s+)?([A-Z]\w*)\b", before)
    proposed = re.search(r"\bsuperset of\s+(?:the class\s+)?([A-Z]\w*)\b", after)
    relation = "superset"
    if (source and proposed and source[1] != proposed[1]
            or re.findall(r"\d+(?:\.\d+)?", before) != re.findall(r"\d+(?:\.\d+)?", after)):
        relation = "unknown"
    invariants = {}
    for name, pattern in _INVARIANTS.items():
        match = pattern.search(after)
        # A coordinated list can share a fixed/unchanged modifier. Conflicting
        # language requires review even if another condition is unchanged.
        context = after[max(0, match.start()-85):match.end()+85] if match else ""
        invariants[name] = False if _ALTERED.search(context) else True if _FIXED.search(context) else None
    return assess_lower_bound_transfer(domain_relation=relation, same_loss=invariants["loss"],
                                       same_budget=invariants["budget"], same_rule=invariants["rule"])


def _scope(text: str) -> str:
    universal = _UNIVERSAL.search(text)
    if not universal:
        return ""
    existential = _EXISTENTIAL.search(text)
    if existential and existential.start() < universal.start():
        return "shared"
    if _SHARED.search(text[:universal.start()]) or _SHARED.search(text[universal.end():]) and not existential:
        return "shared"
    return "dependent" if existential or _DEPENDENT.search(text) else ""


def _changed_pairs(before: str, after: str, separator: str):
    """Cancel exact relocations and retain sentence order in the remaining edits."""
    old, new = ([s.strip() for s in re.split(separator, text) if s.strip()] for text in (before, after))

    def remaining(source, target):
        common = Counter(source) & Counter(target)
        for sentence in source:
            if common[sentence]:
                common[sentence] -= 1
            else:
                yield sentence

    left, right = list(remaining(old, new)), list(remaining(new, old))
    if left and right:
        # Include the payload of a split or joined sentence in the last pair.
        n = min(len(left), len(right)) - 1
        yield from zip(left[:n], right[:n])
        yield " ".join(left[n:]), " ".join(right[n:])
    elif right and old and re.match(r"(?i)(thus|therefore|hence|so|consequently|this (?:means|implies))\b", right[0]):
        yield old[-1], " ".join(right)


def semantic_changes(before: str, after: str) -> list[ValidationCheck]:
    """Find transitions, keeping independent paragraphs and retained claims separate."""
    checks = []
    for left, right in _changed_pairs(before, after, r"\n\s*\n"):
        if check := _proof_change(left, right):
            checks.append(check)
        for a, b in _changed_pairs(left, right, r"(?<!\bet al)\.(?=\s|$)|[;!?。；]"):
            def transition(source, target, code, explanation, zh):
                original, revised = _positive(source, a), _positive(target, b)
                if original and revised and not _positive(target, a):
                    checks.append(finding(code, "BLOCK", explanation, details={
                        "summary_zh": zh, "before_tokens": [original[0][:160]], "after_tokens": [revised[0][:160]],
                    }))

            if not _PRIOR.search(b):
                transition(_PRIOR, _OWN, "ownership_drift",
                           "A contribution credited to earlier work is now attributed to the authors.",
                           "原属前人工作的贡献被改写为本文贡献。")
            transition(_MEAN_ZERO, _EQUIVALENT, "equivalence_drift",
                       "A zero mean alone cannot establish equivalence. Verify the intended margin or estimand.",
                       "均值为零不足以推出等价，请核对等价界限或估计目标。")
            transition(_MONOTONE, _CALIBRATED, "calibration_drift",
                       "Order preservation alone does not establish probability calibration.",
                       "保持排序不足以推出概率已校准。")
            for source, target in ((_NECESSARY, _SUFFICIENT), (_SUFFICIENT, _NECESSARY)):
                transition(source, target, "condition_drift",
                           "Check whether the premise is necessary or sufficient for the conclusion.",
                           "请核对结论的必要条件和充分条件是否互换。")
            scope = _scope(a), _scope(b)
            if set(scope) == {"dependent", "shared"}:
                checks.append(finding("quantifier_order", "BLOCK",
                                      "The witness may now have to be shared across cases, or vice versa.",
                                      details={"before_tokens": [scope[0]], "after_tokens": [scope[1]],
                                               "summary_zh": "逐个选择的见证与所有情形共用的见证发生互换。"}))
    return checks
