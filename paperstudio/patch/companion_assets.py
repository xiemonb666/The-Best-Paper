"""Compare literal source graphics with the objects painted in a companion PDF."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from hashlib import sha256
from pathlib import PurePosixPath
import posixpath
import re

from paperstudio.ingest.latex import _argument
from paperstudio.ingest.pdf import _pymupdf
from paperstudio.models import ProjectState

_GRAPHIC = re.compile(r"\\includegraphics\*?(?![A-Za-z@])")
_EXTENSIONS = (".pdf", ".png", ".jpg", ".jpeg", ".eps", ".svg")


def _graphics(state: ProjectState):
    """Read only active parser nodes, never the host filesystem."""
    files = {f.path: f for f in state.files}
    locations = {f.id: posixpath.dirname(f.path) for f in state.files}
    search = []
    for node in state.nodes:
        if node.type in {"comment", "code"} or node.metadata.get("macro"):
            continue
        if node.metadata.get("command") == "graphicspath":
            search = re.findall(r"\{([^{}\\]+)\}", node.text)
        names = node.metadata.get("includegraphics", [])
        direct = _GRAPHIC.match(node.text)
        if direct and not names and (arg := _argument(node.text, direct.end())):
            names = [arg[0]]
        for raw in names:
            name = raw.strip().strip('"')
            prefixes = ("", locations.get(node.anchor.source_file_id, ""), *search)
            extensions = ("",) if PurePosixPath(name).suffix else _EXTENSIONS
            candidates = (posixpath.normpath(posixpath.join(prefix, name + suffix))
                          for prefix in prefixes for suffix in extensions)
            asset = next((files[p] for p in candidates if p in files), None)
            yield asset


def _raster_key(fitz, pix) -> str:
    """Hash decoded pixels with dimensions, independent of the container format."""
    if pix.alpha:
        pix = fitz.Pixmap(pix, 0)
    if pix.colorspace and pix.colorspace.n != 3:
        pix = fitz.Pixmap(fitz.csRGB, pix)
    digest = sha256(f"{pix.width},{pix.height},{pix.n}:".encode())
    digest.update(pix.samples)
    return digest.hexdigest()


def _painted_assets(fitz, pdf: bytes, *, raster: bool) -> tuple[dict, dict]:
    forms, images = defaultdict(set), defaultdict(set)
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        image_keys = {}
        for page in doc:
            # Reading the resource dictionary alone would count unused figures.
            # Include nested wrapper forms only when reached through a Do.
            children = defaultdict(list)
            for xref, name, invoker, _ in page.get_xobjects():
                children[invoker].append((xref, name))
            stack = [(0, page.read_contents())]
            visited = set()
            while stack:
                invoker, stream = stack.pop()
                for xref, name in children[invoker]:
                    if xref in visited or not re.search(
                        rb"/" + re.escape(name.encode()) + rb"\s+Do\b", stream
                    ):
                        continue
                    visited.add(xref)
                    content = doc.xref_stream(xref)
                    if content and content.strip():
                        forms[sha256(content.strip()).hexdigest()].add(page.number + 1)
                        stack.append((xref, content))
            if raster:
                for image in page.get_image_info(xrefs=True):
                    xref = image["xref"]
                    if not xref:
                        continue
                    if xref not in image_keys:
                        image_keys[xref] = _raster_key(fitz, fitz.Pixmap(doc, xref))
                    images[image_keys[xref]].add(page.number + 1)
    return forms, images


def _source_key(fitz, data: bytes, suffix: str) -> str | None:
    if suffix == ".pdf":
        with fitz.open(stream=data, filetype="pdf") as doc:
            if len(doc) != 1:
                return None  # A multi-page asset requires an explicit page selection.
            content = doc[0].read_contents().strip()
            return sha256(content).hexdigest() if content else None
    if suffix in {".png", ".jpg", ".jpeg"}:
        return _raster_key(fitz, fitz.Pixmap(data))
    return None


def compare_graphics(state: ProjectState, pdf: bytes, objects: Mapping[str, bytes] | None) -> dict:
    """Report comparable graphics separately from unreadable or transformed inputs."""
    files = list(_graphics(state)) if state.project.format == "latex" else []
    assets = {f.id: f for f in files if f is not None}
    missing = sum(f is None for f in files)
    records = []
    result = {"referenced": len(assets) + missing, "unresolved": missing,
              "matched": 0, "mismatch": 0, "unverified": missing, "assets": records}
    if not assets:
        return result
    fitz = _pymupdf()
    candidates = []
    for item in assets.values():
        record = {"source_sha256": item.sha256, "status": "unverified", "pages": []}
        records.append(record)
        data = objects.get(item.id, objects.get(item.path)) if objects is not None else None
        if not fitz or not isinstance(data, bytes) or sha256(data).hexdigest() != item.sha256:
            continue
        suffix = PurePosixPath(item.path).suffix.casefold()
        try:
            key = _source_key(fitz, data, suffix)
            if key is None:
                continue
            embedded_images = {}
            if suffix == ".pdf":
                _, embedded_images = _painted_assets(fitz, data, raster=True)
        except Exception:
            continue  # An unreadable asset supplies no positive evidence.
        record["kind"] = "pdf_content_stream" if suffix == ".pdf" else "decoded_pixels"
        record["content_sha256"] = key
        candidates.append((record, key, embedded_images))
    if candidates:
        try:
            raster = any(images or record["kind"] == "decoded_pixels" for record, _, images in candidates)
            forms, images = _painted_assets(fitz, pdf, raster=raster)
        except Exception:
            forms, images = {}, {}
        for record, key, embedded in candidates:
            observed = forms if record["kind"] == "pdf_content_stream" else images
            pages = set(observed.get(key, ()))
            for image_key in embedded:
                pages.intersection_update(images.get(image_key, ()))
            if pages:
                record.update(status="matched", pages=sorted(pages))
            elif observed:
                # A stream discrepancy alone cannot establish why it changed.
                record["status"] = "mismatch"
    for record in records:
        result[record["status"]] += 1
    return result
