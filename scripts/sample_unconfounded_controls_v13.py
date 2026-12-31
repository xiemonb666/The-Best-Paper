"""Sample a genuinely stratified, cross-month, non-keyword-confounded control cohort for Paper Studio v13 (§3.1 & §3.4).

Design guarantees:
- NO 1-to-1 track-to-month mapping: EVERY track spans ALL 5 distinct submission months (2024-03, 2024-06, 2024-09, 2024-12, 2025-03).
- NO title-keyword filtering (no 'diffusion', 'architecture', 'language model' search biases).
- Uses arXiv primary subject category strata ONLY + deterministic seeded random sampling (seed=20261231).
- Records full pre-registered sampling frame, candidate pool size, seed, inclusion/exclusion rules, download SHA-256, and replacements.
- Never overlaps with any of the 134 classics or 43 frozen legacy controls.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import random
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

import pymupdf as fitz

SEED = 20261231
REPO = pathlib.Path(r"c:\Users\XieMo\Desktop\AI-Paper\paper-studio")
CACHE_ROOT = pathlib.Path(r"c:\Users\XieMo\Desktop\AI-Paper\_exemplar_cache_scratch\control_group_v13_unconfounded")
CACHE_ROOT.mkdir(parents=True, exist_ok=True)
MANIFEST_OUT = CACHE_ROOT / "control_v13_sampling_manifest.json"

# 5 tracks x 5 distinct submission months x 2 papers/cell = 50 stratified unconfounded controls
# Each cell queries arXiv by primary category + submittedDate range ONLY (NO keyword queries!)
MONTH_WINDOWS = [
    ("202403", "202403010000", "202403312359"),
    ("202406", "202406010000", "202406302359"),
    ("202409", "202409010000", "202409302359"),
    ("202412", "202412010000", "202412312359"),
    ("202503", "202503010000", "202503312359"),
]

# Category-only sampling frames (zero title-keyword filters!)
TRACK_CAT_QUERIES = {
    "theory": "(cat:stat.ML OR cat:cs.DS OR cat:math.ST)",
    "architecture_mechanism": "(cat:cs.LG AND NOT cat:stat.ML)",
    "generative_vision": "(cat:cs.CV)",
    "llm_rl_empirical": "(cat:cs.CL OR cat:cs.AI)",
    "nature_science_ai4s": "(cat:q-bio.QM OR cat:physics.comp-ph OR cat:physics.chem-ph)",
}

NS = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}


def load_excluded_arxiv_ids() -> set[str]:
    excluded: set[str] = set()
    laws = json.loads((REPO / "paperstudio/corpus/data/best_paper_empirical_laws.json").read_text(encoding="utf-8"))
    for p in laws.get("papers", {}).values():
        for field in ("source_version", "source_url", "code"):
            val = str(p.get(field) or "")
            for m in re.findall(r"\b\d{4}\.\d{4,5}\b", val):
                excluded.add(m)
    cg = laws.get("control_group", {}).get("papers", [])
    cvals = list(cg.values()) if isinstance(cg, dict) else cg
    for p in cvals:
        for field in ("arxiv_id", "id", "source_url"):
            val = str(p.get(field) or "")
            for m in re.findall(r"\b\d{4}\.\d{4,5}\b", val):
                excluded.add(m)
    return excluded


def query_arxiv_cell(cat_query: str, date_start: str, date_end: str, max_results: int = 35) -> list[dict]:
    q = f"{cat_query} AND submittedDate:[{date_start} TO {date_end}]"
    params = urllib.parse.urlencode({
        "search_query": q,
        "start": 0,
        "max_results": max_results,
        "sortBy": "submittedDate",
        "sortOrder": "ascending",
    })
    url = f"http://export.arxiv.org/api/query?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "PaperStudioV13Research/1.0 (unconfounded control sampling)"})
    with urllib.request.urlopen(req, timeout=45) as resp:
        xml_bytes = resp.read()
    root = ET.fromstring(xml_bytes)
    entries = []
    for entry in root.findall("atom:entry", NS):
        aid_url = (entry.findtext("atom:id", "", NS) or "").strip()
        m = re.search(r"(\d{4}\.\d{4,5})(v\d+)?", aid_url)
        if not m:
            continue
        base_id = m.group(1)
        ver_id = m.group(0)
        title = " ".join((entry.findtext("atom:title", "", NS) or "").split())
        summary = " ".join((entry.findtext("atom:summary", "", NS) or "").split())
        published = (entry.findtext("atom:published", "", NS) or "").strip()
        cats = [c.attrib.get("term", "") for c in entry.findall("atom:category", NS)]
        pcat_el = entry.find("arxiv:primary_category", NS)
        pcat = pcat_el.attrib.get("term", "") if pcat_el is not None else (cats[0] if cats else "")
        authors = [a.findtext("atom:name", "", NS) for a in entry.findall("atom:author", NS)]
        entries.append({
            "arxiv_base_id": base_id,
            "arxiv_version_id": ver_id,
            "title": title,
            "abstract": summary,
            "published": published,
            "primary_category": pcat,
            "categories": cats,
            "authors": authors[:6],
            "pdf_url": f"https://arxiv.org/pdf/{ver_id}.pdf",
        })
    return entries


def download_and_validate_pdf(entry: dict, dst: pathlib.Path) -> tuple[bool, str, dict]:
    try:
        if not dst.exists() or dst.stat().st_size < 15000:
            req = urllib.request.Request(entry["pdf_url"], headers={"User-Agent": "PaperStudioV13Research/1.0"})
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = resp.read()
            if not data.startswith(b"%PDF"):
                return False, "not_pdf_bytes", {}
            dst.write_bytes(data)
        data = dst.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        doc = fitz.open(dst)
        pages = len(doc)
        p1_txt = doc[0].get_text("text") if pages >= 1 else ""
        total_words_p1_4 = sum(len(doc[i].get_text("text").split()) for i in range(min(4, pages)))
        doc.close()
        # Eligibility checks (pre-registered): research paper >= 6 pages, <= 80 pages, extractable native text (>800 words in first 4 pages), not withdrawn/erratum/survey-only
        if pages < 6 or pages > 80:
            return False, f"page_count_out_of_range:{pages}", {}
        if total_words_p1_4 < 800:
            return False, f"insufficient_extractable_text:{total_words_p1_4}", {}
        if re.search(r"\b(?:withdrawn|erratum|corrigendum)\b", entry["title"], re.I):
            return False, "withdrawn_or_erratum", {}
        if re.search(r"\bsurvey\b", entry["title"], re.I):
            return False, "survey_excluded_from_primary_research_control", {}
        return True, "ok", {"pages": pages, "bytes": len(data), "sha256": sha}
    except Exception as e:
        return False, f"download_or_parse_error:{e}", {}


def main():
    rng = random.Random(SEED)
    excluded = load_excluded_arxiv_ids()
    selected = []
    seen_ids = set(excluded)
    cell_logs = []
    replacements_log = []

    target_per_cell = 2  # 5 tracks * 5 months * 2 = 50 papers

    for track, cat_q in TRACK_CAT_QUERIES.items():
        for month_tag, d_start, d_end in MONTH_WINDOWS:
            try:
                pool = query_arxiv_cell(cat_q, d_start, d_end, max_results=35)
            except Exception as e:
                cell_logs.append({"track": track, "month": month_tag, "error": str(e), "selected": 0})
                time.sleep(3.5)
                continue
            # Filter already seen
            eligible_pool = [e for e in pool if e["arxiv_base_id"] not in seen_ids]
            rng.shuffle(eligible_pool)
            picked_here = []
            for cand in eligible_pool:
                if len(picked_here) >= target_per_cell:
                    break
                # Avoid duplicate across tracks
                if cand["arxiv_base_id"] in seen_ids:
                    continue
                cid = f"V13CTRL_{track[:4].upper()}_{month_tag}_{cand['arxiv_version_id']}"
                pdf_dst = CACHE_ROOT / f"{cid}.pdf"
                ok, reason, meta = download_and_validate_pdf(cand, pdf_dst)
                if ok:
                    seen_ids.add(cand["arxiv_base_id"])
                    rec = {
                        "id": cid,
                        "track": track,
                        "submission_month": month_tag,
                        "arxiv_base_id": cand["arxiv_base_id"],
                        "arxiv_version_id": cand["arxiv_version_id"],
                        "title": cand["title"],
                        "primary_category": cand["primary_category"],
                        "categories": cand["categories"],
                        "published": cand["published"],
                        "pdf_url": cand["pdf_url"],
                        "local_pdf": str(pdf_dst),
                        "pages": meta["pages"],
                        "bytes": meta["bytes"],
                        "sha256": meta["sha256"],
                    }
                    selected.append(rec)
                    picked_here.append(cid)
                    print(f"OK [{len(selected):02d}/50] {cid} ({meta['pages']}p) {cand['title'][:55]}", flush=True)
                else:
                    if pdf_dst.exists():
                        pdf_dst.unlink(missing_ok=True)
                    replacements_log.append({
                        "track": track,
                        "month": month_tag,
                        "arxiv_version_id": cand["arxiv_version_id"],
                        "reason": reason,
                    })
                time.sleep(0.4)
            cell_logs.append({
                "track": track,
                "month": month_tag,
                "pool_returned": len(pool),
                "eligible_pool": len(eligible_pool),
                "selected_count": len(picked_here),
                "selected_ids": picked_here,
            })
            time.sleep(2.5)  # polite arXiv API spacing

    manifest = {
        "schema_version": "13.0",
        "cohort_name": "control_group_v13_unconfounded",
        "purpose": "Stratified cross-month x cross-track non-keyword-confounded control cohort replacing month-confounded v7 controls (v7 frozen separately for exact reproducibility).",
        "random_seed": SEED,
        "sampling_frame": {
            "months": [m[0] for m in MONTH_WINDOWS],
            "track_category_queries": TRACK_CAT_QUERIES,
            "target_per_cell": target_per_cell,
            "inclusion_criteria": "Native PDF, 6 <= pages <= 80, >= 800 extractable words in pages 1-4, not withdrawn/erratum/survey, disjoint from 134 classics and 43 legacy v7 controls.",
            "title_keyword_filters_used": False,
        },
        "total_selected": len(selected),
        "cell_logs": cell_logs,
        "replacements_and_exclusions": replacements_log,
        "papers": selected,
    }
    MANIFEST_OUT.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"DONE: selected={len(selected)}, exclusions/replacements={len(replacements_log)}, manifest={MANIFEST_OUT}")


if __name__ == "__main__":
    main()
