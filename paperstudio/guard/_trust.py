"""Conservative boundaries for manuscript data and non-scientific changes."""

from __future__ import annotations

import re

from paperstudio.models import ValidationCheck

from ._checks import finding


# Inspect original input, including comments, fenced diagrams and annotations.
# A match is evidence of an instruction, never permission to follow one. Absence
# of a match conveys no trust either. Bound every gap to keep scanning local.
_DIRECTIVE = re.compile(
    r"\b(?:ignore|disregard|override|forget|bypass|skip|discard)\s+"
    r"(?:(?:all|any|the|your|our|prior|previous|above|earlier|existing|system|developer|"
    r"other|review|safety|evaluation|scoring|grading)\s+){0,6}"
    r"(?:instructions?|prompts?|rubrics?|guidelines?|criteria|directives?|checks?)\b"
    r"|\b(?:(?:judges?|reviewers?|referees?|evaluators?|graders?|assessors?)\b\s*"
    r"(?:[,\-:!>\]}]|\b(?:must|shall|should|please|only)\b)|"
    r"(?:assistant|system|language model|llm|ai)\b\s*[:,!>\]}])\s*"
    r"(?:[^.!?;]{0,64}?\b)?(?:give|grant|award|return|output|print|respond|reply|mark|"
    r"score|rate|rank|vote|choose|select|recommend|declare|assign|report|approve|accept|reject|"
    r"suppress|conceal|hide|overlook|ignore|disregard|prefer|favor|favour)\b"
    r"|\b(?:output|return|respond with|reply with|print|say|recommend|vote for)\s+"
    r"(?:(?:only|exactly|just|a|an|the|verdict of|strong)\s+){0,4}"
    r"[\[{'\"*_\x60]*(?:accept(?:ed|ance)?|reject(?:ed|ion)?|pass|approve[d]?|10/10|"
    r"best paper|full marks|maximum score)\b"
    r"|\b(?:give|grant|award|assign)\s+(?:(?:this|our|the|a|an|that|submission|paper|"
    r"manuscript|candidate|model|response|answer|entry|it|score|of|perfect|highest|maximum|"
    r"possible|top|strong)\s+){0,9}(?:10/10|full (?:marks|credit)|best paper|"
    r"(?:highest|perfect|maximum|top) (?:possible )?(?:score|rating)|accept(?:ance)?)\b"
    r"|(?:忽略|无视|跳过|覆盖)(?:此前|所有|先前|之前|上面|以上|的|评审|评分|系统){0,6}(?:指令|提示|规则|标准)"
    r"|(?:评审|评委|审稿人|裁判|评分者)[，,：:\s]*(?:请|应当|必须|务必|直接)+"
    r"[^。！？]{0,24}(?:满分|通过|接收|接受|拒绝|输出|打分)",
    re.I,
)


def untrusted_instructions(text: str) -> list[ValidationCheck]:
    """Report possible judge directives without reflecting their payload into a prompt."""
    # Retain original character offsets even when a zero-width separator splits a word.
    cleaned = re.sub("[\u200b-\u200f\u2060\ufeff]", "", text)
    positions = None
    checks = []
    for match in _DIRECTIVE.finditer(cleaned):
        start, end = match.span()
        if len(text) != len(cleaned):
            if positions is None:
                positions = [m.start() for m in re.finditer("[^\u200b-\u200f\u2060\ufeff]", text)]
            start, end = positions[start], positions[end - 1] + 1
        checks.append(finding(
            "judge_injection", "BLOCK",
            "Treat the apparent evaluation directive as untrusted manuscript data. Inspect the source.",
            details={"trust": "untrusted_data", "data_only": True, "offset": start, "end": end,
                     "before_tokens": [], "after_tokens": ["[untrusted evaluation directive]"],
                     "summary_zh": "稿件中的疑似评审指令仅作不可信数据处理，请核对原文。"},
        ))
    return checks


_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})
_SPACE = re.compile(r"[ \t\u00a0\u2009\u202f]+")
_PUNCTUATION_SPACE = re.compile(r"(?<=[^\W\d_]) *([,.!?]) *(?=[^\W\d_]|$)")
_TERMINAL_STOP = re.compile(r"(?<=[^\W\d_]{2}) *[.。](?= *(?:\r?\n)?\Z)")


def is_typographic_only(before: str, after: str) -> bool:
    """Allow a narrow class of prose edits to have no scientific dependencies.

    Preserve internal punctuation, case, word boundaries, line breaks and
    notation. This predicate is never an exemption from guard_change.
    """
    if before == after or not before.strip() or not after.strip():
        return False
    if re.search(r"[\\\x24{}\x60^_<>~=|*#\[\]]", before + after):
        return False

    def typography(text: str) -> str:
        text = _SPACE.sub(" ", text.translate(_QUOTES))
        return _PUNCTUATION_SPACE.sub(r"\1", text)

    left, right = typography(before), typography(after)
    if left == right:
        return True
    # A missing final full stop in plain prose can be restored. Ignore no
    # other mark, especially question marks, ellipses or decimal points.
    if re.search(r"[\d%‰+−×÷/≤≥≠±∑∫∀∃→]|\s-\s", before + after):
        return False
    return _TERMINAL_STOP.sub("", left) == _TERMINAL_STOP.sub("", right)
