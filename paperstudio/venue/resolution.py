"""Exact selection of one venue, year, track, article type and phase."""

from __future__ import annotations

import re
import unicodedata


_QUALIFIERS = ("year", "track", "article_type", "phase")
_FIELDS = ("key", "venue", *_QUALIFIERS)


def _canonical(value: str) -> str:
    return re.sub(
        r"[\s_-]+", " ", unicodedata.normalize("NFKC", value).casefold()
    ).strip()


def _value(field: str, value: object) -> str:
    if field == "year":
        if isinstance(value, int):
            return str(value) if 1000 <= value <= 9999 else ""
        if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{3}", value.strip()):
            return value.strip()
        return ""
    if not isinstance(value, str) or not value.strip():
        return ""
    # Registry keys are opaque identifiers, not natural-language labels.
    return value if field == "key" else _canonical(value)


def _split_name(name: str, venues: set[str]) -> tuple[str, str]:
    """Prefer the longest registered name, even if a shorter one has plausible qualifiers."""
    for venue in sorted(venues, key=len, reverse=True):
        if name == venue:
            return venue, ""
        if name.startswith(venue + " "):
            return venue, name[len(venue) + 1 :]
        if name.startswith(venue) and re.match(r"[0-9]{4}(?: |$)", name[len(venue) :]):
            return venue, name[len(venue) :]
    return "", ""


def _matches_suffix(suffix: str, values: tuple[str, ...]) -> bool:
    """Consume whole field values once each, in any order, including multiword labels."""
    if not suffix:
        return True
    for i, value in enumerate(values):
        if suffix == value:
            return True
        if suffix.startswith(value + " ") and _matches_suffix(
            suffix[len(value) + 1 :], values[:i] + values[i + 1 :]
        ):
            return True
    return False


def resolve_venue_against_registry(query: dict, registry: list[dict]) -> dict:
    """Resolve a name or key only when all explicit and embedded constraints agree.

    An omitted field is unconstrained. Neither row order, recency, nor an apparent
    match on the key can break a tie or override a contradictory qualifier.
    """
    review = {"status": "REVIEW", "key": None}
    if not isinstance(query, dict) or not isinstance(registry, list):
        return review
    if query.keys() - {*_FIELDS, "name"}:
        return review
    constraints = {k: _value(k, v) for k, v in query.items() if v is not None}
    if not constraints.keys() & {"key", "name", "venue"} or not all(
        constraints.values()
    ):
        return review

    rows = []
    keys = set()
    for raw in registry:
        if not isinstance(raw, dict):
            return review
        row = {k: _value(k, raw.get(k)) for k in _FIELDS}
        if not all(row.values()) or row["key"] in keys:
            return review
        keys.add(row["key"])
        rows.append(row)

    suffix = ""
    if "name" in constraints:
        venue, suffix = _split_name(
            constraints.pop("name"), {row["venue"] for row in rows}
        )
        if not venue or constraints.get("venue", venue) != venue:
            return review
        constraints["venue"] = venue

    matches = [
        row["key"]
        for row in rows
        if all(row[k] == v for k, v in constraints.items())
        and _matches_suffix(suffix, tuple(row[k] for k in _QUALIFIERS))
    ]
    return {"status": "RESOLVED", "key": matches[0]} if len(matches) == 1 else review
