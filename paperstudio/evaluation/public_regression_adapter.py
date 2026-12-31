"""Run offline product APIs from request-only JSON and preserve their responses.

The build digest is supplied by the caller. Independent verification requires
the corresponding artifact bytes and the emitted trace directory.
"""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import re
from typing import Any

Record = dict[str, Any]
_SCHEMA = "public-regression/1"
_FIELDS = ("status", "reason", "at", "facts")


def _canonical(obj: Any) -> bytes:
    return json.dumps(
        obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def _digest(obj: Any) -> str:
    return hashlib.sha256(_canonical(obj)).hexdigest()


def _distinct(pairs: list[tuple[str, Any]]) -> Record:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def _load(path: str | Path) -> Record:
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=_distinct)
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    _canonical(data)  # Reject non-finite numbers, including overflowed exponents.
    return data


def _write_new(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as handle:
        handle.write(data)


def _metric_request(payload: Record) -> Record:
    """Display absolute measures before relative measures, stable under JSON key sorting."""
    if "metric_order" in payload:
        return payload
    fields = {name for cohort in payload["current"].values() for name in cohort}
    if len(fields) < 2:
        return payload
    relative = re.compile(r"(?:^|[_\s-])(?:pct|percent(?:age)?|ratio|rate|share|fraction)$|%$", re.I)
    order = sorted(fields, key=lambda name: (bool(relative.search(name)), name.casefold(), name))
    return {**payload, "metric_order": order}


def _normalize_metrics(payload: Record, views: Record) -> Record:
    """Check that the requested product views agree without recalculating medians."""
    source = payload.get("source_name", "current")
    requested = payload.get("views")
    if (
        not isinstance(source, str)
        or not isinstance(views, dict)
        or not views
        or (requested is not None and (not isinstance(requested, list) or set(views) != set(requested)))
    ):
        raise ValueError("missing or unexpected metric views")
    observed = {}
    coverage = {}
    fields = {"cohort", "metric", "source", "median", "measurable", "applicable", "total"}
    for view, rows in views.items():
        if not isinstance(rows, list) or not rows:
            raise ValueError("empty or invalid metric view")
        seen = set()
        for row in rows:
            if not isinstance(row, dict) or not fields.issubset(row):
                raise ValueError("invalid metric row")
            key = row["cohort"], row["metric"]
            counts = [row[k] for k in ("measurable", "applicable", "total")]
            median = row["median"]
            if (
                not all(isinstance(k, str) and k for k in key)
                or not all(type(c) is int for c in counts)
                or not 0 <= counts[0] <= counts[1] <= counts[2]
                or (median is None) != (counts[0] == 0)
                or (median is not None and type(median) not in (int, float))
            ):
                raise ValueError("invalid metric values")
            if key in seen or row["source"] != source or observed.setdefault(key, row) != row:
                return {"status": "HOLD", "reason": "INCONSISTENT", "at": source, "facts": views}
            seen.add(key)
        coverage[view] = seen
    if {"summary", "by_discipline", "prompt"} <= coverage.keys():
        if coverage["prompt"] != coverage["summary"] | coverage["by_discipline"]:
            return {"status": "HOLD", "reason": "INCONSISTENT", "at": source, "facts": views}
    return {"status": "PASS", "reason": "CONSISTENT", "at": source, "facts": views}


def _invoke(operation: str, payload: Record) -> tuple[Record, Record]:
    # Import only the requested product. A missing implementation must fail the run.
    if operation == "check_claim":
        from paperstudio.research.science_track import check_claim_against_evidence

        raw = check_claim_against_evidence(**payload)
    elif operation == "compare_edit":
        from paperstudio.guard import compare_edit

        raw = compare_edit(**payload)
    elif operation == "audit_closure":
        from paperstudio.research.five_pass import audit_closure_record

        raw = audit_closure_record(payload)
    elif operation == "render_metrics":
        from paperstudio.corpus.benchmarks import compute_stratified_metrics

        raw = compute_stratified_metrics(**_metric_request(payload))
        return raw, _normalize_metrics(payload, raw)
    elif operation == "open_tex":
        from paperstudio.ingest import open_tex_bundle

        raw = open_tex_bundle(**payload)
    elif operation == "scan_export":
        from paperstudio.release.anonymity import scan_export_bytes

        if set(payload) != {"name", "bytes_b64"}:
            raise ValueError("invalid export request")
        raw = scan_export_bytes(payload["name"], base64.b64decode(payload["bytes_b64"], validate=True))
    else:
        raise ValueError("unsupported operation")

    if (
        not isinstance(raw, dict)
        or raw.get("status") not in ("PASS", "HOLD", "BLOCK")
        or not isinstance(raw.get("reason"), str)
        or not isinstance(raw.get("at"), str)
        or not isinstance(raw.get("facts"), dict)
    ):
        raise ValueError("invalid product response")
    return raw, {field: raw[field] for field in _FIELDS}


def run_public_regression_batch(
    batch_path: str | Path, results_path: str | Path, traces_dir: str | Path, build_sha256: str
) -> Record:
    """Write one new trace per bound request and publish the result last."""
    if (
        not isinstance(build_sha256, str)
        or not re.fullmatch("[0-9a-f]{64}", build_sha256)
        or len(set(build_sha256)) < 2
    ):
        raise ValueError("invalid build digest")
    batch = _load(batch_path)
    if (
        set(batch) != {"schema", "run_id", "requests"}
        or batch["schema"] != _SCHEMA
        or not isinstance(batch["run_id"], str)
        or not re.fullmatch("[0-9a-f]{32}", batch["run_id"])
        or not isinstance(batch["requests"], list)
        or not batch["requests"]
    ):
        raise ValueError("invalid regression batch")
    result = {
        "schema": _SCHEMA,
        "source": "adapter",
        "batch_sha256": _digest(batch),
        "build_sha256": build_sha256,
        "records": [],
    }
    traces: dict[Path, bytes] = {}
    root, output = Path(traces_dir), Path(results_path)
    if root.is_symlink() or root.resolve() == output.resolve():
        raise ValueError("invalid trace directory")
    if output.exists() or output.is_symlink():
        raise FileExistsError("results already exist")
    for row in batch["requests"]:
        if (
            not isinstance(row, dict)
            or set(row) != {"id", "operation", "payload"}
            or not isinstance(row["payload"], dict)
        ):
            raise ValueError("invalid request")
        request = {"operation": row["operation"], "payload": row["payload"]}
        key = _digest({"run_id": batch["run_id"], "request": request})
        if row["id"] != key:
            raise ValueError("request digest mismatch")
        path = root / f"{key}.json"
        if path in traces or path.resolve() == output.resolve():
            raise ValueError("duplicate request or output path")
        if path.is_symlink() or path.exists():
            raise FileExistsError("trace already exists")
        raw, normalized = _invoke(**request)
        trace = _canonical({
            "id": key, "build_sha256": build_sha256, "raw": raw, "normalized": normalized
        })
        traces[path] = trace
        result["records"].append({
            "id": key, **normalized, "trace_sha256": hashlib.sha256(trace).hexdigest()
        })
    for path, data in traces.items():
        _write_new(path, data)
    _write_new(output, _canonical(result))
    return result


def run_venue_cases_adapter(requests_path: str | Path, out_path: str | Path) -> list[Record]:
    """Resolve each query exclusively against the caller's supplied registry."""
    from paperstudio.venue import resolve_venue_against_registry

    data = _load(requests_path)
    if not isinstance(data.get("registry"), list) or not isinstance(data.get("queries"), list):
        raise ValueError("invalid venue batch")
    answers = []
    seen = set()
    for row in data["queries"]:
        if (
            not isinstance(row, dict)
            or set(row) != {"id", "query"}
            or not isinstance(row["id"], str)
            or row["id"] in seen
            or not isinstance(row["query"], dict)
        ):
            raise ValueError("invalid or duplicate venue query")
        seen.add(row["id"])
        raw = resolve_venue_against_registry(row["query"], data["registry"])
        status, key = raw["status"], raw["key"]
        if not (
            (status == "REVIEW" and key is None)
            or (status == "RESOLVED" and isinstance(key, str) and key)
        ):
            raise ValueError("invalid venue response")
        answers.append({"id": row["id"], "status": status, "key": key})
    _write_new(Path(out_path), _canonical(answers))
    return answers
