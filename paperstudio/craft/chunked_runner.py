"""Zero-truncation resumable chunked audit ledger for 45-100 page manuscripts (v11.0)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import Field

from paperstudio.models import Schema, StructuralNode

NodeAuditStage = Literal["scheduled", "exposed", "reviewed", "verified"]


class ChunkWorkUnit(Schema):
    chunk_id: str
    zone: str
    section_title: str
    node_ids: list[str]
    word_count: int
    stage: NodeAuditStage = "scheduled"
    notes: str = ""


class ChunkedAuditLedger(Schema):
    """Tracks every node across main + appendix so long papers NEVER suffer silent 180-node truncation."""

    manuscript_sha256: str
    total_nodes: int
    node_stages: dict[str, NodeAuditStage] = Field(default_factory=dict)
    chunks: list[ChunkWorkUnit] = Field(default_factory=list)

    @property
    def exposed_ratio(self) -> float:
        if not self.node_stages:
            return 1.0
        done = sum(1 for st in self.node_stages.values() if st in {"exposed", "reviewed", "verified"})
        return round(done / len(self.node_stages), 4)

    @property
    def verified_ratio(self) -> float:
        if not self.node_stages:
            return 1.0
        done = sum(1 for st in self.node_stages.values() if st == "verified")
        return round(done / len(self.node_stages), 4)

    @property
    def unreviewed_node_ids(self) -> list[str]:
        return [nid for nid, st in self.node_stages.items() if st in {"scheduled", "exposed"}]

    @property
    def full_manuscript_verified(self) -> bool:
        return bool(self.node_stages) and all(st == "verified" for st in self.node_stages.values())


def build_chunked_audit_ledger(
    nodes: list[StructuralNode],
    *,
    manuscript_sha256: str,
    max_words_per_chunk: int = 1800,
) -> ChunkedAuditLedger:
    """Partition ALL editable/substantive nodes (main + appendix!) into resumable section-aligned chunks."""
    substantive = [n for n in nodes if n.type not in {"comment", "other"}]
    node_stages: dict[str, NodeAuditStage] = {n.id: "scheduled" for n in substantive}

    chunks: list[ChunkWorkUnit] = []
    cur_ids: list[str] = []
    cur_words = 0
    cur_sec = "Frontmatter"
    cur_zone = "main"

    def flush() -> None:
        nonlocal cur_ids, cur_words
        if not cur_ids:
            return
        chunks.append(
            ChunkWorkUnit(
                chunk_id=f"CHK-{len(chunks) + 1:03d}",
                zone=cur_zone,
                section_title=cur_sec,
                node_ids=list(cur_ids),
                word_count=cur_words,
                stage="scheduled",
            )
        )
        cur_ids = []
        cur_words = 0

    for n in substantive:
        n_zone = str(n.metadata.get("zone") or "main")
        n_words = len(n.text.split())
        if n.type == "section":
            flush()
            cur_sec = (n.title or n.text)[:80]
            cur_zone = n_zone
        elif cur_ids and (cur_words + n_words > max_words_per_chunk or n_zone != cur_zone):
            flush()
            cur_zone = n_zone
        cur_ids.append(n.id)
        cur_words += n_words
    flush()

    return ChunkedAuditLedger(
        manuscript_sha256=manuscript_sha256,
        total_nodes=len(substantive),
        node_stages=node_stages,
        chunks=chunks,
    )


def mark_chunk_stage(ledger: ChunkedAuditLedger, chunk_id: str, stage: NodeAuditStage, notes: str = "") -> ChunkedAuditLedger:
    order = {"scheduled": 0, "exposed": 1, "reviewed": 2, "verified": 3}
    new_stages = dict(ledger.node_stages)
    new_chunks: list[ChunkWorkUnit] = []
    for ch in ledger.chunks:
        if ch.chunk_id == chunk_id:
            new_chunks.append(ch.model_copy(update={"stage": stage, "notes": notes or ch.notes}))
            for nid in ch.node_ids:
                if order[stage] >= order.get(new_stages.get(nid, "scheduled"), 0):
                    new_stages[nid] = stage
        else:
            new_chunks.append(ch)
    return ledger.model_copy(update={"node_stages": new_stages, "chunks": new_chunks})


def save_chunked_ledger(ledger: ChunkedAuditLedger, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ledger.model_dump(mode="json"), indent=2), encoding="utf-8")


def load_chunked_ledger(path: Path) -> ChunkedAuditLedger:
    return ChunkedAuditLedger.model_validate_json(path.read_text(encoding="utf-8"))
