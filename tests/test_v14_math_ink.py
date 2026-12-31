"""PDF-only controls for TeX font recovery and geometric bar classification."""

from types import SimpleNamespace

import pytest

from paperstudio.docgraph.math_ink import extract_math_ink

pdf = pytest.importorskip("pymupdf")


@pytest.mark.parametrize("mode", ["original", "absent", "null", "absent_indent"])
def test_embedded_type1_survives_tounicode_deletion(mode):
    # Reuse the hand-drawn Type 1 integral and ordinary R controls. The font
    # program and its encoding stay identical when the PDF CMap is removed.
    from test_v12_codebase_hardening import _type1_fixture

    with pdf.open(stream=_type1_fixture(mode), filetype="pdf") as doc:
        page = doc[0]
        native = page.get_text()
        pixels = page.get_pixmap().samples
        ink = extract_math_ink(page)
        assert "".join(g.text for g in ink.glyphs) == "R" * 25 + "∫∫"
        assert page.get_text() == native
        assert page.get_pixmap().samples == pixels
        assert not doc.is_dirty
        if mode != "original":
            assert "∫" not in native
            assert all(g.raw_text == "�" and g.code == 82 for g in ink.glyphs[-2:])
        assert ink.glyphs[-1].gid != 82


def test_fallback_uses_encoding_and_origin_not_subset_gid(monkeypatch):
    # Different subsets assign the very same GID to different characters.
    # An unknown slot must remain unresolved.
    trace, raw = [], []
    observations = [
        ("CMEX10", 88), ("CMEX10", 90), ("CMEX7", 98), ("CMSY10", 49),
        ("CMSY10", 0), ("CMSY7", 73), ("CMEX10", 127), ("CMMI7", 15),
        ("MSBM7", 82), ("CMEX9", 98),
    ]
    for i, (font, code) in enumerate(observations):
        x = 10.0 * i
        origin, bbox = (x, 30.0), (x, 22.0, x + 6.0, 32.0)
        trace.append(dict(font=font, size=10, opacity=1, type=0, seqno=i,
                          chars=[(0xFFFD, 1, origin, bbox)]))
        raw.append(dict(font=font, chars=[dict(c=chr(code), origin=origin, bbox=bbox)]))
    # With no CMap the Adobe fallback inverts Computer Modern's phi forms.
    monkeypatch.setattr("paperstudio.docgraph.math_ink._font_names",
                        lambda page: {"CMMI10": {1: "phi", 3: "phi1"}})
    trace.append(dict(font="CMMI10", size=10, opacity=1, type=0, seqno=len(trace),
                      chars=[(ord("φ"), 1, (90, 30), (90, 22, 96, 32)),
                             (ord("ϕ"), 3, (96, 30), (96, 22, 102, 32))]))
    page = SimpleNamespace(
        get_fonts=lambda: [(7, "cff", "Type1", "DOCUMENT+CMEX9")],
        parent=SimpleNamespace(xref_get_key=lambda *args: ("dict", "<< /Differences [...] >>")),
        get_drawings=lambda: [], get_texttrace=lambda: trace,
        get_text=lambda *args, **kw: {"blocks": [{"lines": [{"spans": raw[::-1]}]}]},
    )
    ink = extract_math_ink(page)
    assert "".join(g.text for g in ink.glyphs) == "∑∫ˆ∞−ℐ�ϵℝ�ϕφ"
    assert [(g.font, g.code) for g in ink.glyphs[:-2]] == observations


@pytest.mark.parametrize("bar", [True, False])
def test_overline_removal_and_fraction_are_independent(bar):
    with pdf.open() as doc:
        page = doc.new_page()
        page.insert_text((60, 50), "X", fontsize=10)
        if bar:
            page.draw_line((67, 41), (59, 41), width=0.35)
        page.insert_text((100, 45), "5", fontsize=10)
        page.insert_text((100, 59), "7", fontsize=10)
        page.draw_rect((99, 49.8, 106.5, 50.2), color=None, fill=(0, 0, 0))
        page.insert_text((60, 90), "RZXb", fontsize=10, render_mode=2)
        page.insert_text((60, 110), "ghost", fontsize=10, render_mode=3)
        page.draw_line((55, 75), (310, 75), width=0.3)
        page.draw_line((60, 60), (60, 120), width=0.4)
        page.draw_line((65, 71), (120, 82), width=0.4)
        page.draw_line((91, 40), (150, 40), width=0.5, stroke_opacity=0)
        page.draw_rect((55, 120, 110, 155), color=None, fill=(0.8, 0.8, 0.8))
        ink = extract_math_ink(page)
        assert "".join(g.text for g in ink.glyphs) == "X57RZXb"
        assert [r.kind for r in ink.rules] == (["overline"] if bar else []) + ["fraction", "other"]
        assert ink.rules[-2].y == pytest.approx(50)
        assert [g.index for g in ink.glyphs] == list(range(7))


def test_radical_roof_and_table_are_not_fractions():
    with pdf.open() as doc:
        page = doc.new_page()
        page.insert_text((50, 70), "1", fontsize=10)
        page.insert_text((150, 70), "2", fontsize=10)
        page.draw_line((45, 75), (160, 75), width=0.4)
        page.insert_text((50, 85), "3", fontsize=10)
        page.insert_text((150, 85), "4", fontsize=10)
        # Symbol's standard radical glyph has its own width. Base the
        # adjoining roof on the observed advance as a typesetter would.
        page.insert_text((60, 130), "1", fontname="symb", fontsize=10)
        symbol = next(f[0] for f in page.get_fonts() if f[4] == "symb")
        doc.xref_set_key(symbol, "Encoding", "null")
        command = f"BT /symb 10 Tf 60 {page.rect.height - 130} Td <D6> Tj ET"
        doc.update_stream(page.get_contents()[-1], command.encode("ascii"))
        x = page.get_texttrace()[-1]["chars"][0][3][2]
        page.draw_line((x, 130), (x + 6, 130), width=0.4)
        page.insert_text((x, 138), "a", fontsize=10)
        ink = extract_math_ink(page)
        assert [r.kind for r in ink.rules] == ["other", "radical"]
