"""The reporting interface and the publication gate must inspect the same bytes."""

from io import BytesIO
import json
from zipfile import ZIP_DEFLATED, ZipFile

from pypdf import PdfWriter
import pytest

from paperstudio.release import ExportLeak, build_export_zip, scan_export_bytes, scan_export_tree


def _archive(**files):
    out = BytesIO()
    with ZipFile(out, "w", compression=ZIP_DEFLATED) as archive:
        for name, payload in files.items():
            archive.writestr(name, payload)
    return out.getvalue()


def _drive(*parts):
    return chr(92).join(("V:", *parts))


def _formula():
    return "$h:" + r"\mathfrak{g}\rightarrow\mathfrak{h}$"


@pytest.mark.parametrize("expression", [
    _formula(),
    r"\(\{a:" + r"\sigma(a)\geq0\}\)",
    "$n:" + r"\Omega\longrightarrow\mathbb R$",
    "$v:" + r"\alpha_i>0$",
    r"\[m:" + r"\mathbf A\to\mathbf B\]",
    r"\begin{align*}T:" + r"\operatorname{dom}(A) &\longrightarrow B\end{align*}",
    r"Cost \$5. $$g:" + r"\mathsf{S} \to \mathsf{T}$$",
])
def test_colon_before_visible_math_control_is_not_a_drive(expression):
    result = scan_export_bytes(name="derivations.tex", data=expression.encode())
    assert result == {"status": "PASS", "reason": "CLEAN", "at": "derivations.tex", "facts": {}}
    assert scan_export_bytes(expression.encode(), name="derivations.tex") is None


@pytest.mark.parametrize("note", [
    _drive("drafts", "raw.tex"),
    r"\verb+" + _drive("drafts", "notes.txt") + "+",
    "% " + _drive("experiments", "plot.png"),
    "$" + _drive("Private", "draft.tex") + "$",
    "$" + _drive("Data B", "notes.md") + "$",
    "$" + _drive("Revisions(old)", "exports", "notes.md") + "$",
    "$" + _drive("output.log") + "$",
    r"\verb|" + _formula() + "|",
    "% " + _formula(),
    "see " + "/".join(("", "Users", "Reader", "overview.md")),
    "% " + "/".join(("", "home", "student", "measurements")),
])
def test_a_valid_equation_does_not_hide_other_paths(note):
    payload = (_formula() + "\n" + note).encode()
    result = scan_export_bytes("appendix.tex", payload)
    assert result == {"status": "BLOCK", "reason": "LOCAL_PATH", "at": "appendix.tex", "facts": {}}
    with pytest.raises(ExportLeak, match="local path"):
        scan_export_bytes(payload, name="appendix.tex")


@pytest.mark.parametrize("encoding", ["gbk", "utf-16", "utf-16le", "utf-16be", "utf-8", "latin1"])
def test_multibyte_directory_directly_follows_drive_separator(encoding):
    leaf = "étude" if encoding == "latin1" else "计划"
    payload = _drive(leaf, leaf + ".tex").encode(encoding)
    result = scan_export_bytes("results.tex", payload)
    assert result["status"] == "BLOCK" and result["reason"] == "LOCAL_PATH"
    assert leaf not in repr(result)
    assert scan_export_bytes("proof.tex", (_formula() + " " + leaf).encode(encoding))["status"] == "PASS"


def test_non_utf8_structured_text_and_mixed_encoding_sidecars():
    leaked = _drive("旧稿", "附录.tex")
    data = json.dumps({"field": leaked}, ensure_ascii=False).encode("gbk")
    assert scan_export_bytes("settings.json", data)["reason"] == "LOCAL_PATH"
    mixed = "table".encode("utf-16le") + b" " + leaked.encode("utf-8")
    assert scan_export_bytes("index.bin", mixed)["reason"] == "LOCAL_PATH"


def test_archive_member_locator_spans_folders_siblings_and_metadata():
    writer = PdfWriter()
    writer.add_blank_page(width=120, height=60)
    writer.add_metadata({"/Keywords": _drive("Index", "unpublished.csv")})
    out = BytesIO()
    writer.write(out)
    inner = _archive(**{"intro.tex": _formula().encode(), "tables/chart.PDF": out.getvalue()})
    payload = _archive(**{"notes.txt": b"Notes", "appendix.zip": inner})
    result = scan_export_bytes("supplement.zip", payload)
    assert result == {
        "status": "BLOCK", "reason": "LOCAL_PATH",
        "at": "supplement.zip!appendix.zip!tables/chart.PDF#Keywords", "facts": {},
    }
    with pytest.raises(ExportLeak) as error:
        scan_export_bytes(payload)
    assert "unpublished" not in str(error.value)


@pytest.mark.parametrize(("member", "content"), [
    ("figures.zip", b"not a zip"),
    ("figures.zip", _archive(note=b"introduction")[:-11]),
    ("figure.pdf", b"%PDF-1.7"),
    ("figure.pdf", _archive(note=b"file type mismatch")),
])
def test_nested_corruption_reports_the_unreadable_container(member, content):
    contents = _archive(**{member: content})
    payload = _archive(**{"supplements/extra.zip": contents})
    result = scan_export_bytes("release.zip", payload)
    assert result == {
        "status": "HOLD", "reason": "UNREADABLE",
        "at": "release.zip!supplements/extra.zip!" + member, "facts": {},
    }
    with pytest.raises(ExportLeak):
        build_export_zip({"release.zip": payload})


def test_publication_tree_and_zip_scan_unchanged_bytes(tmp_path):
    name = "notation.tex"
    original = _formula().encode()
    (tmp_path / name).write_bytes(original)
    scan_export_tree(tmp_path)
    payload = build_export_zip({name: original})
    assert scan_export_bytes("delivery.zip", payload) == {
        "status": "PASS", "reason": "CLEAN", "at": "delivery.zip", "facts": {},
    }
    with ZipFile(BytesIO(payload)) as archive:
        assert archive.read(name) == original
    leak = _drive("编译", "私有.tex").encode("gbk")
    (tmp_path / name).write_bytes(leak)
    with pytest.raises(ExportLeak):
        scan_export_tree(tmp_path)
    with pytest.raises(ExportLeak):
        build_export_zip({name: leak})


def test_secret_in_a_member_name_is_not_echoed_in_the_report():
    payload = _archive(**{"LocalReviewer/letter.md": b"Public"})
    result = scan_export_bytes("draft.zip", payload, sensitive_terms=["LocalReviewer"])
    assert result["status"] == "BLOCK" and result["at"] == "draft.zip"
    assert "LocalReviewer" not in repr(result)
