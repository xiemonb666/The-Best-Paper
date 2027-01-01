"""Private, append-only evidence-to-decision ledger.

A station digest is SHA-256 of its UTF-8 JSON object without the sha256 field.
Sort object keys, use no spaces, emit Unicode literally and reject non-finite
numbers. The first previous_sha256 is the digest of the document excluding
stations and chain_sha256. Each subsequent station commits to the one before
it. The export station digest is the document's chain_sha256. A later receipt
commits to the previous document in previous_chain_sha256. Save the head
independently to detect a wholesale replacement of the local database.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
from typing import Any
from uuid import uuid4

from pydantic import BaseModel

from .models import ModelRun, ProjectState
from .patch.engine import is_comparison
from .patch.export import _check_links
from .providers.base import is_truncated
from .storage._sqlite import BUSY_TIMEOUT_MS, read_snapshot


STATIONS = ("ingest", "request", "response", "selection", "storage", "preview", "export")
_SCHEMA = "paperstudio.trace.v1"
_SHA = re.compile("[0-9a-f]{64}")
_RUN_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.:-]*")
_DIGESTS = ("main_manuscript_sha256", "comparison_sha256", "compile_tree_sha256")
_HEADER = {
    "schema_version", "run_id", "kind", "project_id", "project_version", "project_revision_id",
    "status", "execution_source", "revision", "previous_chain_sha256", "created_at", "verified",
    *_DIGESTS,
}
_RECEIPTS = ("selection", "preview", "export")


def _json_value(value):
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(f"Unsupported trace value: {type(value).__name__}")


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False, default=_json_value).encode("utf-8")


def payload_digest(value: Any) -> str:
    """Digest a JSON payload or Pydantic model for an independently verifiable receipt."""
    return sha256(_canonical(value)).hexdigest()


def _manifest_digest(entries: Iterable[tuple[str, str]]) -> str:
    # Preserve the research/diagnosis packet protocol, including its whitespace.
    return sha256(json.dumps(sorted(entries), ensure_ascii=False).encode("utf-8")).hexdigest()


def trace_digests(state: ProjectState, *, comparison=None, compile_tree=None) -> dict[str, str]:
    """Separate main source, comparison set and exact compiler inputs.

    Source manifests are path/content pairs. The compilation manifest also
    identifies its entrypoint. Resolve IDs to paths so independent imports of
    the same bytes agree. Before materialization the default input is the
    original tree, with no claim that compilation took place.
    """
    files = {f.id: f.path for f in state.files}
    source = [(f.path, f.sha256) for f in state.files]
    main = [(p, h) for p, h in source if not is_comparison(p)]
    references = [(p, h) for p, h in source if is_comparison(p)]
    if isinstance(comparison, Mapping) and all(isinstance(v, bytes) for v in comparison.values()):
        references = [(files.get(k, k), sha256(v).hexdigest()) for k, v in comparison.items()]
        comparison = None
    if compile_tree is not None:
        source = [(files.get(k, k), sha256(v).hexdigest()) for k, v in compile_tree.items()]
    if len({p for p, _ in source}) != len(source):
        raise ValueError("Duplicate compiler input path")
    return {
        "main_manuscript_sha256": _manifest_digest(main),
        "comparison_sha256": _manifest_digest(references) if comparison is None else payload_digest(comparison),
        "compile_tree_sha256": payload_digest({"entrypoint": state.project.entrypoint, "files": sorted(source)}),
    }


def _run_id(value: str) -> str:
    if not isinstance(value, str) or not _RUN_ID.fullmatch(value) or ".." in value:
        raise ValueError("Invalid trace run_id")
    return value


def _seal(header: dict, records: dict[str, tuple[str, dict]]) -> dict:
    previous = payload_digest(header)
    stations = []
    for index, name in enumerate(STATIONS, start=1):
        status, payload = records[name]
        station = {
            "index": index, "station": name, "run_id": header["run_id"], "status": status,
            "payload": payload, "payload_sha256": payload_digest(payload), "previous_sha256": previous,
        }
        previous = station["sha256"] = payload_digest(station)
        stations.append(station)
    return {**header, "stations": stations, "chain_sha256": previous}


def verify_trace(trace: dict, *, expected_chain_sha256: str | None = None) -> bool:
    """Verify the complete, ordered, single-run chain, optionally against a pinned head."""
    try:
        if not isinstance(trace, dict) or set(trace) != _HEADER | {"stations", "chain_sha256"}:
            return False
        if trace["schema_version"] != _SCHEMA or trace["verified"] is not True:
            return False
        if expected_chain_sha256 is not None and expected_chain_sha256 != trace["chain_sha256"]:
            return False
        if not all(_SHA.fullmatch(trace[k]) for k in _DIGESTS):
            return False
        if type(trace["revision"]) is not int or trace["revision"] < 1:
            return False
        parent = trace["previous_chain_sha256"]
        if trace["revision"] == 1 and parent is not None:
            return False
        if trace["revision"] > 1 and not _SHA.fullmatch(parent):
            return False
        if not isinstance(trace["stations"], list) or len(trace["stations"]) != len(STATIONS):
            return False
        run_id = _run_id(trace["run_id"])
        previous = payload_digest({k: trace[k] for k in _HEADER})
        for i, (name, record) in enumerate(zip(STATIONS, trace["stations"]), start=1):
            if (not isinstance(record, dict) or record["station"] != name or record["run_id"] != run_id
                    or type(record["index"]) is not int or record["index"] != i
                    or not isinstance(record["status"], str) or not record["status"]
                    or not isinstance(record["payload"], dict) or record["previous_sha256"] != previous
                    or record["payload_sha256"] != payload_digest(record["payload"])):
                return False
            previous = payload_digest({k: v for k, v in record.items() if k != "sha256"})
            if previous != record["sha256"]:
                return False
        return previous == trace["chain_sha256"]
    except (TypeError, KeyError, ValueError, RecursionError, OverflowError):
        return False


def trace_probe(trace: dict, *, expected_chain_sha256: str | None = None) -> dict:
    """Small JSON-safe verification report for an exported private trace."""
    ok = verify_trace(trace, expected_chain_sha256=expected_chain_sha256)
    if not ok:
        return {"ok": False, "verified": False, "error": "invalid_trace_chain"}
    return {"ok": True, "verified": True, "run_id": trace["run_id"], "stations": list(STATIONS),
            "station_count": len(STATIONS), "chain_sha256": trace["chain_sha256"],
            **{key: trace[key] for key in _DIGESTS}}


def _pick(obj, keys):
    data = obj if isinstance(obj, Mapping) else vars(obj)
    return {k: data[k] for k in keys if k in data}


def _anchor(anchor):
    return _pick(anchor, ("source_file_id", "source_sha256", "node_id", "occurrence_id",
                          "byte_start", "byte_end", "line_start", "line_end", "original_span_sha256"))


def _ingest(state, storage):
    details = {
        "entrypoint": state.project.entrypoint, "format": state.project.format,
        "project_version": state.project.version, "project_revision_id": state.project_revision_id,
        "files": [{**_pick(f, ("id", "path", "sha256", "size_bytes")),
                   "scope": "comparison" if is_comparison(f.path) else "main"} for f in state.files],
        "nodes": [{"node_id": n.id, "type": n.type, "anchor": _anchor(n.anchor)} for n in state.nodes],
    }
    if isinstance(storage, Mapping) and isinstance(storage.get("evidence_units"), list):
        details["evidence_units"] = [
            _pick(unit, ("unit_id", "kind", "source_file_id", "node_id", "source_sha256", "char_start",
                         "char_end", "occurrence", "quote_sha256", "active_scope"))
            for unit in storage["evidence_units"] if isinstance(unit, Mapping)
        ]
    return details


def _decisions(state):
    # Keep structural links and digests. Raw edits, prompt strings, author
    # notes, compiler logs and local output paths stay out of this API.
    claims = [{"claim_id": c.id, "verified": c.verified, "evidence_source": c.evidence_source,
               "text_sha256": sha256(c.text.encode()).hexdigest(),
               "anchors": [_anchor(a) for a in c.anchors]} for c in state.claims]
    proposals = []
    for p in state.proposals:
        ops = p.custom_ops if p.status == "custom" else p.suggested_ops
        proposals.append({
            "proposal_id": p.id, **_pick(p, ("status", "author_decision", "verification_status",
                                            "guard_status", "change_class", "claim_ids")),
            "anchors": [_anchor(a) for a in p.source_anchors],
            "operations": [{**_pick(op, ("op", "op_id", "rationale_id", "claim_ids")),
                            "anchor": _anchor(op.anchor), "operation_sha256": payload_digest(op)}
                           for op in ops],
        })
    return {"claims": claims, "proposals": proposals, "proposal_ids": [p.id for p in state.proposals],
            "claim_ids": [c.id for c in state.claims]}


def _selection(state, value):
    data = {**_receipt(value), **_decisions(state)}
    if isinstance(value, Mapping):
        for key in ("verified_findings", "research_candidate_zone"):
            if isinstance(value.get(key), list):
                data[key] = [
                    {**_pick(item, ("unit_id", "role", "quote_sha256", "provenance", "verification_state")),
                     "finding_sha256": payload_digest(item)}
                    for item in value[key] if isinstance(item, Mapping)
                ]
    return data


def _receipt(value) -> dict:
    if value is None:
        return {}
    data = value.model_dump(mode="json") if isinstance(value, BaseModel) else value
    result = {"artifact_sha256": payload_digest(data)}
    if isinstance(data, Mapping):
        result.update(_pick(data, (
            "mode", "action", "status", "execution_status", "execution_source", "success",
            "candidate_hash", "export_mode", "export_kind", "compiler_status", "compiled_pdf_sha256",
            "revised_pdf_sha256", "rendered_input_sha256", "rendered_proposal_ids", "selected_ids",
            "proposal_ids", "selected_candidate_ids", "truncation_occurred", "coverage_status",
        )))
        for key in ("submitted_units", "evaluated_units", "uncovered_units", "verified_findings",
                    "research_candidate_zone", "rejected_pool", "candidates"):
            if isinstance(data.get(key), list):
                result[key + "_count"] = len(data[key])
        if isinstance(data.get("validation"), dict):
            result["validation_status"] = data["validation"].get("status")
    return result


def _activity(state, value, digests):
    receipt = {**_receipt(value), **digests, "project_version": state.project.version,
               "project_revision_id": state.project_revision_id}
    status = "failed" if receipt.get("success") is False else receipt.get("status") or "recorded"
    return status, receipt


def _model_evidence(runs):
    requests, responses = [], []
    seen = set()
    for run in runs:
        request = _pick(run, ("id", "evaluation_run_id", "input_sha256", "task", "tier", "provider",
                              "model", "prompt_version", "bypass_cache", "consent"))
        if not request.get("id") or request["id"] in seen:
            raise ValueError("Expected distinct gateway attempt IDs")
        seen.add(request["id"])
        requests.append(request)
        responses.append(_pick(run, ("id", "evaluation_run_id", "task", "status", "output_sha256",
                                     "finish_reason", "returned_model", "cache_source_run_id", "usage", "error")))
    return requests, responses


def _initial(state, run_id, kind, digests, *, model_runs=(), status="complete", execution_source=None,
             request=None, response=None, selection=None, storage=None, preview=None, export=None):
    requests, responses = _model_evidence(model_runs)
    outcomes = {r.get("status") for r in responses}
    response_receipt, storage_receipt = _receipt(response), _receipt(storage)
    if (status == "incomplete_truncated" or any(is_truncated(r.get("finish_reason"), r.get("error")) for r in responses)
            or response_receipt.get("truncation_occurred") or storage_receipt.get("truncation_occurred")):
        status = "incomplete_truncated"
        if requests:
            execution_source = "partial_incomplete"
        # Keep artifact hashes intact even if an older producer omitted or contradicted the ledger.
        for receipt in (response_receipt, storage_receipt):
            receipt["truncation_occurred"] = True
            if "execution_status" in receipt:
                receipt["execution_status"] = status
            if "status" in receipt:
                receipt["status"] = status
            if requests and "execution_source" in receipt:
                receipt["execution_source"] = execution_source
    if not execution_source:
        if not requests or all(r.get("tier") == "LOCAL_OFFLINE" for r in requests):
            execution_source = "offline_rules_only"
        elif outcomes - {"success", "cached"} or status == "incomplete_truncated":
            execution_source = "partial_incomplete"
        elif "cached" in outcomes:
            execution_source = "mixed_live_and_cache" if "success" in outcomes else "cached_response"
        else:
            execution_source = "live_model_call"
    header = {
        "schema_version": _SCHEMA, "run_id": _run_id(run_id), "kind": kind,
        "project_id": state.project.id, "project_version": state.project.version,
        "project_revision_id": state.project_revision_id, "status": status, "execution_source": execution_source,
        "revision": 1, "previous_chain_sha256": None, "created_at": datetime.now(timezone.utc).isoformat(),
        **digests, "verified": True,
    }
    evaluation = "recorded" if requests else "not_dispatched"
    records = {
        "ingest": ("recorded", _ingest(state, storage)),
        "request": (evaluation, {**_receipt(request), "model_runs": requests}),
        "response": (status if requests else evaluation, {**response_receipt, "model_runs": responses}),
        "selection": ("recorded", _selection(state, selection)),
        "storage": ("recorded", {**storage_receipt, "project_revision_id": state.project_revision_id,
                                 "project_version": state.project.version}),
        "preview": _activity(state, preview, digests) if preview is not None else ("not_requested", {}),
        "export": _activity(state, export, digests) if export is not None else ("not_requested", {}),
    }
    return _seal(header, records)


def _path(project_dir: str | Path) -> Path:
    path = Path(project_dir).absolute() / "trace.sqlite3"
    for suffix in ("", "-journal", "-wal", "-shm"):
        _check_links(Path(f"{path}{suffix}"))
    return path


@contextmanager
def _writer(project_dir):
    # Share no mutable latest pointer and never use a caller's run_id as a
    # path. BEGIN IMMEDIATE serializes head lookup and append across processes.
    path = _path(project_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=BUSY_TIMEOUT_MS / 1000)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS traces(
            seq INTEGER PRIMARY KEY, run_id TEXT NOT NULL, revision INTEGER NOT NULL,
            project_id TEXT NOT NULL, main_sha TEXT NOT NULL, comparison_sha TEXT NOT NULL,
            chain_sha TEXT NOT NULL UNIQUE, document BLOB NOT NULL, UNIQUE(run_id, revision))""")
        for operation in ("UPDATE", "DELETE"):
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS no_{operation}
                           BEFORE {operation} ON traces BEGIN
                           SELECT RAISE(ABORT, 'Trace revisions are immutable'); END""")
        yield db


def _append(db, trace):
    encoded = _canonical(trace)
    # Return a detached value. Subsequent mutation of a ProjectState or a
    # provider usage dictionary cannot change a previously returned receipt.
    document = json.loads(encoded)
    if not verify_trace(document):
        raise ValueError("Cannot store an invalid trace")
    try:
        db.execute("""INSERT INTO traces
            (run_id, revision, project_id, main_sha, comparison_sha, chain_sha, document)
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
                   (document["run_id"], document["revision"], document["project_id"],
                    document["main_manuscript_sha256"], document["comparison_sha256"],
                    document["chain_sha256"], encoded))
    except sqlite3.IntegrityError as exc:
        raise ValueError("Trace run or revision already exists") from exc
    return document


def _load(db, run_id=None, *, revision=None, scope=None):
    conditions, values = [], []
    if run_id is not None:
        conditions.append("run_id = ?")
        values.append(_run_id(run_id))
    if revision is not None:
        conditions.append("revision = ?")
        values.append(revision)
    if scope is not None:
        conditions.append("project_id = ? AND main_sha = ? AND comparison_sha = ?")
        values.extend(scope)
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    row = db.execute("SELECT * FROM traces" + where + " ORDER BY seq DESC LIMIT 1", values).fetchone()
    if row is None:
        raise FileNotFoundError("Trace run not found")
    document = json.loads(row["document"])
    if (not verify_trace(document, expected_chain_sha256=row["chain_sha"])
            or document["run_id"] != row["run_id"] or document["revision"] != row["revision"]
            or document["project_id"] != row["project_id"] or document["main_manuscript_sha256"] != row["main_sha"]
            or document["comparison_sha256"] != row["comparison_sha"]
            or _canonical(document) != row["document"]):
        raise ValueError("Invalid stored trace")
    if row["revision"] > 1:
        previous = db.execute("SELECT chain_sha FROM traces WHERE run_id = ? AND revision = ?",
                              (row["run_id"], row["revision"] - 1)).fetchone()
        if previous is None or previous[0] != document["previous_chain_sha256"]:
            raise ValueError("Missing or invalid preceding trace revision")
    return document


def read_trace(project_dir: str | Path, run_id: str | None = None, *, revision: int | None = None) -> dict:
    """Read the latest committed trace or an immutable historical revision."""
    if run_id is not None:
        _run_id(run_id)
    if revision is not None and (run_id is None or type(revision) is not int or revision < 1):
        raise ValueError("A positive trace revision requires a run_id")
    path = _path(project_dir)
    if not path.is_file():
        raise FileNotFoundError("Trace run not found")
    try:
        return read_snapshot(path, lambda db: _load(db, run_id, revision=revision))
    except sqlite3.DatabaseError as exc:
        raise ValueError("Invalid trace store") from exc


def record_trace(
    project_dir: str | Path, state: ProjectState, *, run_id: str, kind: str,
    model_runs: Iterable[ModelRun | dict] = (), status: str = "complete",
    execution_source: str | None = None, request=None, response=None, selection=None,
    storage=None, preview=None, export=None, comparison=None, compile_tree=None,
) -> dict:
    """Commit one run. Pass only gateway attempts issued by this invocation."""
    digests = trace_digests(state, comparison=comparison, compile_tree=compile_tree)
    trace = _initial(state, run_id, kind, digests, model_runs=model_runs, status=status,
                     execution_source=execution_source, request=request, response=response,
                     selection=selection, storage=storage, preview=preview, export=export)
    with _writer(project_dir) as db:
        return _append(db, trace)


def record_activity(
    project_dir: str | Path, state: ProjectState, *, station: str, payload: Any,
    run_id: str | None = None, compile_tree=None, comparison=None,
) -> dict:
    """Append a receipt, binding it only to a run of the same source snapshot.

    Without an explicit run, choose the latest matching source or start a
    standalone activity. A preview never implies approval or successful export.
    """
    if station not in _RECEIPTS or payload is None:
        raise ValueError("Expected a selection, preview or export receipt")
    digests = trace_digests(state, comparison=comparison, compile_tree=compile_tree)
    scope = (state.project.id, digests["main_manuscript_sha256"], digests["comparison_sha256"])
    with _writer(project_dir) as db:
        try:
            prior = _load(db, run_id, scope=scope if run_id is None else None)
        except FileNotFoundError:
            if run_id is not None:
                raise
            return _append(db, _initial(state, uuid4().hex, station, digests, **{station: payload}))
        if (prior["project_id"], prior["main_manuscript_sha256"], prior["comparison_sha256"]) != scope:
            raise ValueError("Trace belongs to another project or manuscript snapshot")
        if compile_tree is None and station == "selection":
            digests["compile_tree_sha256"] = prior["compile_tree_sha256"]
        records = {r["station"]: (r["status"], r["payload"]) for r in prior["stations"]}
        status, receipt = _activity(state, payload, digests)
        selection = {**records["selection"][1], **_decisions(state)}
        if station == "selection":
            selection["decision"] = receipt
        else:
            if station == "preview":
                old = records[station][1]
                if (receipt.get("revised_pdf_sha256") is None and old.get("revised_pdf_sha256")
                        and old.get("compile_tree_sha256") == receipt["compile_tree_sha256"]
                        and old.get("mode") == receipt.get("mode")):
                    receipt.update(_pick(old, ("rendered_proposal_ids", "rendered_input_sha256", "revised_pdf_sha256")))
                # Polling the same text view or reusing an unchanged PDF
                # produces no new evidence and needs no new database row.
                if (status, receipt) == records[station] and selection == records["selection"][1]:
                    return prior
            records[station] = (status, receipt)
        records["selection"] = ("recorded", selection)
        records["storage"][1].update(project_version=state.project.version,
                                     project_revision_id=state.project_revision_id)
        header = {key: prior[key] for key in _HEADER}
        header.update(**digests, project_version=state.project.version, project_revision_id=state.project_revision_id,
                      previous_chain_sha256=prior["chain_sha256"], revision=prior["revision"] + 1,
                      created_at=datetime.now(timezone.utc).isoformat())
        return _append(db, _seal(header, records))
