"""v8.0 Work/Edition provenance, 5-layer Deep Craft Dossiers, and Anonymized Transferable Operators.

Separates:
- `work_id` (the intellectual work, e.g., ResNet)
- `edition_id` + `pdf_sha256` (exact PDF version: arXiv vs. CVF conference vs. Nature journal)
- 5 epistemic layers (`observed`, `scientifically_established`, `hypothesized`, `editorial_interpretation`, `transferable_operators`)
- Runtime retrieval strictly by diagnosed reader obstacle (anonymized by default for drafting LLMs
  to prevent prestige-driven style imitation; full edition provenance retained for authors & auditors).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent / "data"
WORK_EDITIONS_PATH = DATA_DIR / "work_editions.json"
DOSSIERS_V8_PATH = DATA_DIR / "deep_craft_dossiers_v8.json"
OPERATORS_V8_PATH = DATA_DIR / "transferable_operators_v8.json"

_TOK_RE = re.compile(r"[a-z0-9_]{3,}")


def load_work_editions() -> dict[str, Any]:
    if not WORK_EDITIONS_PATH.is_file():
        return {"schema_version": "8.0", "works": {}}
    return json.loads(WORK_EDITIONS_PATH.read_text(encoding="utf-8"))


def load_deep_craft_dossiers() -> list[dict[str, Any]]:
    if not DOSSIERS_V8_PATH.is_file():
        return []
    data = json.loads(DOSSIERS_V8_PATH.read_text(encoding="utf-8"))
    return list(data.get("dossiers", [])) if isinstance(data, dict) else list(data)


def load_transferable_operators() -> list[dict[str, Any]]:
    if not OPERATORS_V8_PATH.is_file():
        return []
    data = json.loads(OPERATORS_V8_PATH.read_text(encoding="utf-8"))
    return list(data.get("operators", [])) if isinstance(data, dict) else list(data)


def verify_edition_binding(work_id: str, edition_sha256: str) -> tuple[bool, str]:
    """Reject evidence citations whose PDF SHA-256 does not match the registered edition."""
    reg = load_work_editions()
    work = (reg.get("works") or {}).get(work_id)
    if not work:
        return False, f"Unknown work_id: {work_id}"
    for ed in work.get("editions", []):
        if ed.get("pdf_sha256") == edition_sha256:
            return True, ed.get("edition_id", "")
    known = [f"{e.get('edition_id')}({str(e.get('pdf_sha256',''))[:8]})" for e in work.get("editions", [])]
    return False, f"Edition hash mismatch for {work_id}: got {edition_sha256[:8]}, registered {known}"


def retrieve_anonymized_operators(
    *,
    reader_obstacles: list[str] | None = None,
    query_text: str = "",
    paper_type: str = "",
    max_operators: int | None = None,
    limit: int | None = None,
    min_score: float = 0.15,
    include_provenance: bool = False,
) -> list[dict[str, Any]]:
    """Retrieve obstacle-matched operational recipes; permits returning 0 hits if none fit cleanly.

    By default strips famous-paper titles, author names, and signature phrasing (`include_provenance=False`)
    so the drafting LLM adapts the underlying scientific reasoning operation rather than imitating prestige style.
    """
    ops = load_transferable_operators()
    if not ops:
        return []
    q_tokens = set(_TOK_RE.findall((" ".join(reader_obstacles or []) + " " + query_text + " " + paper_type).lower()))
    if not q_tokens:
        return []

    scored: list[tuple[float, dict[str, Any]]] = []
    for op in ops:
        if op.get("transfer_validation_status") == "rejected":
            continue
        haystack = " ".join([
            str(op.get("name", "")),
            " ".join(op.get("reader_obstacle", []) or []),
            " ".join(op.get("preconditions", []) or []),
            " ".join(op.get("bottleneck_tags", []) or []),
            " ".join(op.get("paper_types", []) or []),
        ]).lower()
        op_tokens = set(_TOK_RE.findall(haystack))
        if not op_tokens:
            continue
        overlap = len(q_tokens & op_tokens)
        score = overlap / max(1.0, (len(q_tokens) ** 0.5) * (len(op_tokens) ** 0.5))
        if score >= min_score:
            scored.append((round(score, 4), op))

    scored.sort(key=lambda x: (-x[0], x[1].get("operator_id", "")))
    cap = max_operators if max_operators is not None else limit
    if cap is not None:
        scored = scored[:cap]

    out: list[dict[str, Any]] = []
    for sc, op in scored:
        rec: dict[str, Any] = {
            "operator_id": op.get("operator_id"),
            "name": op.get("name"),
            "match_score": sc,
            "reader_obstacle": op.get("reader_obstacle", []),
            "preconditions": op.get("preconditions", []),
            "editorial_action": op.get("editorial_action", []),
            "forbidden_inferences": op.get("forbidden_inferences", []),
            "failure_conditions": op.get("failure_conditions", []),
            "reader_test": op.get("reader_test", []),
        }
        if include_provenance:
            rec["source_editions"] = op.get("source_editions", [])
            rec["source_works"] = op.get("source_works", [])
        out.append(rec)
    return out
