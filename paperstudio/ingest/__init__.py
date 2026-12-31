"""Read an immutable source bundle and build a span-indexed manuscript."""

from pathlib import Path

from paperstudio.models import IngestResult

from .bundle import open_tex_bundle
from .common import SourceMap
from .latex import ingest_latex
from .markdown import ingest_markdown

__all__ = ["SourceMap", "ingest", "ingest_latex", "ingest_markdown", "open_tex_bundle"]


def ingest(path: str | Path, *, compare_path: str | Path | None = None,
           render_dir: str | Path | None = None) -> IngestResult:
    path = Path(path).resolve(strict=True)
    if compare_path is not None and (path.is_dir() or path.suffix.lower() != ".pdf"):
        raise ValueError("Comparison requires PDF inputs")
    if path.is_dir() or path.suffix.lower() in {".tex", ".ltx"}:
        return ingest_latex(path)
    if path.suffix.lower() in {".md", ".markdown", ".txt"}:
        return ingest_markdown(path)
    if path.suffix.lower() == ".pdf":
        from .pdf import ingest_pdf

        return ingest_pdf(path, compare_path=compare_path, render_dir=render_dir)
    raise ValueError(f"Unsupported manuscript format: {path.suffix}")
