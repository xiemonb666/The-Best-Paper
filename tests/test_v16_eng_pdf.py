"""In-memory documents exercising the anonymous export scanner's PDF boundary."""

from base64 import a85decode
from io import BytesIO
import zlib

from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    EncodedStreamObject,
    NameObject,
    NumberObject,
    TextStringObject,
)
import pytest

from paperstudio.release._pdf_scan import iter_pdf_parts
from paperstudio.release.anonymity import scan_export_bytes


def _document():
    writer = PdfWriter()
    writer.add_blank_page(width=400, height=400)
    return writer


def _bytes(writer):
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def _path():
    return "/".join(("", "home", "example", "draft.tex"))


def _scan(writer):
    return scan_export_bytes("draft.pdf", _bytes(writer))


@pytest.mark.parametrize("key", ["Title", "Author", "Creator", "Producer", "Subject", "Keywords"])
def test_info_metadata_has_a_field_locator_and_path_precedes_author_policy(key):
    writer = _document()
    writer.add_metadata({"/" + key: "Résumé — " + _path()})
    result = _scan(writer)
    assert (result["status"], result["reason"], result["at"]) == (
        "BLOCK", "LOCAL_PATH", "draft.pdf#" + key,
    )
    assert _path() not in repr(result)


def test_visible_text_on_later_page_is_scanned_after_decoding():
    writer = _document()
    page = writer.add_blank_page(width=400, height=400)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
    })
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 30 40 Td (" + _path().encode() + b") Tj ET")
    page.replace_contents(content.flate_encode())
    assert _path().encode() not in _bytes(writer)
    result = _scan(writer)
    assert result["status"] == "BLOCK" and result["at"] == "draft.pdf#Page2"


def test_annotation_action_and_backreference_are_inspected_structurally():
    writer = _document()
    action = DictionaryObject({
        NameObject("/S"): NameObject("/URI"),
        NameObject("/URI"): TextStringObject("file://" + _path()),
    })
    annotation = DictionaryObject({
        NameObject("/Type"): NameObject("/Annot"),
        NameObject("/Subtype"): NameObject("/Link"),
        NameObject("/P"): writer.pages[0].indirect_reference,
        NameObject("/A"): writer._add_object(action),
    })
    writer.pages[0][NameObject("/Annots")] = writer._add_object(
        ArrayObject([writer._add_object(annotation)])
    )
    result = _scan(writer)
    assert result["status"] == "BLOCK"
    assert result["at"] == "draft.pdf#Page1.Annotation1"


@pytest.mark.parametrize("filter_name", ["/FlateDecode", "/ASCII85Decode"])
def test_path_like_bytes_in_filtered_image_do_not_affect_scan(filter_name):
    writer = _document()
    image = EncodedStreamObject()
    if filter_name == "/FlateDecode":
        pixels = b"% " + _path().encode() + b"\n"
        encoded = zlib.compress(pixels, level=0)
    else:
        encoded = b"%Z:" + bytes([92]) + b"ab0123~>"
        pixels = a85decode(encoded, adobe=True)
    image._data = encoded
    image.update({
        NameObject("/Type"): NameObject("/XObject"),
        NameObject("/Subtype"): NameObject("/Image"),
        NameObject("/Filter"): NameObject(filter_name),
        NameObject("/ColorSpace"): NameObject("/DeviceGray"),
        NameObject("/Height"): NumberObject(1),
        NameObject("/Width"): NumberObject(len(pixels)),
        NameObject("/BitsPerComponent"): NumberObject(8),
    })
    page = writer.pages[0]
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/XObject"): DictionaryObject({NameObject("/I"): writer._add_object(image)}),
    })
    content = DecodedStreamObject()
    content.set_data(b"q 100 0 0 100 20 20 cm /I Do Q")
    page.replace_contents(content)
    assert encoded in _bytes(writer)
    assert _scan(writer)["status"] == "PASS"


def test_embedded_pdf_is_scanned_recursively_and_broken_members_hold():
    inner = _document()
    inner.add_metadata({"/Subject": _path()})
    for member, status, at in (
        (_bytes(inner), "BLOCK", "draft.pdf!notes.pdf#Subject"),
        (b"%PDF-1.7\n", "HOLD", "draft.pdf!notes.pdf"),
        (_bytes(_document()), "PASS", "draft.pdf"),
    ):
        writer = _document()
        writer.add_attachment("notes.pdf", member)
        result = _scan(writer)
        assert (result["status"], result["at"]) == (status, at)


@pytest.mark.parametrize("container", ["association", "annotation"])
def test_embedded_files_outside_the_document_name_tree(container):
    writer = _document()
    stream = DecodedStreamObject()
    stream.set_data(_path().encode())
    spec = DictionaryObject({
        NameObject("/Type"): NameObject("/Filespec"),
        NameObject("/F"): TextStringObject("note.txt"),
        NameObject("/EF"): DictionaryObject({NameObject("/F"): writer._add_object(stream.flate_encode())}),
    })
    page = writer.pages[0]
    if container == "association":
        page[NameObject("/AF")] = ArrayObject([writer._add_object(spec)])
    else:
        annotation = DictionaryObject({
            NameObject("/Subtype"): NameObject("/FileAttachment"),
            NameObject("/FS"): writer._add_object(spec),
        })
        page[NameObject("/Annots")] = ArrayObject([annotation])
    assert ("file", "note.txt", _path().encode()) in list(iter_pdf_parts(_bytes(writer)))
    assert _scan(writer)["status"] == "BLOCK"


def test_xmp_creator_is_not_mistaken_for_creator_software():
    writer = _document()
    writer.add_metadata({"/Creator": "Typesetter"})
    metadata = DecodedStreamObject()
    metadata.set_data(b'<data xmlns:dc="urn:example"><dc:creator>Named Researcher</dc:creator></data>')
    writer._root_object[NameObject("/Metadata")] = writer._add_object(metadata.flate_encode())
    assert _scan(writer)["status"] == "BLOCK"


def test_truncated_or_encrypted_document_cannot_pass():
    writer = _document()
    truncated = _bytes(writer).rstrip()[:-1]
    writer.encrypt("example")
    for data in (truncated, _bytes(writer), b"%PDF-1.4\n%%EOF"):
        result = scan_export_bytes("draft.pdf", data)
        assert (result["status"], result["reason"]) == ("HOLD", "UNREADABLE")


@pytest.mark.parametrize("problem", ["contents", "flate", "attachment", "names", "annotation"])
def test_broken_objects_are_not_treated_as_an_empty_page(problem):
    writer = _document()
    page = writer.pages[0]
    if problem == "contents":
        page[NameObject("/Contents")] = NumberObject(123)
    elif problem == "flate":
        stream = EncodedStreamObject()
        stream[NameObject("/Filter")] = NameObject("/FlateDecode")
        stream._data = zlib.compress(b"q Q")[:-3]
        page[NameObject("/Contents")] = writer._add_object(stream)
    elif problem == "attachment":
        page[NameObject("/Annots")] = ArrayObject([
            DictionaryObject({NameObject("/Subtype"): NameObject("/FileAttachment")}),
        ])
    elif problem == "names":
        writer._root_object[NameObject("/Names")] = DictionaryObject({
            NameObject("/EmbeddedFiles"): DictionaryObject({
                NameObject("/Names"): ArrayObject([TextStringObject("missing.txt")]),
            }),
        })
    else:
        page[NameObject("/Annots")] = ArrayObject([NumberObject(123)])
    result = _scan(writer)
    assert (result["status"], result["reason"]) == ("HOLD", "UNREADABLE")
