"""Replayable evidence dependencies for document observations and their consumers.

Sources are replaced as whole JSON values. None withdraws a source. Derived
nodes either have a deterministic operation or expose a recorded result bound
to its original inputs. The latter freezes until those exact inputs return or
a fresh extraction supplies a new graph. Never execute code from a receipt.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
from graphlib import TopologicalSorter
from hashlib import sha256
import json
from statistics import mean

from .models import DocumentGraph

_UNARY = {"field", "word_count", "acceptance_rule"}
_OPS = _UNARY | {"loss", "recorded", "collect", "count", "sum", "mean",
                 "page_text", "document_text", "role_counts", "merge_counts"}


def _canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _digest(value):
    return sha256(_canonical(value).encode("utf-8")).hexdigest()


def _derive(spec, values):
    op = spec["op"]
    if op == "recorded":
        return spec["value"]
    if op == "collect":
        return values
    if op == "count":
        return len(values)
    if op == "field":
        value, = values
        return value[spec["field"]]
    if op in {"sum", "mean"}:
        if not all(type(v) in (int, float) for v in values):
            raise TypeError("numeric observations required")
        return sum(values) if op == "sum" else mean(values)
    if op == "page_text":
        return "\n".join(obj["normalized_text"] if obj.get("folio_recovery") else obj["raw_text"]
                         for obj in values)
    if op == "document_text":
        return "\n".join(values)
    if op == "word_count":
        text, = values
        if not isinstance(text, str):
            raise TypeError("text required")
        return len(text.split())
    if op == "acceptance_rule":
        from .semantics import read_rule
        return read_rule(values[0])
    if op == "loss":
        from .objectives import evaluate_objective
        from .semantics import ParseError, failure, read_objective
        text, pairs = values
        objective, receipt = read_objective(text, columns=spec.get("columns", ("input", "label")))
        if objective is not None:
            try:
                receipt.update(evaluate_objective(objective, pairs))
            except ParseError as exc:
                return dict(failure(text, 0, len(text), exc), ast=receipt["ast"])
        return receipt
    if op == "role_counts":
        return dict(Counter(obj["role"] for obj in values))
    if op == "merge_counts":
        total = Counter()
        for counts in values:
            total.update(counts)
        return dict(total)
    raise AssertionError(f"Missing implementation for {op!r}")


def _evaluate(sources, specs, previous=None):
    keys = set(sources) | set(specs)
    if set(sources) & set(specs) or any(not isinstance(k, str) or not k for k in keys):
        raise ValueError("Evidence IDs must be distinct nonempty strings")
    edges = {key: [] for key in sorted(sources)}
    for key, spec in sorted(specs.items()):
        deps = spec["depends_on"]
        if not isinstance(deps, list) or set(deps) - keys or len(set(deps)) != len(deps):
            raise ValueError(f"Invalid dependencies for {key!r}")
        op = spec["op"]
        if (op not in _OPS or (op in _UNARY and len(deps) != 1)
                or (op == "loss" and len(deps) != 2)
                or (op == "field" and "field" not in spec)
                or (op == "recorded" and "value" not in spec)):
            raise ValueError(f"Invalid operation for {key!r}")
        edges[key] = deps
    nodes = {}
    for key in TopologicalSorter(edges).static_order():
        deps = edges[key]
        parents = [nodes[k] for k in deps]
        basis = [p["digest"] for p in parents]
        if previous and key in specs and basis == previous[key]["input_digests"]:
            # This branch is independent of all edits. Do not rerun its verifier.
            nodes[key] = previous[key]
            continue
        blocked = [k for k in deps if nodes[k]["status"] != "CURRENT"]
        status, reason, value, diagnostic = "CURRENT", None, None, None
        if key in sources:
            value = sources[key]
            if value is None:
                status, reason = "INVALIDATED", "withdrawn"
            elif isinstance(value, dict) and value.get("status") in (
                "EXTRACTION_FAILED", "EVIDENCE_CONFLICT", "INVALIDATED", "FROZEN", "STALE",
            ):
                status, reason = "INVALIDATED", value["status"]
        else:
            spec = specs[key]
            if spec["op"] == "recorded":
                spec.setdefault("basis", basis)
            if blocked:
                status, reason = "FROZEN", "upstream_unavailable"
            elif spec["op"] == "recorded" and spec["basis"] != basis:
                status, reason = "FROZEN", "requires_fresh_verification"
                blocked = [k for k, old, new in zip(deps, spec["basis"], basis) if old != new]
            else:
                try:
                    value = _derive(spec, [p["value"] for p in parents])
                    if spec["op"] in {"acceptance_rule", "loss"} and value["status"] != "MEASURED":
                        diagnostic, value = value, None
                        status, reason = "FROZEN", diagnostic["reason"]
                except (KeyError, TypeError, IndexError, ArithmeticError, ValueError):
                    status, reason = "FROZEN", "incompatible_input"
        node = dict(id=key, status=status, value=value, depends_on=deps, input_digests=basis,
                    blocked_by=blocked, reason=reason, op="source" if key in sources else specs[key]["op"])
        if diagnostic:
            node["diagnostic"] = diagnostic
        node["digest"] = _digest(node)
        nodes[key] = node
    return nodes


def build_evidence_graph(graph: DocumentGraph, *, sources=None, derived=None) -> dict:
    """Snapshot PDF objects, TeX matches, measurements and optional extra consumers.

    A derived entry has e.g. {"op": "sum", "depends_on": ["a", "b"]}.
    Use "recorded" with a "value" for results requiring an external verifier.
    Use "field" with a "field" key to select a field from one upstream record.
    "acceptance_rule" accepts one complete prompt. "loss" accepts an objective
    string and a sequence of input/target pairs. Both return execution receipts.
    Page text follows retained object order. Word counts use whitespace tokens.
    """
    inputs, specs = {}, {}

    def add(key, value, deps=None, op="recorded"):
        if key in inputs or key in specs:
            raise ValueError(f"Duplicate evidence ID {key!r}")
        if deps is None:
            inputs[key] = value
        else:
            specs[key] = dict(op=op, depends_on=deps)
            if op == "recorded":
                specs[key]["value"] = value

    by_page = defaultdict(list)
    all_objects = defaultdict(list)
    body_reviews, math_reviews, panel_reviews = defaultdict(list), defaultdict(list), defaultdict(list)
    for row in graph.pending_review:
        key = row["review_id"]
        add(key, row)
        if "body_text" in row["frozen_fields"]:
            body_reviews[row["page"]].append(key)
        if "spatial_math" in row["frozen_fields"]:
            math_reviews[row["page"], row["provenance"].get("math_region_index")].append(key)
        if "panels" in row["frozen_fields"]:
            panel_reviews[row["page"], row["provenance"].get("panel_index")].append(key)
    readings = {}
    for obj in (*graph.objects, *graph.discards):
        all_objects[obj.page].append(obj.object_id)
        value = obj.model_dump(mode="json", include={
            "object_id", "page", "bbox", "role", "raw_text", "review_reason", "conflict_evidence",
            "formula_tree", "table_topology", "reason", "quarantine", "normalized_text", "norm_ops_inverse_map",
        })
        if obj.metadata.get("inference_frozen") or obj.metadata.get("data_only"):
            value.update(status="INVALIDATED", data_only=bool(obj.metadata.get("data_only")))
        add(obj.object_id, value)
        readings[obj.object_id] = obj.object_id
        if recovery := obj.metadata.get("folio_recovery"):
            value["folio_recovery"] = recovery
            key = readings[obj.object_id] = f"folio:{obj.object_id}"
            add(key, value, [obj.object_id, recovery["folio_anchor"]["object_id"]])
    for obj in graph.objects:
        if not obj.metadata.get("data_only"):
            by_page[obj.page].append(readings[obj.object_id])
    pages = sorted(set(all_objects) | {p["page"] for p in graph.pages})
    for number in pages:
        deps = by_page[number] + body_reviews[number]
        add(f"page:{number}:text", None, deps, "page_text")
        add(f"page:{number}:roles", None, deps, "role_counts")
    add("document:text", None, [f"page:{p}:text" for p in pages], "document_text")
    add("document:word_count", None, ["document:text"], "word_count")
    add("document:roles", None, [f"page:{p}:roles" for p in pages], "merge_counts")
    if "body_text" in graph.metadata:
        # This extraction additionally uses section boundaries and word joins.
        add("document:body_text", graph.metadata["body_text"], [f"page:{p}:text" for p in pages])
    audits = []
    for page in graph.pages:
        if "audit" in page:
            audits.append(f"page:{page['page']}:audit")
            add(audits[-1], page["audit"], all_objects[page["page"]])
        for index, region in enumerate(page.get("math_regions", [])):
            add(f"page:{page['page']}:math:{index}", region,
                (region.get("object_ids") or all_objects[page["page"]]) + math_reviews[page["page"], index])
        if "panels" in page:
            number = page["page"]
            panels = []
            for index, panel in enumerate(page["panels"] or []):
                key = f"page:{number}:panel:{index}"
                add(key, panel, panel_reviews[number, index])
                panels.append(key)
            add(f"page:{number}:panels", None, panels + panel_reviews[number, None], "collect")
    if audits and "page_audit" in graph.metadata:
        add("document:audit", graph.metadata["page_audit"], audits)

    alignment = []
    for name, digest in sorted(graph.source_evidence.get("file_hashes", {}).items()):
        add(f"file:{name}", digest)
        alignment.append(f"file:{name}")
    macros = graph.source_evidence.get("macro_definitions", [])
    for match in graph.source_evidence.get("matches", []):
        oid = match["object_id"]
        add(f"source:{oid}", match)
        deps = [f"source:{oid}", *(readings[o] for o in match.get("object_ids") or [oid])]
        for span in match.get("source_spans") or [match]:
            origins = [span, *(macros[index] for index in span.get("macro_definitions", []))]
            for origin in origins:
                file_id = f"file:{origin.get('file')}"
                if file_id in inputs:
                    deps.append(file_id)
        add(f"alignment:{oid}", match["status"], list(dict.fromkeys(deps)))
        alignment.append(f"alignment:{oid}")
    all_ids = [key for p in pages for key in all_objects[p]]
    for name, measurement in graph.measurements.items():
        deps = [a.object_id for a in measurement.anchors if a.object_id]
        if name == "source_alignment":
            deps = [*alignment, *all_ids, *(r["review_id"] for r in graph.pending_review)]
        add(f"measurement:{name}", measurement.model_dump(mode="json"),
            list(dict.fromkeys(deps or all_ids)))
    for name, value in (sources or {}).items():
        add(name, value)
    for name, spec in (derived or {}).items():
        if name in inputs or name in specs:
            raise ValueError(f"Duplicate evidence ID {name!r}")
        specs[name] = spec

    # A JSON round trip detaches caller-owned containers and normalizes tuples.
    inputs, specs = json.loads(_canonical([inputs, specs]))
    snapshot = dict(artifact_sha256=graph.identity.artifact_sha256, specs=specs,
                    nodes=_evaluate(inputs, specs), receipts={})
    snapshot["digest"] = _digest(snapshot)
    return snapshot


def recompute_evidence(snapshot: dict, updates: dict) -> dict:
    """Create a new snapshot, archiving changed receipts and returning a detached diff.

    History is indexed by each superseded node's content digest. Input digests
    propagate even when a recomputed scalar happens to equal its previous value.
    """
    if snapshot.get("digest") != _digest({k: v for k, v in snapshot.items() if k != "digest"}):
        raise ValueError("Evidence snapshot digest mismatch")
    current = deepcopy(snapshot)
    nodes = current.pop("nodes")
    current.pop("digest")
    sources = {key: node["value"] for key, node in nodes.items() if node["op"] == "source"}
    if set(updates) - sources.keys():
        raise ValueError("Updates require known source IDs")
    sources.update(json.loads(_canonical(updates)))
    fresh = current["nodes"] = _evaluate(sources, current["specs"], previous=nodes)
    diff = []
    for key, after in fresh.items():
        before = nodes[key]
        if before["digest"] != after["digest"]:
            current["receipts"].setdefault(before["digest"], before)
            diff.append(dict(id=key, before=before, after=after))
    current["digest"] = _digest(current)
    return {"graph": current, "diff": deepcopy(diff)}
