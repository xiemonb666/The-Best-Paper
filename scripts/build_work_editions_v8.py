"""Build v8.0 Work/Edition Registry (`paperstudio/corpus/data/work_editions.json`)
and prepare clean per-paper text+figure inspection bundles for full-corpus 4-pass
dual-model close-reading across ALL 110 existing + newly verified 2025-2026 & Nature/Science AI4S classics.

Solves the M01 ResNet edition-hash split cleanly: each work may hold multiple verified
editions (`arXiv`, `conference`, `journal`, `biorxiv`) keyed by exact `edition_id` & `pdf_sha256`.
"""

from __future__ import annotations
import os

import hashlib
import json
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
DATA_DIR = REPO / "paperstudio" / "corpus" / "data"
SCRATCH_ROOT = Path(os.environ.get("PAPERSTUDIO_CORPUS_CACHE", str(Path(__file__).resolve().parents[2] / "_exemplar_cache_scratch")))
NEW_MANIFEST = SCRATCH_ROOT / "v8_new_classics" / "v8_new_classics_manifest.json"
OUT_EDITIONS = DATA_DIR / "work_editions.json"
OUT_CORPUS_INDEX = SCRATCH_ROOT / "v8_deep_read_queue.json"


def _edition_kind_from_url(url: str, venue: str) -> str:
    u = (url or "").lower()
    v = (venue or "").lower()
    if "nature.com" in u or "science.org" in u or "pmc" in u or v in ("nature", "science"):
        return "journal"
    if "biorxiv" in u or "medrxiv" in u:
        return "biorxiv"
    if "openaccess.thecvf" in u or "proceedings.neurips" in u or "mlr.press" in u or "openreview" in u:
        return "conference"
    return "arxiv"


def main() -> None:
    laws = json.loads((DATA_DIR / "best_paper_empirical_laws.json").read_text(encoding="utf-8"))
    manifest = laws["provenance"]["pdf_manifest"]

    # Also scan all exemplar catalogs so multi-edition papers like M01 ResNet record EVERY verified edition!
    catalog_files = [
        "exemplars_v4.json",
        "exemplars_codex_v4.json",
        "exemplars_landmarks_v5.json",
        "exemplars_batch100_v6.json",
        "exemplars_latest_2025_2026.json",
    ]
    cat_by_id: dict[str, list[dict[str, Any]]] = {}
    for cf in catalog_files:
        p = DATA_DIR / cf
        if p.is_file():
            for rec in json.loads(p.read_text(encoding="utf-8")):
                cat_by_id.setdefault(rec["id"], []).append({**rec, "_catalog": cf})

    works: dict[str, dict[str, Any]] = {}
    queue_by_id: dict[str, dict[str, Any]] = {}

    # 1. All 110 existing benchmark papers
    for item in manifest:
        wid = item["id"]
        cache_rel = item.get("cache_path", "")
        pdf_path = SCRATCH_ROOT / cache_rel
        exists = pdf_path.is_file()
        sha = item.get("sha256", "")
        pages = item.get("pages_total", 0)
        if exists and not sha:
            sha = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
        ekind = _edition_kind_from_url(item.get("source_url", ""), item.get("venue", ""))
        editions: list[dict[str, Any]] = [
            {
                "edition_id": f"{wid}_{ekind}_{sha[:8]}",
                "edition_kind": ekind,
                "pdf_sha256": sha,
                "source_url": item.get("source_url", ""),
                "source_version": item.get("source_version", ""),
                "venue": item.get("venue", ""),
                "year": item.get("year"),
                "page_count": pages,
                "primary_for_metrics": True,
            }
        ]
        # Attach any distinct edition found in curated catalogs (e.g., M01 ResNet CVF 51b5de45 vs arXiv 1e0651b6!)
        seen_shas = {sha}
        for crec in cat_by_id.get(wid, []):
            csha = crec.get("pdf_sha256", "")
            if csha and csha not in seen_shas:
                seen_shas.add(csha)
                cekind = _edition_kind_from_url(crec.get("source_url", ""), crec.get("venue", ""))
                editions.append({
                    "edition_id": f"{wid}_{cekind}_{csha[:8]}",
                    "edition_kind": cekind,
                    "pdf_sha256": csha,
                    "source_url": crec.get("source_url", ""),
                    "source_version": crec.get("version_note", "")[:120],
                    "venue": crec.get("venue", ""),
                    "year": crec.get("year"),
                    "page_count": crec.get("pdf_pages") or 0,
                    "primary_for_metrics": False,
                    "catalog_source": crec.get("_catalog", ""),
                })

        works[wid] = {
            "work_id": wid,
            "code": item.get("code", wid),
            "title": item.get("title", ""),
            "track": item.get("group", "overall"),
            "year": item.get("year"),
            "venue": item.get("venue", ""),
            "editions": editions,
            "has_prior_close_read": any(
                c.get("tier") == "curated_v4" and bool(c.get("transferable_move"))
                for c in cat_by_id.get(wid, [])
            ),
        }
        if exists:
            queue_by_id[wid] = {
                "work_id": wid,
                "code": item.get("code", wid),
                "title": item.get("title", ""),
                "track": item.get("group", ""),
                "venue": item.get("venue", ""),
                "year": item.get("year"),
                "edition_id": editions[0]["edition_id"],
                "edition_kind": ekind,
                "pdf_sha256": sha,
                "pdf_pages": pages,
                "pdf_path": str(pdf_path),
                "source_url": item.get("source_url", ""),
                "batch": "existing_110",
            }

    # 2. All newly downloaded & verified 2025-2026 Awards + Nature/Science AI4S PDFs
    if NEW_MANIFEST.is_file():
        nm = json.loads(NEW_MANIFEST.read_text(encoding="utf-8"))
        for rec in nm.get("papers", []):
            wid = rec["id"]
            pdf_path = Path(rec["pdf_path"])
            if not pdf_path.is_file():
                continue
            sha = rec["pdf_sha256"]
            ekind = rec["edition_kind"]
            ed = {
                "edition_id": f"{wid}_{ekind}_{sha[:8]}",
                "edition_kind": ekind,
                "pdf_sha256": sha,
                "source_url": rec.get("source_url", ""),
                "venue": rec.get("venue", ""),
                "year": rec.get("year"),
                "page_count": rec.get("pdf_pages", 0),
                "primary_for_metrics": True,
                "award_status": rec.get("award_status", ""),
            }
            works[wid] = {
                "work_id": wid,
                "code": rec["code"],
                "title": rec["title"],
                "authors": rec.get("authors", ""),
                "track": rec["track"],
                "year": rec.get("year"),
                "venue": rec.get("venue", ""),
                "award_status": rec.get("award_status", ""),
                "paper_types": rec.get("paper_types", []),
                "domains": rec.get("domains", []),
                "editions": [ed],
                "has_prior_close_read": False,
            }
            queue_by_id[wid] = {
                "work_id": wid,
                "code": rec["code"],
                "title": rec["title"],
                "track": rec["track"],
                "venue": rec.get("venue", ""),
                "year": rec.get("year"),
                "award_status": rec.get("award_status", ""),
                "edition_id": ed["edition_id"],
                "edition_kind": ekind,
                "pdf_sha256": sha,
                "pdf_pages": rec.get("pdf_pages", 0),
                "pdf_path": str(pdf_path),
                "source_url": rec.get("source_url", ""),
                "batch": "v8_new_2025_2026_and_nature_ai4s",
            }

    queue = list(queue_by_id.values())

    # Verify M01 multi-edition capture
    m01_eds = len(works.get("M01", {}).get("editions", []))
    total_pages = sum(q["pdf_pages"] for q in queue)
    OUT_EDITIONS.write_text(
        json.dumps(
            {
                "schema_version": "8.0",
                "total_works": len(works),
                "total_verified_pdfs_ready": len(queue),
                "total_pdf_pages": total_pages,
                "works": works,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    OUT_CORPUS_INDEX.write_text(json.dumps({"total": len(queue), "total_pages": total_pages, "papers": queue}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"WORK_EDITIONS_OK: works={len(works)}, pdfs_ready={len(queue)}, total_pages={total_pages}, M01_editions={m01_eds}")


if __name__ == "__main__":
    main()
