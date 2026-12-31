"""Prepare uncompressed full-PDF text + rendered figure/key page PNGs for all 130+ v8.0 corpus classics.

Each paper gets an isolated read-only dossier workspace under:
`<PAPERSTUDIO_CORPUS_CACHE>/v8_close_read_work/<work_id>/`
containing:
- `meta.json`: exact Work/Edition/SHA-256 identity & figure-page index
- `full_text.txt`: ALL pages with `[PAGE k]` markers (zero truncation!)
- `pages/pXXX.png`: rendered page 1 + figure-bearing pages for multimodal visual inspection
"""

from __future__ import annotations
import os

import json
import re
from pathlib import Path

import pymupdf

SCRATCH_ROOT = Path(os.environ.get("PAPERSTUDIO_CORPUS_CACHE", str(Path(__file__).resolve().parents[2] / "_exemplar_cache_scratch")))
QUEUE_PATH = SCRATCH_ROOT / "v8_deep_read_queue.json"
WORK_ROOT = SCRATCH_ROOT / "v8_close_read_work"
_FIG_RE = re.compile(r"(?:^|\n)\s*(?:Figure|Fig\.?)\s+(?:\d+|[IVX]{1,4})\s*(?:[:.|—–\-]|\s+[A-Z(])")


def main() -> None:
    q = json.loads(QUEUE_PATH.read_text(encoding="utf-8"))
    papers = q["papers"]
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    prepared = 0
    total_pages = 0
    total_imgs = 0

    for item in papers:
        wid = item["work_id"]
        pdf_path = Path(item["pdf_path"])
        if not pdf_path.is_file():
            continue
        pdir = WORK_ROOT / wid
        pages_dir = pdir / "pages"
        meta_path = pdir / "meta.json"
        txt_path = pdir / "full_text.txt"
        if meta_path.is_file() and txt_path.is_file():
            m = json.loads(meta_path.read_text(encoding="utf-8"))
            if m.get("pdf_sha256") == item["pdf_sha256"]:
                prepared += 1
                total_pages += m.get("pdf_pages", 0)
                total_imgs += len(m.get("rendered_images", []))
                continue

        pdir.mkdir(parents=True, exist_ok=True)
        pages_dir.mkdir(parents=True, exist_ok=True)
        doc = pymupdf.open(str(pdf_path))
        n_pages = len(doc)
        chunks: list[str] = []
        fig_pages: list[int] = []
        for idx in range(n_pages):
            pg_num = idx + 1
            txt = doc[idx].get_text("text") or ""
            chunks.append(f"===== [PAGE {pg_num} / {n_pages}] =====\n{txt.strip()}\n")
            if _FIG_RE.search(txt) and pg_num <= max(15, n_pages // 2 + 4):
                fig_pages.append(pg_num)

        txt_path.write_text("\n".join(chunks), encoding="utf-8")

        # Render Page 1 + first 3 figure-bearing pages cleanly at 1.4x DPI for visual inspection
        render_targets = list(dict.fromkeys([1, *fig_pages[:4]]))[:5]
        rendered_images: list[str] = []
        for pg_num in render_targets:
            if 1 <= pg_num <= n_pages:
                img_path = pages_dir / f"p{pg_num:03d}.png"
                pix = doc[pg_num - 1].get_pixmap(matrix=pymupdf.Matrix(1.4, 1.4), alpha=False)
                pix.save(str(img_path))
                rendered_images.append(str(img_path))
        doc.close()

        meta = {
            **item,
            "pdf_pages": n_pages,
            "full_text_chars": txt_path.stat().st_size,
            "full_text_path": str(txt_path),
            "figure_pages_detected": fig_pages,
            "rendered_images": rendered_images,
        }
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        prepared += 1
        total_pages += n_pages
        total_imgs += len(rendered_images)

    print(f"PREPARED_CORPUS_PACKETS: papers={prepared}/{len(papers)}, total_pages={total_pages}, rendered_figure_pages={total_imgs}")


if __name__ == "__main__":
    main()
