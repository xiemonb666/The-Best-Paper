"""Anonymous export controls use synthetic names and in-memory artifacts only."""

from io import BytesIO
import json
from zipfile import ZIP_DEFLATED, ZipFile

from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, NumberObject
import pytest

from paperstudio.release import ExportLeak, build_export_zip, scan_export_bytes, scan_export_tree


def _zip(name, contents):
    out = BytesIO()
    with ZipFile(out, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr(name, contents)
    return out.getvalue()


def _local(*parts):
    return "/".join(("", *parts))


@pytest.mark.parametrize("encoding", ["utf-8", "gbk", "utf-16", "utf-16le", "utf-16be"])
@pytest.mark.parametrize("name", [
    r"Ja\kern-0.1ptne\kern 1em Doe",
    r"Jane\kern0pt\relax Doe",
    r"Ja\mkern3mune \hspace*{.5em}Doe",
    r"Jane\mbox{}Doe",
    r"Ja\makebox[1em][c]{ne} \raisebox{.2ex}[1pt][0pt]{Doe}",
    "Ja% continuation\r\n ne D% comment\n oe",
    "Ja%abc\nne Doe",
    r"\char74ane \char68oe",
    r'J\char"61 ne \symbol{68}oe',
    r"\char'112ane ^^44oe",
    "Ｊａｎｅ Ｄｏｅ",
])
def test_identity_projection_preserves_all_letters(name, encoding):
    result = scan_export_bytes("paper.tex", (r"\author{" + name + "}").encode(encoding),
                               sensitive_terms=["Jane Doe"])
    assert (result["status"], result["reason"]) == ("BLOCK", "LOCAL_IDENTITY")
    assert name not in repr(result)


@pytest.mark.parametrize("name", [
    "Jane Dale", "Janet Doe", "Jane Doel", "Janes Doe", r"Jane \makebox[0pt]{Dale}",
])
def test_distinct_ordinary_names_are_clean(name):
    result = scan_export_bytes("paper.tex", (r"\author{" + name + "}").encode(),
                               sensitive_terms=["Jane Doe"])
    assert result["status"] == "PASS"


@pytest.mark.parametrize("encoding", ["utf-16le", "utf-16be", "gbk"])
@pytest.mark.parametrize("body, term", [("Ｊａｎｅ　Ｄｏｅ", "Jane Doe"), ("小明", "小明")])
def test_wide_names_without_ascii_runs(body, term, encoding):
    result = scan_export_bytes("name.txt", body.encode(encoding), sensitive_terms=[term])
    assert result["reason"] == "LOCAL_IDENTITY"


@pytest.mark.parametrize("body", [rb"Given\_Family", rb"Given\textunderscore{}Family"])
def test_escaped_punctuation_in_identity(body):
    assert scan_export_bytes("source.tex", body, sensitive_terms=["Given_Family"])["status"] == "BLOCK"


@pytest.mark.parametrize("formula", [
    "$E[X] /n/m$", "$E[X]/n/m$", "/2J/σ", "$P:" + r"\,x$", r"\[f(t) /x/y\]",
])
def test_operands_in_balanced_math_and_flattened_ratios(formula):
    assert scan_export_bytes("proof.tex", formula.encode())["status"] == "PASS"
    mixed = (formula + " [source]" + _local("home", "Reader", "draft.tex")).encode()
    assert scan_export_bytes("proof.tex", mixed)["reason"] == "LOCAL_PATH"


@pytest.mark.parametrize("path", [
    "<" + _local("home", "Guest", "notes.tex") + ">",
    "[source]" + _local("home", "Alice", "private.pdf"),
    _local("lab", "α", "Alice", "private.tex"),
    _local("实验", "私有", "笔记.tex"),
    "$E[X] " + _local("home", "α") + "$",
    "[source]/n/m",
])
@pytest.mark.parametrize("encoding", ["utf-8", "gbk", "utf-16", "utf-16le", "utf-16be"])
def test_local_paths_nested_in_disguised_archives(path, encoding):
    payload = _zip("inner.dat", _zip("reading.txt", path.encode(encoding)))
    result = scan_export_bytes("outer.zip", payload)
    assert result == {
        "status": "BLOCK", "reason": "LOCAL_PATH",
        "at": "outer.zip!inner.dat!reading.txt", "facts": {},
    }


def _appearance(data, *, state=False, image=False):
    writer = PdfWriter()
    page = writer.add_blank_page(width=100, height=100)
    stream = DecodedStreamObject()
    stream.set_data(data)
    stream.update({
        NameObject("/Type"): NameObject("/XObject"),
        NameObject("/Subtype"): NameObject("/Image" if image else "/Form"),
    })
    if image:
        stream.update({
            NameObject("/ColorSpace"): NameObject("/DeviceGray"), NameObject("/Width"): NumberObject(len(data)),
            NameObject("/Height"): NumberObject(1), NameObject("/BitsPerComponent"): NumberObject(8),
        })
        form = DecodedStreamObject()
        form.set_data(b"q /Im Do Q")
        form[NameObject("/Resources")] = DictionaryObject({
            NameObject("/XObject"): DictionaryObject({NameObject("/Im"): writer._add_object(stream.flate_encode())}),
        })
        stream = form
    appearance = writer._add_object(stream.flate_encode())
    if state:
        appearance = DictionaryObject({NameObject("/On"): appearance})
    page[NameObject("/Annots")] = ArrayObject([DictionaryObject({
        NameObject("/Subtype"): NameObject("/Stamp"),
        NameObject("/AP"): DictionaryObject({NameObject("/N"): appearance}),
    })])
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.mark.parametrize("state", [True, False])
@pytest.mark.parametrize("hexadecimal", [True, False])
def test_pdf_annotation_appearance_is_scanned_but_image_pixels_are_not(state, hexadecimal):
    path = _local("home", "Reader", "notes.txt").encode()
    text = b"<" + path.hex().encode() + b">" if hexadecimal else b"(" + path + b")"
    payload = _appearance(b"BT " + text + b" Tj ET", state=state)
    assert path not in payload
    result = scan_export_bytes("paper.pdf", payload)
    assert result["reason"] == "LOCAL_PATH" and result["at"] == "paper.pdf#Page1.Annotation1"
    clean = _appearance(path, state=state, image=True)
    assert scan_export_bytes("paper.pdf", clean)["status"] == "PASS"


@pytest.mark.parametrize("name", ["changes.diff", "private.patch", "reverse.json", "review_report.HTML"])
def test_nested_private_members_cannot_be_published(name):
    payload = _zip("nested/" + name, b"private")
    with pytest.raises(ExportLeak):
        build_export_zip({"assets.zip": payload})
    assert build_export_zip({"assets.zip": payload}, export_mode="private_audit")


@pytest.mark.parametrize("encoding", ["utf-8", "gbk", "utf-16"])
def test_publication_byline_and_private_email_are_blocked(tmp_path, encoding):
    tex = tmp_path / "paper.tex"
    for body in [r"\author{Synthetic Writer}", r"\author{{}Synthetic Writer}", "% " + r"\author{Synthetic Writer}" + "\n",
                 r"\hypersetup{pdfauthor={Synthetic Writer}}", "author:\n - Synthetic Writer",
                 r"synthetic\char64example.org", "编辑 writer@example.org"]:
        tex.write_bytes(body.encode(encoding))
        with pytest.raises(ExportLeak):
            scan_export_tree(tmp_path)
    tex.write_bytes(r"\author{Anonymous Authors}".encode(encoding))
    scan_export_tree(tmp_path)


def test_anonymous_review_and_diagnosis_only_expose_public_projection(tmp_path):
    from paperstudio.models import Proposal
    from paperstudio.release.review import build_diagnosis_bundle_bytes, build_review_bundle_bytes
    from paperstudio.service import PaperStudioService

    source = tmp_path / "paper.md"
    source.write_text("Synthetic Writer reports ice growth.\n", encoding="utf-8")
    service = PaperStudioService()
    pid = service.open_project(source).id
    node = next(n for n in service.get_state(pid).nodes if "Synthetic Writer" in n.text)
    service.add_proposals(pid, [Proposal(id="revision", source_anchors=[node.anchor],
                                         actual_replacement_text="Ice growth was measured.")])
    for builder in (build_review_bundle_bytes, build_diagnosis_bundle_bytes):
        _, payload = builder(service, pid)
        with ZipFile(BytesIO(payload)) as archive:
            names = set(archive.namelist())
            assert not any(name.startswith("original_manuscript/") or name.endswith((".diff", ".html"))
                           for name in names)
            assert b"Synthetic Writer" not in b"\n".join(archive.read(name) for name in names)
            assert set(json.loads(archive.read("EXPORT_MANIFEST.json"))["files"]) == names - {"EXPORT_MANIFEST.json"}
            if builder is build_review_bundle_bytes:
                assert b"Ice growth was measured." in archive.read("revised_manuscript/paper.md")
        _, private = builder(service, pid, export_mode="private_audit")
        with ZipFile(BytesIO(private)) as archive:
            assert archive.read("original_manuscript/paper.md") == source.read_bytes()
