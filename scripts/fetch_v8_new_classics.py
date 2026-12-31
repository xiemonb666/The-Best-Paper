"""Download & SHA-256 verify v8.0 new 2025-2026 Award Classics and Nature/Science AI4S Open-Access PDFs.

Saves PDFs ONLY to the local scratch cache outside the git repository (`../_exemplar_cache_scratch/v8_new_classics/`)
and writes verified metadata/edition records (URL, SHA-256, page count, edition_kind, first-page verification).
Never accepts a PDF whose first page does not match the target title!
"""

from __future__ import annotations
import os

import hashlib
import io
import json
import re
import tarfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

import pymupdf

SCRATCH_DIR = Path(os.environ.get("PAPERSTUDIO_CORPUS_CACHE", str(Path(__file__).resolve().parents[2] / "_exemplar_cache_scratch"))) / 'v8_new_classics'
MANIFEST_OUT = SCRATCH_DIR / "v8_new_classics_manifest.json"
USER_AGENT = "PaperStudio-v8-CorpusBuilder/8.0 (academic-research; mailto:research@example.org)"

CANDIDATES: list[dict] = [
    # --- 2025-2026 Top Conference Best / Outstanding Papers ---
    {
        "id": "A01", "code": "A01_ICLR2025_LearningDynamics",
        "title": "Learning Dynamics of LLM Finetuning",
        "authors": "Yi Ren, Danica J. Sutherland", "venue": "ICLR 2025", "year": 2025,
        "award_status": "ICLR 2025 Outstanding Paper", "track": "theory",
        "paper_types": ["theory", "mechanism", "empirical"], "domains": ["language", "optimization"],
        "urls": ["https://arxiv.org/pdf/2407.10490.pdf"], "edition_kind": "arxiv",
    },
    {
        "id": "A02", "code": "A02_ICLR2025_AlphaEdit",
        "title": "AlphaEdit: Null-Space Constrained Model Editing for Language Models",
        "authors": "Junfeng Fang, Houcheng Jiang, Kun Wang, Yunshan Ma, Jie Shi, Xiang Wang, Xiangnan He, Tat-Seng Chua",
        "venue": "ICLR 2025", "year": 2025, "award_status": "ICLR 2025 Outstanding Paper",
        "track": "architecture_mechanism", "paper_types": ["mechanism", "algorithm"], "domains": ["language"],
        "urls": [], "openalex_search": "AlphaEdit Null-Space Constrained Model Editing for Language Models", "edition_kind": "arxiv",
    },
    {
        "id": "A03", "code": "A03_NeurIPS2025_ArtificialHivemind",
        "title": "Artificial Hivemind: The Open-Ended Homogeneity of Language Models (and Beyond)",
        "authors": "Liwei Jiang, Yuanjun Chai, Margaret Li, Mickel Liu, Raymond Fok, Nouha Dziri, Yulia Tsvetkov, Maarten Sap, Alon Albalak, Yejin Choi",
        "venue": "NeurIPS 2025", "year": 2025, "award_status": "NeurIPS 2025 Best Paper (Datasets & Benchmarks)",
        "track": "llm_rl_empirical", "paper_types": ["empirical"], "domains": ["language", "general"],
        "urls": ["https://arxiv.org/pdf/2510.22954.pdf"], "edition_kind": "arxiv",
    },
    {
        "id": "A04", "code": "A04_NeurIPS2025_1000LayerRL",
        "title": "1000 Layer Networks for Self-Supervised RL: Scaling Depth Can Enable New Goal-Reaching Capabilities",
        "authors": "Kevin Wang, Ishaan Javali, Michal Bortkiewicz, Tomasz Trzcinski, Benjamin Eysenbach",
        "venue": "NeurIPS 2025", "year": 2025, "award_status": "NeurIPS 2025 Best Paper",
        "track": "llm_rl_empirical", "paper_types": ["architecture", "empirical"], "domains": ["rl", "optimization"],
        "urls": ["https://arxiv.org/pdf/2503.14858.pdf"], "edition_kind": "arxiv",
    },
    {
        "id": "A05", "code": "A05_ICML2025_ConformalBayesQuad",
        "title": "Conformal Prediction as Bayesian Quadrature",
        "authors": "Jake C. Snell, Thomas L. Griffiths", "venue": "ICML 2025", "year": 2025,
        "award_status": "ICML 2025 Outstanding Paper", "track": "theory",
        "paper_types": ["theory", "mechanism"], "domains": ["statistics", "probability"],
        "urls": ["https://arxiv.org/pdf/2502.13228.pdf"], "edition_kind": "arxiv",
    },
    {
        "id": "A06", "code": "A06_ICML2025_ValueOfPrediction",
        "title": "The Value of Prediction in Identifying the Worst-Off",
        "authors": "Unai Fischer-Abaigar, Christoph Kern, Juan Carlos Perdomo", "venue": "ICML 2025", "year": 2025,
        "award_status": "ICML 2025 Outstanding Paper", "track": "theory",
        "paper_types": ["theory", "empirical"], "domains": ["statistics", "general"],
        "urls": ["https://arxiv.org/pdf/2501.19334.pdf"], "edition_kind": "arxiv",
    },
    {
        "id": "A07", "code": "A07_ICML2025_MaskedDiffusionOrder",
        "title": "Train for the Worst, Plan for the Best: Understanding Token Ordering in Masked Diffusions",
        "authors": "Jaeyeon Kim, Kulin Shah, Vasilis Kontonis, Sham M. Kakade, Sitan Chen",
        "venue": "ICML 2025", "year": 2025, "award_status": "ICML 2025 Outstanding Paper",
        "track": "generative_vision", "paper_types": ["theory", "generative", "algorithm"], "domains": ["generative", "language"],
        "urls": ["https://arxiv.org/pdf/2502.06768.pdf"], "edition_kind": "arxiv",
    },
    {
        "id": "A08", "code": "A08_ICML2025_ScoreMatchingMissing",
        "title": "Score Matching with Missing Data",
        "authors": "Josh Givens, Song Liu, Henry W. J. Reeve", "venue": "ICML 2025", "year": 2025,
        "award_status": "ICML 2025 Outstanding Paper", "track": "theory",
        "paper_types": ["theory", "algorithm"], "domains": ["statistics", "generative"],
        "urls": ["https://arxiv.org/pdf/2506.00557.pdf"], "edition_kind": "arxiv",
    },
    {
        "id": "A09", "code": "A09_ICLR2026_LostInMultiTurn",
        "title": "LLMs Get Lost In Multi-Turn Conversation",
        "authors": "Philippe Laban, Hiroaki Hayashi, Yingbo Zhou, Jennifer Neville", "venue": "ICLR 2026", "year": 2026,
        "award_status": "ICLR 2026 Outstanding Paper", "track": "llm_rl_empirical",
        "paper_types": ["empirical", "mechanism"], "domains": ["language"],
        "urls": [], "openalex_search": "LLMs Get Lost In Multi-Turn Conversation", "edition_kind": "arxiv",
    },
    {
        "id": "A10", "code": "A10_ICLR2026_PolarExpress",
        "title": "The Polar Express: Optimal Matrix Sign Methods and Their Application to the Muon Algorithm",
        "authors": "Noah Amsel, David Persson, Christopher Musco, Robert Gower", "venue": "ICLR 2026", "year": 2026,
        "award_status": "ICLR 2026 Outstanding Paper Honorable Mention", "track": "theory",
        "paper_types": ["theory", "algorithm"], "domains": ["optimization", "mathematics"],
        "urls": ["https://arxiv.org/pdf/2505.16932.pdf"], "edition_kind": "arxiv",
    },
    {
        "id": "A11", "code": "A11_ICML2026_HighAccSampling",
        "title": "High-Accuracy Sampling for Diffusion Models and Log-Concave Distributions",
        "authors": "Fan Chen, Sinho Chewi, Constantinos Daskalakis, Alexander Rakhlin", "venue": "ICML 2026", "year": 2026,
        "award_status": "ICML 2026 Outstanding Paper", "track": "theory",
        "paper_types": ["theory", "algorithm"], "domains": ["generative", "probability", "optimization"],
        "urls": ["https://arxiv.org/pdf/2602.01338.pdf"], "edition_kind": "arxiv",
    },
    {
        "id": "A12", "code": "A12_ICML2026_HowMuchMemorize",
        "title": "How much do language models memorize?",
        "authors": "John Xavier Morris, Chawin Sitawarin, Narine Kokhlikyan, Chuan Guo, G. Edward Suh, Alexander M Rush, Kamalika Chaudhuri, Saeed Mahloujifar",
        "venue": "ICML 2026", "year": 2026, "award_status": "ICML 2026 Outstanding Paper Honorable Mention",
        "track": "llm_rl_empirical", "paper_types": ["theory", "empirical"], "domains": ["language", "information_theory"],
        "urls": [], "openalex_search": "How much do language models memorize Morris", "edition_kind": "arxiv",
    },
    {
        "id": "A13", "code": "A13_ICML2026_ToGrokGrokking",
        "title": "To Grok Grokking: Provable Grokking in Ridge Regression",
        "authors": "Mingyue Xu, Gal Vardi, Itay Safran", "venue": "ICML 2026", "year": 2026,
        "award_status": "ICML 2026 Outstanding Paper Honorable Mention", "track": "theory",
        "paper_types": ["theory"], "domains": ["optimization", "statistics"],
        "urls": [], "openalex_search": "To Grok Grokking Provable Grokking in Ridge Regression", "edition_kind": "arxiv",
    },
    {
        "id": "A14", "code": "A14_ICML2025_CollabLLM",
        "title": "CollabLLM: From Passive Responders to Active Collaborators",
        "authors": "Shirley Wu, Michel Galley, Baolin Peng, Hao Cheng, Gavin Li, Yao Dou, Weixin Cai, James Zou, Jure Leskovec, Jianfeng Gao",
        "venue": "ICML 2025", "year": 2025, "award_status": "ICML 2025 Outstanding Paper",
        "track": "llm_rl_empirical", "paper_types": ["algorithm", "empirical"], "domains": ["language", "rl"],
        "urls": [], "openalex_search": "CollabLLM From Passive Responders to Active Collaborators", "edition_kind": "arxiv",
    },
    {
        "id": "A15", "code": "A15_ICML2025_RollTheDice",
        "title": "Roll the dice & look before you leap: Going beyond the creative limits of next-token prediction",
        "authors": "Vaishnavh Nagarajan, Chen Henry Wu, Charles Ding, Aditi Raghunathan",
        "venue": "ICML 2025", "year": 2025, "award_status": "ICML 2025 Outstanding Paper",
        "track": "llm_rl_empirical", "paper_types": ["theory", "empirical", "mechanism"], "domains": ["language"],
        "urls": [], "openalex_search": "Roll the dice look before you leap creative limits next-token prediction", "edition_kind": "arxiv",
    },
    # --- Nature / Science AI for Science Open-Access Landmarks ---
    {
        "id": "S01", "code": "S01_Nature2024_AlphaFold3",
        "title": "Accurate structure prediction of biomolecular interactions with AlphaFold 3",
        "authors": "Josh Abramson, Jonas Adler, Jack Dunger, Richard Evans, Tim Green, Alexander Pritzel, Olaf Ronneberger, et al.",
        "venue": "Nature", "year": 2024, "award_status": "Nature 630, 493-500 (2024) Open Access",
        "track": "nature_science_ai4s", "paper_types": ["nature_science_ai4s", "architecture", "generative"],
        "domains": ["ai_for_science", "generative"], "pmcid": "PMC11168924", "urls": [], "edition_kind": "journal",
    },
    {
        "id": "S02", "code": "S02_Nature2024_AlphaGeometry",
        "title": "Solving olympiad geometry without human demonstrations",
        "authors": "Trieu H. Trinh, Yuhuai Wu, Quoc V. Le, He He, Thang Luong",
        "venue": "Nature", "year": 2024, "award_status": "Nature 625, 476-482 (2024) Open Access",
        "track": "nature_science_ai4s", "paper_types": ["nature_science_ai4s", "algorithm"],
        "domains": ["ai_for_science", "mathematics", "language"], "pmcid": "PMC10794143", "urls": [], "edition_kind": "journal",
    },
    {
        "id": "S03", "code": "S03_Nature2024_FunSearch",
        "title": "Mathematical discoveries from program search with large language models",
        "authors": "Bernardino Romera-Paredes, Mohammadamin Barekatain, Alexander Novikov, Matej Balog, M. Pawan Kumar, Emilien Dupont, Francisco J. R. Ruiz, Jordan S. Ellenberg, Pengming Wang, Omar Fawzi, Pushmeet Kohli, Alhussein Fawzi",
        "venue": "Nature", "year": 2024, "award_status": "Nature 625, 468-475 (2024) Open Access",
        "track": "nature_science_ai4s", "paper_types": ["nature_science_ai4s", "algorithm"],
        "domains": ["ai_for_science", "mathematics", "language"], "pmcid": "PMC10794145", "urls": [], "edition_kind": "journal",
    },
    {
        "id": "S04", "code": "S04_Nature2025_GenCast",
        "title": "Probabilistic weather forecasting with machine learning",
        "authors": "Ilan Price, Alvaro Sanchez-Gonzalez, Ferran Alet, Tom R. Andersson, Andrew El-Kadi, Dominic Masters, Timo Ewalds, Jacklynn Stott, Shakir Mohamed, Peter Battaglia, Remi Lam, Matthew Willson",
        "venue": "Nature", "year": 2025, "award_status": "Nature 637, 84-90 (2025) Open Access",
        "track": "nature_science_ai4s", "paper_types": ["nature_science_ai4s", "generative"],
        "domains": ["ai_for_science", "generative"], "urls": ["https://www.nature.com/articles/s41586-024-08252-9.pdf", "https://arxiv.org/pdf/2312.15796.pdf"], "edition_kind": "journal",
    },
    {
        "id": "S05", "code": "S05_Nature2025_Aurora",
        "title": "A foundation model for the Earth system",
        "authors": "Cristian Bodnar, Wessel P. Bruinsma, Ana Lucic, Megan Stanley, Anna Allen, Johannes Brandstetter, Patrick Garvan, Maik Riechert, Jonathan A. Weyn, Haiyu Dong, Jayesh K. Gupta, Kit Thambiratnam, Alexander T. Archibald, Chun-Chieh Wu, Elizabeth Heider, Max Welling, Richard E. Turner, Paris Perdikaris",
        "venue": "Nature", "year": 2025, "award_status": "Nature 641, 1180-1187 (2025) Open Access",
        "track": "nature_science_ai4s", "paper_types": ["nature_science_ai4s", "architecture"],
        "domains": ["ai_for_science"], "urls": ["https://arxiv.org/pdf/2405.13063.pdf"], "edition_kind": "arxiv",
    },
    {
        "id": "S06", "code": "S06_Nature2025_MatterGen",
        "title": "A generative model for inorganic materials design",
        "authors": "Claudio Zeni, Robert Pinsler, Daniel Zugner, Andrew Fowler, Matthew Horton, Xiang Fu, Zilong Wang, Aliaksandra Shysheya, Jonathan Crabbe, Shoko Ueda, Roberto Sordillo, Lixin Sun, Jake Smith, Bichlien Nguyen, Hannes Schulz, Sarah Lewis, Chin-Wei Huang, Ziheng Lu, Yichi Zhou, Han Yang, Hongxia Hao, Jielan Li, Chunlei Yang, Wenjie Li, Ryota Tomioka, Tian Xie",
        "venue": "Nature", "year": 2025, "award_status": "Nature 639, 624-632 (2025) Open Access",
        "track": "nature_science_ai4s", "paper_types": ["nature_science_ai4s", "generative"],
        "domains": ["ai_for_science", "generative"], "urls": ["https://arxiv.org/pdf/2312.03687.pdf"], "edition_kind": "arxiv",
    },
    {
        "id": "S07", "code": "S07_Nature2023_GNoME",
        "title": "Scaling deep learning for materials discovery",
        "authors": "Amil Merchant, Simon Batzner, Samuel S. Schoenholz, Muratahan Aykol, Gowoon Cheon, Ekin Dogus Cubuk",
        "venue": "Nature", "year": 2023, "award_status": "Nature 624, 80-85 (2023) Open Access",
        "track": "nature_science_ai4s", "paper_types": ["nature_science_ai4s", "empirical"],
        "domains": ["ai_for_science"], "pmcid": "PMC10700131", "urls": [], "edition_kind": "journal",
    },
    {
        "id": "S08", "code": "S08_Science2025_ESM3",
        "title": "Simulating 500 million years of evolution with a language model",
        "authors": "Thomas Hayes, Roshan Rao, Halil Akin, Nicholas J. Sofroniew, Deniz Oktay, Zeming Lin, et al.",
        "venue": "Science", "year": 2025, "award_status": "Science (2025) / bioRxiv Open Preprint",
        "track": "nature_science_ai4s", "paper_types": ["nature_science_ai4s", "generative", "architecture"],
        "domains": ["ai_for_science", "generative"], "urls": ["https://www.biorxiv.org/content/10.1101/2024.07.01.600583v1.full.pdf"],
        "edition_kind": "biorxiv",
    },
    {
        "id": "S09", "code": "S09_Science2024_Evo",
        "title": "Sequence modeling and design from molecular to genome scale with Evo",
        "authors": "Eric Nguyen, Michael Poli, Matthew G. Durrant, Brian Kang, Dhruva Katrekar, David B. Li, et al.",
        "venue": "Science", "year": 2024, "award_status": "Science 386, eado9336 (2024) / bioRxiv Open Preprint",
        "track": "nature_science_ai4s", "paper_types": ["nature_science_ai4s", "architecture"],
        "domains": ["ai_for_science", "language"],
        "urls": ["https://www.biorxiv.org/content/10.1101/2024.02.27.582234v2.full.pdf"], "edition_kind": "biorxiv",
    },
]


def _fetch_bytes(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/pdf,*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _title_matches_p1(title: str, p1_text: str) -> bool:
    stop = {"with", "from", "into", "that", "this", "their", "models", "model", "learning", "large", "language"}
    t_words = [w for w in re.findall(r"[a-z]{4,}", title.lower()) if w not in stop]
    if not t_words:
        t_words = re.findall(r"[a-z]{3,}", title.lower())
    p1_low = p1_text.lower()
    hits = sum(1 for w in t_words if w in p1_low)
    return hits >= max(1, min(2, len(t_words)))


def _download_pmc_oa(pmcid: str, dest: Path) -> str | None:
    try:
        xml = _fetch_bytes(f"https://www.ncbi.nlm.nih.gov/pmc/utils/oa/oa.fcgi?id={pmcid}", timeout=25).decode("utf-8", errors="ignore")
    except Exception as exc:
        print(f"    [pmc err] {pmcid}: {exc}")
        return None
    pdf_m = re.search(r'format="pdf"[^>]*href="([^"]+)"', xml)
    tgz_m = re.search(r'format="tgz"[^>]*href="([^"]+)"', xml)
    if pdf_m:
        u = pdf_m.group(1).replace("ftp://", "https://")
        try:
            raw = _fetch_bytes(u)
            if raw.startswith(b"%PDF") and len(raw) > 20_000:
                dest.write_bytes(raw)
                return u
        except Exception as exc:
            print(f"    [pmc pdf err] {u}: {exc}")
    if tgz_m:
        u = tgz_m.group(1).replace("ftp://", "https://")
        try:
            raw = _fetch_bytes(u, timeout=90)
            with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tf:
                pdfs = [m for m in tf.getmembers() if m.name.lower().endswith(".pdf") and "moesm" not in m.name.lower() and "supp" not in m.name.lower()]
                if pdfs:
                    pdfs.sort(key=lambda m: -m.size)
                    fobj = tf.extractfile(pdfs[0])
                    if fobj:
                        pdf_raw = fobj.read()
                        if pdf_raw.startswith(b"%PDF") and len(pdf_raw) > 20_000:
                            dest.write_bytes(pdf_raw)
                            return u
        except Exception as exc:
            print(f"    [pmc tgz err] {u}: {exc}")
    return None


def _lookup_openalex_pdfs(title_query: str) -> list[str]:
    urls: list[str] = []
    try:
        q = urllib.parse.quote(title_query)
        raw = _fetch_bytes(f"https://api.openalex.org/works?search={q}&per-page=3", timeout=25)
        data = json.loads(raw.decode("utf-8", errors="ignore"))
        for w in data.get("results") or []:
            w_title = w.get("title") or ""
            if not _title_matches_p1(title_query, w_title):
                continue
            locs = [w.get("best_oa_location") or {}, *(w.get("locations") or [])]
            for loc in locs:
                if not isinstance(loc, dict):
                    continue
                lu = loc.get("landing_page_url") or ""
                pu = loc.get("pdf_url") or ""
                m_ax = re.search(r"arxiv\.org/(?:abs|pdf)/([0-9]+\.[0-9]+)", lu + " " + pu)
                if m_ax:
                    urls.append(f"https://arxiv.org/pdf/{m_ax.group(1)}.pdf")
                if pu and pu.startswith("http"):
                    urls.append(pu)
    except Exception as exc:
        print(f"    [openalex err] {title_query}: {exc}")
    # Also try arXiv direct title search
    try:
        q2 = urllib.parse.quote(title_query)
        xml = _fetch_bytes(f"https://export.arxiv.org/api/query?search_query=all:{q2}&max_results=3", timeout=25).decode("utf-8", errors="ignore")
        for entry in re.findall(r"<entry>(.*?)</entry>", xml, re.S):
            tm = re.search(r"<title>(.*?)</title>", entry, re.S)
            im = re.search(r"<id>https?://arxiv\.org/abs/([^<]+)</id>", entry)
            if tm and im and _title_matches_p1(title_query, tm.group(1)):
                urls.append(f"https://arxiv.org/pdf/{im.group(1).strip()}.pdf")
    except Exception:
        pass
    return list(dict.fromkeys(urls))


def main() -> None:
    SCRATCH_DIR.mkdir(parents=True, exist_ok=True)

    results: list[dict] = []
    for c in CANDIDATES:
        out_pdf = SCRATCH_DIR / f"{c['code']}.pdf"
        used_url = ""
        if out_pdf.is_file() and out_pdf.stat().st_size > 20_000:
            doc = pymupdf.open(str(out_pdf))
            p1_ok = _title_matches_p1(c["title"], doc[0].get_text("text")[:1500] if len(doc) else "")
            doc.close()
            if not p1_ok:
                out_pdf.unlink(missing_ok=True)
            else:
                used_url = (c.get("urls") or [""])[0]

        if not out_pdf.is_file():
            if c.get("pmcid"):
                u = _download_pmc_oa(c["pmcid"], out_pdf)
                if u:
                    used_url = u
            if not out_pdf.is_file():
                urls = list(c.get("urls") or [])
                if c.get("openalex_search"):
                    urls.extend(_lookup_openalex_pdfs(c["openalex_search"]))
                for u in dict.fromkeys(urls):
                    try:
                        raw = _fetch_bytes(u)
                        if not raw.startswith(b"%PDF") or len(raw) < 20_000:
                            continue
                        out_pdf.write_bytes(raw)
                        doc = pymupdf.open(str(out_pdf))
                        p1 = doc[0].get_text("text")[:1800] if len(doc) else ""
                        doc.close()
                        if _title_matches_p1(c["title"], p1):
                            used_url = u
                            time.sleep(0.35)
                            break
                        out_pdf.unlink(missing_ok=True)
                    except Exception:
                        continue

        if not out_pdf.is_file():
            print(f"  [MISS] {c['code']}: {c['title']}")
            continue

        raw = out_pdf.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        doc = pymupdf.open(str(out_pdf))
        pages = len(doc)
        p1 = doc[0].get_text("text")[:1800] if pages else ""
        doc.close()
        p1_ok = _title_matches_p1(c["title"], p1)
        if not p1_ok:
            print(f"  [REJECT-MISMATCH] {c['code']}: p1={p1[:100]!r}")
            out_pdf.unlink(missing_ok=True)
            continue

        actual_edition = c["edition_kind"]
        if "arxiv.org" in used_url:
            actual_edition = "arxiv"
        elif "biorxiv.org" in used_url:
            actual_edition = "biorxiv"
        elif "ncbi.nlm.nih.gov" in used_url or "nature.com" in used_url:
            actual_edition = "journal"

        rec = {
            **{k: v for k, v in c.items() if k not in ("urls", "openalex_search")},
            "source_url": used_url or (f"https://pmc.ncbi.nlm.nih.gov/articles/{c['pmcid']}/" if c.get("pmcid") else ""),
            "edition_kind": actual_edition,
            "pdf_path": str(out_pdf),
            "pdf_sha256": sha,
            "pdf_pages": pages,
            "first_page_title_verified": True,
        }
        results.append(rec)
        print(f"  [OK] {c['id']} ({actual_edition:8s}, {pages:3d}p, sha={sha[:10]}) {c['title'][:62]}")

    MANIFEST_OUT.write_text(json.dumps({"count": len(results), "papers": results}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nVERIFIED_NEW_CLASSICS={len(results)}/{len(CANDIDATES)} -> {MANIFEST_OUT}")


if __name__ == "__main__":
    main()
