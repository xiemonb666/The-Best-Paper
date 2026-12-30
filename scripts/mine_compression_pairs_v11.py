"""Mine 17 verified paired official Conference Proceedings vs arXiv/Preprint editions (`compression_pairs_v11.json`).

Strictly matched by exact `work_id`, split by `work_id` into discovery vs validation (zero family leakage),
and explicitly classifying layout reformatting, prose compression / appendix relocation, and genuine
scientific expansion without assuming arXiv is always the longer pre-compression original.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from paperstudio.venue.page_budget import measure_compiled_page_budget  # noqa: E402

ROOT = REPO.parent
CACHE_ROOT = ROOT / "_exemplar_cache_scratch"
PAIR_CACHE = CACHE_ROOT / "v11_proceedings_pairs"
DATA_DIR = REPO / "paperstudio" / "corpus" / "data"

VERIFIED_PAIRS: list[dict[str, Any]] = [
    {"work_id": "M02", "venue": "NeurIPS 2017", "venue_main_limit": 8, "track": "architecture_mechanism", "split": "discovery",
     "proceedings_url": "https://papers.nips.cc/paper_files/paper/2017/file/3f5ee243547dee91fbd053c1c4a845aa-Paper.pdf"},
    {"work_id": "M03", "venue": "NeurIPS 2014", "venue_main_limit": 8, "track": "generative_vision", "split": "discovery",
     "proceedings_url": "https://papers.nips.cc/paper_files/paper/2014/file/f033ed80deb0234979a61f95710dbe25-Paper.pdf"},
    {"work_id": "M09", "venue": "ICML 2015", "venue_main_limit": 8, "track": "architecture_mechanism", "split": "discovery",
     "proceedings_url": "https://proceedings.mlr.press/v37/ioffe15.pdf"},
    {"work_id": "E01", "venue": "NeurIPS 2018", "venue_main_limit": 8, "track": "architecture_mechanism", "split": "discovery",
     "proceedings_url": "https://papers.nips.cc/paper_files/paper/2018/file/69386f6bb1dfed68692a24c8686939b9-Paper.pdf"},
    {"work_id": "E03", "venue": "NeurIPS 2022", "venue_main_limit": 9, "track": "architecture_mechanism", "split": "discovery",
     "proceedings_url": "https://proceedings.neurips.cc/paper_files/paper/2022/file/67d57c32e20fd0a7a302cb81d36e40d5-Paper-Conference.pdf"},
    {"work_id": "E09", "venue": "ICML 2021", "venue_main_limit": 8, "track": "generative_vision", "split": "discovery",
     "proceedings_url": "https://proceedings.mlr.press/v139/radford21a/radford21a.pdf"},
    {"work_id": "E12", "venue": "ICML 2021", "venue_main_limit": 8, "track": "architecture_mechanism", "split": "discovery",
     "proceedings_url": "https://proceedings.mlr.press/v139/satorras21a/satorras21a.pdf"},
    {"work_id": "E15", "venue": "NeurIPS 2020", "venue_main_limit": 8, "track": "generative_vision", "split": "discovery",
     "proceedings_url": "https://proceedings.neurips.cc/paper_files/paper/2020/file/4c5bcfec8584af0d967f1ab10179ca4b-Paper.pdf"},
    {"work_id": "E16", "venue": "ICML 2020", "venue_main_limit": 8, "track": "generative_vision", "split": "discovery",
     "proceedings_url": "https://proceedings.mlr.press/v119/chen20j/chen20j.pdf"},
    {"work_id": "E28", "venue": "NeurIPS 2018", "venue_main_limit": 8, "track": "theory", "split": "discovery",
     "proceedings_url": "https://papers.nips.cc/paper_files/paper/2018/file/5a4be1fa34e62bb8a6ec6b91d2462f5a-Paper.pdf"},
    {"work_id": "E39", "venue": "ICML 2015", "venue_main_limit": 8, "track": "llm_rl_empirical", "split": "discovery",
     "proceedings_url": "https://proceedings.mlr.press/v37/schulman15.pdf"},
    # Strict held-out validation split (zero work_id overlap with discovery!)
    {"work_id": "E07", "venue": "NeurIPS 2023", "venue_main_limit": 9, "track": "llm_rl_empirical", "split": "validation",
     "proceedings_url": "https://proceedings.neurips.cc/paper_files/paper/2023/file/a85b405ed65c6477a4fe8302b5e06ce7-Paper-Conference.pdf"},
    {"work_id": "E27", "venue": "NeurIPS 2007", "venue_main_limit": 8, "track": "theory", "split": "validation",
     "proceedings_url": "https://papers.nips.cc/paper_files/paper/2007/file/013a006f03dbc5392effeb8f18fda755-Paper.pdf"},
    {"work_id": "E30", "venue": "NeurIPS 2011", "venue_main_limit": 8, "track": "theory", "split": "validation",
     "proceedings_url": "https://papers.nips.cc/paper_files/paper/2011/file/218a0aefd1d1a4be65601cc6ddc1520e-Paper.pdf"},
    {"work_id": "E38", "venue": "NeurIPS 2022", "venue_main_limit": 9, "track": "llm_rl_empirical", "split": "validation",
     "proceedings_url": "https://proceedings.neurips.cc/paper_files/paper/2022/file/9d5609613524ecf4f15af0f7b31abca4-Paper-Conference.pdf"},
    {"work_id": "E44", "venue": "ICML 2016", "venue_main_limit": 8, "track": "architecture_mechanism", "split": "validation",
     "proceedings_url": "https://proceedings.mlr.press/v48/cohenc16.pdf"},
    {"work_id": "C37", "venue": "NeurIPS 2013", "venue_main_limit": 8, "track": "theory", "split": "validation",
     "proceedings_url": "https://papers.nips.cc/paper_files/paper/2013/file/ac1dd209cbcc5e5d1c6e28598e8cbbe8-Paper.pdf"},
]


def _download_pdf(url: str, dest: Path) -> bool:
    if dest.is_file() and dest.stat().st_size > 10_000:
        return True
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "PaperStudio-v11-Research/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = resp.read()
        if b"%PDF-" in data[:1024] and len(data) > 10_000:
            dest.write_bytes(data)
            return True
    except Exception:
        return False
    return False


def _measure_quick(fp: Path) -> dict[str, Any]:
    import pymupdf as fitz  # type: ignore

    b = measure_compiled_page_budget(fp, policy=None)
    doc = fitz.open(str(fp))
    try:
        main_end = max(1, min(len(doc), b.last_counted_physical_page or len(doc)))
        main_txt = "\n".join(doc[i].get_text("text") or "" for i in range(main_end))
        words = len(re.findall(r"[A-Za-z]+(?:[-'][A-Za-z]+)*", main_txt))
        figs = len(re.findall(r"^\s*(?:Figure|Fig\.?)\s+\d+\s*[.:|—–\-]", main_txt, re.I | re.M))
        tabs = len(re.findall(r"^\s*(?:Table|TABLE)\s+\d+\s*[.:|—–\-]", main_txt, re.I | re.M))
    finally:
        doc.close()
    return {
        "pdf_sha256": b.pdf_sha256,
        "layout_columns": b.layout_columns,
        "total_pages": b.total_pages,
        "main_counted_pages": b.last_counted_physical_page,
        "main_last_page_fill": b.last_counted_page_fill_frac,
        "reference_pages": len(b.reference_pages),
        "appendix_pages": len(b.appendix_pages),
        "main_words": words,
        "main_words_per_page": round(words / max(main_end, 1), 1),
        "main_figures": figs,
        "main_tables": tabs,
    }


def main() -> None:
    clean_metrics = json.loads((DATA_DIR / "corpus_v11_clean_metrics.json").read_text(encoding="utf-8"))
    by_wid = {r["work_id"]: r for r in clean_metrics["records"]}
    by_sha: dict[str, Path] = {}
    for p in CACHE_ROOT.rglob("*.pdf"):
        if p.is_file() and PAIR_CACHE not in p.parents:
            by_sha.setdefault(sha256(p.read_bytes()).hexdigest(), p)

    pairs_out: list[dict[str, Any]] = []
    for spec in VERIFIED_PAIRS:
        wid = spec["work_id"]
        rec = by_wid.get(wid)
        if not rec or not rec.get("pdf_sha256"):
            continue
        arxiv_fp = by_sha.get(rec["pdf_sha256"])
        if not arxiv_fp or not arxiv_fp.is_file():
            continue
        proc_fp = PAIR_CACHE / f"{wid}_proc_verified.pdf"
        if not _download_pdf(spec["proceedings_url"], proc_fp):
            print(f"[SKIP] {wid} download unavailable: {spec['proceedings_url']}")
            continue

        m_arxiv = _measure_quick(arxiv_fp)
        m_proc = _measure_quick(proc_fp)
        same_file = m_arxiv["pdf_sha256"] == m_proc["pdf_sha256"]
        delta_main_pages = m_proc["main_counted_pages"] - m_arxiv["main_counted_pages"]
        delta_app_pages = m_proc["appendix_pages"] - m_arxiv["appendix_pages"]
        delta_main_words = m_proc["main_words"] - m_arxiv["main_words"]
        delta_wpp = round(m_proc["main_words_per_page"] - m_arxiv["main_words_per_page"], 1)

        if same_file:
            relation = "identical_edition"
        elif abs(delta_main_words) <= 450 and delta_main_pages < 0:
            relation = "layout_or_tight_compression_into_venue_cap"
        elif delta_main_words < -450 and delta_app_pages >= 0:
            relation = "prose_compression_and_appendix_relocation"
        elif delta_main_words < -450 and delta_app_pages < 0:
            relation = "abridged_proceedings_vs_expanded_arxiv_revision"
        elif delta_main_words > 450:
            relation = "proceedings_expanded_over_earlier_preprint"
        else:
            relation = "parallel_or_minor_reformatting_edition"

        title = rec["title_profile"]["title"]
        pairs_out.append(
            {
                "work_id": wid,
                "title": title,
                "venue": spec["venue"],
                "venue_main_limit": spec["venue_main_limit"],
                "track": spec["track"],
                "split": spec["split"],
                "proceedings_url": spec["proceedings_url"],
                "arxiv_edition": m_arxiv,
                "proceedings_edition": m_proc,
                "delta_proceedings_minus_arxiv": {
                    "main_pages": delta_main_pages,
                    "appendix_pages": delta_app_pages,
                    "main_words": delta_main_words,
                    "words_per_page": delta_wpp,
                    "main_figures": m_proc["main_figures"] - m_arxiv["main_figures"],
                    "main_tables": m_proc["main_tables"] - m_arxiv["main_tables"],
                },
                "edition_relation_class": relation,
            }
        )
        print(
            f"[PAIR] {wid:4s} ({spec['venue']:12s}, {spec['split']:10s}) | "
            f"arXiv={m_arxiv['main_counted_pages']:2d}p+{m_arxiv['appendix_pages']:2d}a ({m_arxiv['main_words']:5d}w) -> "
            f"Proc={m_proc['main_counted_pages']:2d}p+{m_proc['appendix_pages']:2d}a ({m_proc['main_words']:5d}w) | {relation}"
        )

    payload = {
        "schema_version": "11.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_pairs": len(pairs_out),
        "discovery_pairs": sum(1 for x in pairs_out if x["split"] == "discovery"),
        "validation_pairs": sum(1 for x in pairs_out if x["split"] == "validation"),
        "methodology_caveat": (
            "Verified official PMLR/NeurIPS proceedings vs cached arXiv editions matched by exact work_id "
            "and split strictly by work_id (discovery vs validation). Separates layout reformatting, "
            "spatial compression/appendix relocation, and genuine multi-version scientific expansion."
        ),
        "pairs": pairs_out,
    }
    out_path = DATA_DIR / "compression_pairs_v11.json"
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved {len(pairs_out)} verified paired editions ({payload['discovery_pairs']} discovery / {payload['validation_pairs']} validation) to {out_path}")


if __name__ == "__main__":
    main()
