"""Extract inspectable PDF content without searching binary stream bodies."""

from __future__ import annotations

from collections.abc import Iterator
from io import BytesIO
import re
from typing import Literal
from xml.etree import ElementTree
import zlib

from pypdf import PdfReader
from pypdf.errors import PdfReadError
from pypdf.generic import (
    ArrayObject,
    ByteStringObject,
    ContentStream,
    DictionaryObject,
    StreamObject,
    TextStringObject,
)

_Part = tuple[Literal["text", "metadata", "creator", "file"], str, str | bytes]


def _stream_data(stream: StreamObject) -> bytes:
    if not isinstance(stream, StreamObject):
        raise PdfReadError("Expected a PDF stream")
    data = stream.get_data()
    # pypdf can silently salvage partial Flate data even in strict mode. Verify
    # simple Flate streams against their end marker and checksum. Never call
    # this on image resources. The library does not expose encoded bytes publicly.
    if stream.get("/Filter") in ("/FlateDecode", "/Fl") and "/DecodeParms" not in stream:
        decoder = zlib.decompressobj()
        if decoder.decompress(stream._data, len(data) + 1) != data or not decoder.eof:
            raise PdfReadError("Incomplete Flate stream")
    return data


def _embedded_files(spec: DictionaryObject) -> Iterator[_Part]:
    """A file specification may carry different streams for different platforms."""
    streams = spec["/EF"]
    if not isinstance(streams, DictionaryObject) or not streams:
        raise PdfReadError("Invalid embedded file dictionary")
    seen = set()
    for key in streams:
        stream = streams[key]
        if not isinstance(stream, StreamObject):
            raise PdfReadError("Invalid embedded file stream")
        filename = next((spec[k] for k in (key, "/UF", "/F") if k in spec), None)
        if not isinstance(filename, TextStringObject) or not filename:
            raise PdfReadError("Missing embedded filename")
        marker = (id(stream), filename)
        if marker not in seen:
            seen.add(marker)
            yield "file", str(filename), _stream_data(stream)


def _appearance(obj, label: str, seen: set[int]) -> Iterator[_Part]:
    """Read /AP states and nested form XObjects, without interpreting pixels as text."""
    obj = obj.get_object()
    if not isinstance(obj, DictionaryObject):
        raise PdfReadError("Invalid appearance reference")
    if id(obj) in seen:
        return
    seen.add(id(obj))
    if not isinstance(obj, StreamObject):
        for ref in obj.values():
            yield from _appearance(ref, label, seen)
        return
    if obj.get("/Subtype") == "/Image":
        return
    data = _stream_data(obj)
    # Literal text and comments can carry paths even without a text operator.
    # Inline image data must only be consumed by the PDF content parser.
    if not re.search(rb"(?:^|\s)BI(?:\s|/)", data):
        yield "text", label, data
    text = []
    for operands, operator in ContentStream(obj, None).operations:
        if operator not in (b"Tj", b"TJ", b"'", b'"') or not operands:
            continue
        pieces = operands[-1] if operator == b"TJ" else [operands[-1]]
        for piece in pieces:
            if isinstance(piece, TextStringObject):
                text.append(str(piece))
            elif isinstance(piece, ByteStringObject):
                yield "text", label, bytes(piece)
    if text:
        yield "text", label, "".join(text)
    if "/Resources" in obj and "/XObject" in obj["/Resources"]:
        for ref in obj["/Resources"]["/XObject"].values():
            child = ref.get_object()
            if not isinstance(child, StreamObject):
                raise PdfReadError("Invalid appearance resource")
            if child.get("/Subtype") == "/Form":
                yield from _appearance(child, label, seen)


def _fields(obj, label: str, seen: set[int]) -> Iterator[_Part]:
    """Walk annotation actions, form fields and file name trees, including cycles."""
    obj = obj.get_object()
    if obj is None:
        raise PdfReadError("Broken PDF reference")
    if isinstance(obj, (TextStringObject, ByteStringObject)):
        yield "text", label, obj
        return
    if id(obj) in seen or isinstance(obj, StreamObject):
        return
    if isinstance(obj, ArrayObject):
        seen.add(id(obj))
        for value in obj:
            yield from _fields(value, label, seen)
    elif isinstance(obj, DictionaryObject):
        # Destinations and annotation /P references point back to the page tree.
        if obj.get("/Type") in ("/Page", "/Pages", "/Catalog"):
            return
        seen.add(id(obj))
        if obj.get("/Subtype") == "/FileAttachment" and (
            "/FS" not in obj or not isinstance(obj["/FS"], DictionaryObject) or "/EF" not in obj["/FS"]
        ):
            raise PdfReadError("Unreadable file attachment")
        for key, value in obj.items():
            if key == "/EF":
                yield from _embedded_files(obj)
            elif key == "/EmbeddedFiles":
                yield from _name_tree(obj[key], set(), seen)
            elif key == "/JS" and isinstance(obj[key], StreamObject):
                yield "text", label, _stream_data(obj[key])
            elif key == "/AP":
                yield from _appearance(value, label, set())
            else:
                yield from _fields(value, label, seen)


def _name_tree(node, visited: set[int], seen: set[int]) -> Iterator[_Part]:
    """Reject incomplete attachment trees instead of silently skipping their members."""
    if not isinstance(node, DictionaryObject) or id(node) in visited:
        raise PdfReadError("Invalid attachment tree")
    visited.add(id(node))
    if ("/Kids" in node) == ("/Names" in node):
        raise PdfReadError("Invalid attachment tree node")
    if "/Kids" in node:
        for child in node["/Kids"]:
            yield from _name_tree(child.get_object(), visited, seen)
    else:
        names = node["/Names"]
        if not isinstance(names, ArrayObject) or len(names) % 2:
            raise PdfReadError("Invalid attachment name array")
        for name, ref in zip(names[::2], names[1::2]):
            yield from _fields(name, "EmbeddedFiles", seen)
            spec = ref.get_object()
            if not isinstance(spec, DictionaryObject) or "/EF" not in spec:
                raise PdfReadError("Missing embedded file")
            yield from _fields(spec, "EmbeddedFiles", seen)


def _metadata(reader: PdfReader, root: DictionaryObject) -> Iterator[_Part]:
    for key, ref in (reader.metadata or {}).items():
        value = ref.get_object()
        label = str(key).removeprefix("/")
        if value is None or isinstance(value, (DictionaryObject, ArrayObject)):
            raise PdfReadError("Invalid document information field")
        yield "metadata", label, value if isinstance(value, bytes) else str(value)
    if "/Metadata" in root:
        xml = _stream_data(root["/Metadata"])
        yield "text", "Metadata", xml
        for element in ElementTree.fromstring(xml).iter():
            if element.tag.rsplit("}", 1)[-1] == "creator":
                yield "creator", "Metadata", " ".join(" ".join(element.itertext()).split())


def iter_pdf_parts(data: bytes) -> Iterator[_Part]:
    """Yield (kind, locator suffix or member name, content). Parsing failures propagate."""
    # Even strict readers can recover a partially written EOF marker.
    if not data.rstrip().endswith(b"%%EOF"):
        raise PdfReadError("Missing PDF end marker")
    reader = PdfReader(BytesIO(data), strict=True)
    if reader.is_encrypted:
        raise PdfReadError("Encrypted PDF")
    root = reader.trailer["/Root"]
    if root.get("/Type") != "/Catalog" or root["/Pages"]["/Count"] != len(reader.pages):
        raise PdfReadError("Invalid PDF page tree")
    yield from _metadata(reader, root)

    seen: set[int] = set()
    for number, page in enumerate(reader.pages, 1):
        if "/Contents" in page:
            contents = page["/Contents"]
            streams = contents if isinstance(contents, ArrayObject) else [contents]
            for ref in streams:
                _stream_data(ref.get_object())
        yield "text", f"Page{number}", page.extract_text() or ""
        if "/Annots" in page:
            if not isinstance(page["/Annots"], ArrayObject):
                raise PdfReadError("Invalid annotation array")
            for index, annotation in enumerate(page["/Annots"], 1):
                if not isinstance(annotation.get_object(), DictionaryObject):
                    raise PdfReadError("Invalid annotation")
                yield from _fields(annotation, f"Page{number}.Annotation{index}", seen)
        if "/AF" in page:
            yield from _fields(page["/AF"], f"Page{number}.AF", seen)
    for key in ("/Names", "/AF", "/AcroForm", "/OpenAction", "/AA", "/Outlines"):
        if key in root:
            yield from _fields(root[key], key[1:], seen)
