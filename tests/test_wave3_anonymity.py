"""Publication scans on the original source bytes and recursively bundled TeX helpers."""

from io import BytesIO
from zipfile import ZipFile

import pytest

from paperstudio.release import ExportLeak, scan_export_bytes


@pytest.mark.parametrize("byline", [
    r"\author[Sample Writer]{Anonymous}",
    r"\author* [\textit{Sample Writer}] {Anonymous Authors}",
    r"\author[{Sample ] Writer}]{Anonymous}",
    r"\author[Anonymous]{Sample Writer}",
    "% " + r"\author[Sample Writer]{Anonymous}",
    "\\author[Sample% continuation\n Writer]{Anonymous}",
    r"\hypersetup{pdfauthor=Sample Writer, pdftitle={A Study}}",
    r"\hypersetup{pdftitle={A Study}, pdfauthor = Sample Writer}",
    r"\hypersetup{pdfauthor={Anonymous} Sample Writer}",
    r"\hypersetup{pdfauthor=\textbf{Anonymous} Sample Writer}",
    r"\usepackage[pdfauthor=Sample Writer]{hyperref}",
    "pdfauthor = Sample Writer",
    "pdfauthor = % continued\n Sample Writer,",
])
def test_publication_inspects_short_and_long_names_and_pdf_options(byline):
    payload = byline.encode()
    result = scan_export_bytes("paper.tex", payload, publication=True)
    assert result == {"status": "BLOCK", "reason": "LOCAL_IDENTITY", "at": "paper.tex", "facts": {}}
    with pytest.raises(ExportLeak) as error:
        scan_export_bytes(payload, name="paper.tex", publication=True)
    assert "Sample" not in str(error.value)
    assert scan_export_bytes("paper.tex", payload)["status"] == "PASS"


@pytest.mark.parametrize(("member", "body"), [
    ("credits.sty", r"\author{Sample Writer}"),
    ("layout.CLS", r"\AtBeginDocument{\affiliation{Sample Institute}}"),
    ("layout.cls", r"\affil[1]{Sample Institute}"),
    ("credits.STY", r"\icmlaffiliation{lab}{Sample Institute}"),
    ("credits.sty", r"\IEEEauthorblockA{Sample Institute}"),
    ("credits.sty", r"\institute{Sample Institute}"),
    ("credits.sty", r"\renewcommand{\shortauthors}{Sample Writer}"),
    ("layout.cls", r"\newcommand{\affiliation}{Sample Institute}"),
    ("credits.sty", r"\hypersetup{pdfauthor=Sample Writer}"),
    ("layout.cls", "% " + r"\authorrunning{Sample Writer}"),
    ("layout.cls", "% Author: Sample Writer"),
    ("layout.cls", r"\byline{Sample Writer}"),
])
def test_helper_byline_in_nested_archive_reports_only_its_member(member, body):
    content = body.encode("utf-16")
    for name in (member, "style.zip"):
        buf = BytesIO()
        with ZipFile(buf, "w") as archive:
            archive.writestr(name, content)
        content = buf.getvalue()
    assert scan_export_bytes("draft.zip", content, publication=True) == {
        "status": "BLOCK", "reason": "LOCAL_IDENTITY", "at": "draft.zip!style.zip!" + member, "facts": {},
    }


@pytest.mark.parametrize("body", [
    r"\author[Anonymous]{\textbf{Anonymous Authors}}",
    "\\author[Anonymous]% comment between arguments\n{Anonymous}",
    r"\author[1, 2]{Anonymous}\affil[1]{Anonymous Institution}",
    r"\providecommand{\affiliation}[1]{}\icmlaffiliation{lab}{Anonymous}",
    r"\renewcommand{\shortauthors}{Anonymous}",
    "\\icmlaffiliation{lab}% local cross-reference\n{Anonymous Institution}",
    r"\hypersetup{pdfauthor=Anonymous Authors, pdftitle={Sample Paper}}",
    r"\usepackage[pdfauthor=Anonymous]{hyperref}",
    r"\hypersetup{pdfauthor={}}\hypersetup{pdfauthor=}",
])
def test_anonymous_placeholders_and_helper_declarations_are_clean(body):
    assert scan_export_bytes("layout.cls", body.encode(), publication=True)["status"] == "PASS"


_DRIVE_PATH = "\\".join(("V:", "Users", "Sample Writer", "notes.tex"))
_UNIX_PATH = "/".join(("", "Research Data", "Sample Writer", "notes.tex"))


@pytest.mark.parametrize("literal", [
    r"\verb|" + _UNIX_PATH + "|",
    r"\verb*." + _UNIX_PATH + ".",
    r"\verb_" + _DRIVE_PATH + "_",
    r"\begin{verbatim}" + _UNIX_PATH + r"\end{verbatim}",
    r"\verb+" + _DRIVE_PATH + "+",
    r"\path{" + _UNIX_PATH + "}",
    _UNIX_PATH.replace(" ", "%20"),
])
@pytest.mark.parametrize("encoding", ["utf-8", "utf-16le", "gbk"])
def test_literal_paths_with_spaces_are_never_math(literal, encoding):
    payload = (r"$a /b/c$ " + literal).encode(encoding)
    assert scan_export_bytes("example.tex", payload)["reason"] == "LOCAL_PATH"


@pytest.mark.parametrize("math", [
    r"$\|x\|$, $\|A\|_2$, $a/b/c$",
    r"$\{x:\|x\| < 1\}$",
    r"\[F:\|A\|_2\leq 1\]",
    r"$\|x\|/b/c$",
    r"$\|x\| /b/c$",
    r"$\{a:a /b/c\leq 1\}$",
    r"\begin{equation}a /b/c.\end{equation}",
])
def test_visible_norms_and_chained_division_do_not_hide_other_paths(math):
    assert scan_export_bytes("paper.tex", math.encode(), publication=True)["status"] == "PASS"
    for leak in (_UNIX_PATH, _DRIVE_PATH, r"$a /b/c.tex$", r"$a /b/c\notes$", r"\verb|$a /b/c$|"):
        assert scan_export_bytes("paper.tex", (math + "\n" + leak).encode())["reason"] == "LOCAL_PATH"
