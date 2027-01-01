"""Extract explicit condition–measurement pairs from prose and tabular rows."""

from __future__ import annotations

import hashlib
import json
import re

_METRICS = (
    r"speed[- ]?ups?|throughput|latency|run[- ]?time|wall[- ]?clock time|accuracy|"
    r"error(?: rate)?|failure(?: rate)?|precision|recall|loss|cost|memory|bandwidth|"
    r"energy|time reduction|duration|performance|F1|BLEU|FID|RMSE|MSE|AUC|score"
)
_METRIC = re.compile(rf"\b(?:{_METRICS})\b", re.I)
_UNITS = (
    r"\\times\b|[x×](?!\w)|\\?%|(?:requests?|req|ops|samples?|tokens?|items?|images?)/s\b|"
    r"(?:[KMGT]?i?B/s|[KMGT]?i?B|[nuμµm]?s|sec(?:onds?)?|minutes?|hours?|fps|Hz|W|J)\b"
)
_MEASUREMENT = re.compile(
    rf"(?<![\w.])(?P<value>[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:/\d+)?)"
    rf"(?:[\s~$]*(?P<unit>{_UNITS}))?(?!\w|\.\d)", re.I,
)
_PREFIX = r"(?:on|under|with|using|in|for|at|when|if|during|over)"
_CONDITION = re.compile(
    rf"\b{_PREFIX}\s+(?:the\s+)?(?P<label>[\w][\w /+=.<≥≤-]*?)"
    rf"(?=\s*(?:[,;:()]|$)|\s+(?:{_METRICS}|we|our|it|the|a|is|are|was|yields?|gives?|"
    r"achieves?|reports?|shows?|improves?|provides?|reaches?|delivers?|has|takes?|\d+(?:\.\d+)?[x×])\b)",
    re.I,
)
_CHANGE = re.compile(r"\b(?:improves?|increases?|rises?|decreases?|drops?|regresses?|degrades?|wins?|loses?|slows? down)\b", re.I)
_NAMED_LABEL = re.compile(r"\b(?=[\w-]*[A-Z][\w-]*[A-Z])[A-Za-z][\w-]*\b")
_SUBJECT = r"[A-Z][\w-]*(?=\s*[:=]|\s+(?:gives?|achieves?|yields?|shows?|delivers?|reaches?|reports?|\d))"
_HEADER_CONDITION = re.compile(r"\b(?:condition|regime|link|interconnect|network|hardware|device|dataset|platform|setting|scenario|load)\b", re.I)


def _unit(value: str | None) -> str:
    if value in ("x", "X", "×", r"\times"):
        return "x"
    return (value or "").replace(r"\%", "%")


def _binding(label: str, metric: str, value: str, unit: str, node_id: str, quote: str) -> dict[str, str]:
    return {
        "condition": " ".join(label.split()),
        "metric": " ".join(metric.lower().split()),
        "value": value,
        "unit": unit,
        "source_node_id": node_id,
        "quote": quote,
        "quote_sha256": hashlib.sha256(quote.encode()).hexdigest(),
    }


def _prose(clause: str, node_id: str) -> list[dict[str, str]]:
    labels = [m["label"].strip() for m in _CONDITION.finditer(clause)
              if not _METRIC.fullmatch(m["label"].strip())]
    if not labels:
        labels = [m[0] for m in _NAMED_LABEL.finditer(clause) if not _METRIC.fullmatch(m[0])]
    if not labels and (subject := re.match(_SUBJECT, clause)) and not _METRIC.fullmatch(subject[0]):
        labels = [subject[0]]
    if not labels:
        return []
    label = ", ".join(dict.fromkeys(labels))
    metrics = list(_METRIC.finditer(clause))
    values = list(_MEASUREMENT.finditer(clause))
    pairwise = re.split(r"\s+and\s+", label, flags=re.I) if re.search(r"\brespectively\b", clause, re.I) else []
    if len(pairwise) != len(values):
        pairwise = []
    bindings = []
    for index, match in enumerate(values):
        value, raw_unit = match.groups()
        unit = _unit(raw_unit)
        if not unit and (not metrics or any(value in cond.split() for cond in labels)):
            continue
        def distance(m: re.Match[str]) -> tuple[bool, int]:
            start, end = sorted((m.start(), match.start()))
            separate = bool(re.search(r",|\band\b", clause[start:end], re.I))
            return separate, min(abs(m.end() - match.start()), abs(m.start() - match.end()))

        metric = min(metrics, key=distance, default=None)
        name = metric[0] if metric else "ratio" if unit == "x" else "measurement"
        bindings.append(_binding(pairwise[index] if pairwise else label, name, value, unit, node_id, clause))
    if not bindings and (change := _CHANGE.search(clause)):
        name = metrics[0][0] if metrics else "performance"
        bindings.append(_binding(label, name, change[0].lower(), "", node_id, clause))
    return bindings


def extract_regime_bindings(text: str, node_id: str) -> list[dict[str, str]]:
    """Keep row and clause scopes separate, retaining the exact source quotation."""
    result = []
    headers: list[str] = []
    dimension = 0
    for line in re.split(r"\n|\\\\", text):
        line = line.strip()
        if not line:
            continue
        sep = "|" if line.count("|") >= 1 else "&" if "&" in line else ""
        if sep:
            cells = [re.sub(r"\\(?:midrule|toprule|bottomrule|hline)\b", "", v).strip(" $")
                     for v in line.strip("|").split(sep)]
            if all(re.fullmatch(r"[: -]+", cell) for cell in cells):
                continue
            if not headers or not any(_MEASUREMENT.fullmatch(cell) for cell in cells):
                headers = cells
                dimension = next((i for i, cell in enumerate(cells) if _HEADER_CONDITION.search(cell)), 0)
                continue
            if dimension >= len(cells):
                continue
            for i, (cell, header) in enumerate(zip(cells, headers)):
                if i == dimension or not (match := _MEASUREMENT.fullmatch(cell)):
                    continue
                header_unit = re.search(rf"[(\[]({_UNITS})[)\]]", header, re.I)
                unit = _unit(match["unit"] or (header_unit[1] if header_unit else None))
                name = header[:header_unit.start()].strip() if header_unit else header
                result.append(_binding(cells[dimension], name, match["value"], unit, node_id, line))
            continue
        headers = []
        # A comma after an introductory condition belongs to the same clause.
        for clause in re.split(
            rf"(?<=[.?!])\s+|[;]|\b(?:whereas|while|but|versus|vs\.?)\s+|"
            rf"(?:,\s*|\band\s+)(?=(?i:{_PREFIX})\b|{_SUBJECT}|"
            rf"\d+(?:\.\d+)?\s*(?:{_UNITS})\s+(?i:{_PREFIX})\b)",
            line,
        ):
            if cleaned := clause.strip(" ,.!?"):
                result.extend(_prose(cleaned, node_id))
    return result


def bindings_digest(bindings: list[dict[str, str]]) -> str:
    """Hash the multiset of correspondences, independent of node IDs and ordering."""
    pairs = sorted(tuple(item[k] for k in ("condition", "metric", "value", "unit")) for item in bindings)
    return hashlib.sha256(json.dumps(pairs, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
