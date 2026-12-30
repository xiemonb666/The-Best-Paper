from hashlib import sha256
from pathlib import Path

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from paperstudio.ingest import pdf


def _write_pdf(path: Path, *pages, password=None):
    """Use the required pypdf dependency even when PyMuPDF is absent."""
    writer = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    for rotation, lines in pages:
        page = writer.add_blank_page(width=600, height=800)
        page[NameObject("/Resources")] = DictionaryObject(
            {
                NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
            }
        )
        content = DecodedStreamObject()
        content.set_data(
            b"".join(
                f"BT /F1 12 Tf {x} {800 - y} Td ({text}) Tj ET\n".encode("ascii")
                for x, y, text in lines
            )
        )
        page.replace_contents(content)
        if rotation:
            page.rotate(rotation)
    if password:
        writer.encrypt(password)
    path.parent.mkdir(parents=True, exist_ok=True)
    writer.write(path)
    return path


def _check_spans(result):
    for source in result.files:
        data = result.objects[source.id]
        assert sha256(data).hexdigest() == source.sha256
        assert len(data) == source.size_bytes
    for i, node in enumerate(result.nodes):
        a = node.anchor
        assert node.order_index == i and a.node_id == node.id
        data = result.objects[a.source_file_id]
        assert data[a.byte_start : a.byte_end].decode() == node.text
        assert data.decode()[a.char_start : a.char_end] == node.text
        assert a.source_sha256 == sha256(data).hexdigest()
        assert a.original_span_sha256 == sha256(node.text.encode()).hexdigest()


def test_columns_images_and_rotated_boxes(tmp_path):
    if pdf._pymupdf() is None:
        pytest.skip("requires the optional PDF renderer")
    path = _write_pdf(
        tmp_path / "论文.pdf",
        (
            0,
            [
                (240, 40, "A centered page heading"),
                (320, 85, "Right one"),
                (40, 85, "Left one"),
                (40, 120, "Left two"),
                (320, 120, "Right two"),
                (230, 170, "A second centered heading"),
                (320, 220, "Right three"),
                (40, 220, "Left three"),
            ],
        ),
        (90, [(50, 70, "Rotated")]),
    )
    result = pdf.ingest_pdf(path)
    assert result.format == "pdf"
    original, draft = result.files
    assert original.read_only and original.encoding is None
    assert result.objects[original.id] == path.read_bytes()
    assert not draft.read_only and draft.path == result.entrypoint
    assert b"Lossy PDF reconstruction" in result.objects[draft.id]
    assert any("lossy" in w.lower() for w in result.warnings)
    assert "\n".join(n.text for n in result.nodes).splitlines() == [
        "A centered page heading",
        "Left one",
        "Left two",
        "Right one",
        "Right two",
        "A second centered heading",
        "Left three",
        "Right three",
        "Rotated",
    ]
    _check_spans(result)
    for node in result.nodes:
        assert node.metadata["pdf_file_id"] == original.id
        assert node.anchor.source_file_id == draft.id and not node.read_only
        assert node.anchor.pdf_page == (2 if node.text == "Rotated" else 1)
        image = tmp_path / node.metadata["render_path"]
        assert image.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
        for x0, y0, x1, y1 in node.anchor.pdf_rects:
            assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1
    rotated = result.nodes[-1].anchor.pdf_rects[0]
    assert rotated[0] < 1 - 70 / 800 < rotated[2]
    assert rotated[1] == pytest.approx(50 / 600)


@pytest.mark.parametrize("text_only", [False, True])
def test_dual_pdf_preserves_both_sources(tmp_path, monkeypatch, text_only):
    if text_only:
        monkeypatch.setattr(pdf, "_pymupdf", lambda: None)
    elif pdf._pymupdf() is None:
        pytest.skip("requires the optional PDF renderer")
    shared = (0, [(50, 70, "Common text.")])
    a = _write_pdf(tmp_path / "a" / "paper.pdf", shared, (0, [(50, 70, "Before.")]))
    b = _write_pdf(tmp_path / "b" / "paper.pdf", shared, (0, [(50, 70, "After.")]))
    render_dir = tmp_path / "artifacts" / "render"
    result = pdf.ingest_pdf(a, compare_path=b, render_dir=render_dir)
    assert result.format == "pdf_compare"
    assert len({s.path for s in result.files}) == 4
    sources = [s for s in result.files if s.media_type == "application/pdf"]
    assert [result.objects[s.id] for s in sources] == [a.read_bytes(), b.read_bytes()]
    assert all(s.read_only for s in sources)
    assert [s.path for s in result.files if not s.read_only] == [result.entrypoint]
    assert [n.read_only for n in result.nodes] == [False, False, True, True]
    assert [n.metadata["comparison_status"] for n in result.nodes] == [
        "equal",
        "replace",
        "equal",
        "replace",
    ]
    if text_only:
        assert all(
            not n.anchor.pdf_rects and n.metadata["render_path"] is None for n in result.nodes
        )
        assert sum("pypdf text-only" in w for w in result.warnings) == 2
        assert not render_dir.exists()
    else:
        images = {tmp_path / n.metadata["render_path"] for n in result.nodes}
        assert len(images) == 4 and images == set(render_dir.glob("*.png"))
        assert all(n.anchor.pdf_rects for n in result.nodes)
    _check_spans(result)


def test_unicode_and_render_failure_keep_reconstruction(tmp_path):
    fitz = pdf._pymupdf()
    if fitz is None:
        pytest.skip("requires the optional PDF renderer")
    path = tmp_path / "paper.pdf"
    with fitz.open() as document:
        page = document.new_page()
        page.insert_text((60, 80), "中文", fontname="china-s")
        page.insert_text((60, 120), "Later")
        path.write_bytes(document.tobytes())
    # A file in place of the output directory prevents image creation.
    output = tmp_path / "file"
    output.write_bytes(b"untouched")
    result = pdf.ingest_pdf(path, render_dir=output)
    assert [node.text for node in result.nodes] == ["中文", "Later"]
    assert result.nodes[1].anchor.byte_start == result.nodes[1].anchor.char_start + 4
    assert all(node.metadata["render_path"] is None for node in result.nodes)
    assert any("rendering failed" in warning for warning in result.warnings)
    assert output.read_bytes() == b"untouched"
    _check_spans(result)


def test_no_text_and_no_silent_decryption(tmp_path, monkeypatch):
    blank = _write_pdf(tmp_path / "blank.pdf", (0, []))
    protected = _write_pdf(tmp_path / "protected.pdf", (0, []), password="test")
    for backend in (pdf._pymupdf(), None):
        monkeypatch.setattr(pdf, "_pymupdf", lambda: backend)
        result = pdf.ingest_pdf(blank)
        assert not result.nodes and any("no extractable text" in w for w in result.warnings)
        with pytest.raises(ValueError, match="password-protected PDF"):
            pdf.ingest_pdf(protected)


def test_latex_pdf_cleanup_and_optional_renderer(tmp_path, monkeypatch):
    from paperstudio.ingest import pdf_locator as loc

    text = (r"\begin{center}\centering\parbox[t]{0.8\linewidth}{\emph{Alpha}~\textbf{Beta}\\"
            r"\textit{Gamma} \textrm{Delta} $x$ \(y\)}\label{secret}"
            r"\cite{Smith}\citep[cf.]{Li}\citet{Doe}\cref{fig:x}\ref{x}\eqref{eq:x}\end{center}")
    assert loc.strip_latex_for_pdf_match(text) == "Alpha Beta Gamma Delta x y"
    monkeypatch.setattr(loc, "_pymupdf", lambda: None)
    with pytest.warns(RuntimeWarning):
        assert loc.render_pdf_pages(b"", tmp_path) == []
    assert loc.locate_text_on_pdf(b"", "hello") == (None, [], "unmatched")


@pytest.mark.skipif(pdf._pymupdf() is None, reason="optional renderer")
def test_pdf_locator_tiers_geometry_and_ambiguity(tmp_path):
    from paperstudio.ingest.pdf_locator import locate_many_on_pdf, render_pdf_pages

    data = _write_pdf(tmp_path / "paper.pdf", (0, [
        (50, 40, "Repeated heading"), (50, 75, "Intro. We measured the effect"),
        (50, 94, "across independent trials. Afterwards."),
        (50, 140, "We report the final result [12] with clear evidence for this claim."),
        (50, 175, "The central mechanism remains stable today."),
    ]), (90, [(50, 70, "Repeated heading"), (50, 94, "Special context here.")])).read_bytes()
    pages = render_pdf_pages(data, tmp_path)
    assert [(p.width, p.height) for p in pages] == [(600, 800), (800, 600)]
    assert pages[0].image_filename == "before_p001.png"
    pixmap = pdf._pymupdf().Pixmap(str(tmp_path / pages[0].image_filename))
    assert (pixmap.width, pixmap.height) == (1200, 1600)
    exact, span, approx, missing, duplicate, rotated = locate_many_on_pdf(data, [
        (r"We measured the \emph{effect} across independent trials.", ""),
        (r"We report the final result \cite{test} with clear evidence for this claim.", ""),
        ("Unseen preface The central mechanism remains stable today despite unknowns", ""),
        ("Nothing about this sentence occurs in either of the documents.", ""),
        ("Repeated heading", ""), ("Repeated heading", "Special context here."),
    ])
    assert exact[0] == 1 and exact[2] == "exact" and len(exact[1]) == 2
    assert exact[1][0][0] > 65/600 and exact[1][1][2] < 220/600
    assert span[0] == 1 and span[2] == "sentence_span" and len(span[1]) == 1
    assert span[1][0][0] < 50/600 and span[1][0][2] > 360/600
    assert approx[0] == 1 and approx[2] == "approximate"
    assert missing == (None, [], "unmatched")
    assert duplicate[0] == 1 and duplicate[2] == "exact"
    assert locate_many_on_pdf(data, [("Repeated heading", "")])[0] == missing
    assert rotated[0] == 2 and rotated[1][0][0] < 1-70/800 < rotated[1][0][2]
    for _, rects, _ in (exact, span, approx, rotated):
        assert all(0 <= x < u <= 1 and 0 <= y < v <= 1 for x, y, u, v in rects)


@pytest.mark.skipif(pdf._pymupdf() is None, reason="optional renderer")
def test_service_pdf_revisions_and_native_compare(tmp_path):
    from paperstudio.models import Proposal
    from paperstudio.service import PaperStudioService
    from paperstudio.storage import VersionConflict

    tex = tmp_path / "main.tex"
    tex.write_text(r"Intro. A \emph{small} result spans two lines. Afterwards.", encoding="utf8")
    page = (0, [(50, 70, "Intro. A small result"), (50, 88, "spans two lines. Afterwards.")])
    first = _write_pdf(tmp_path / "first.pdf", page)
    second = _write_pdf(tmp_path / "second.pdf", (0, [(40, 60, "Unrelated.")]), page)
    svc = PaperStudioService()
    root = tmp_path / "project"
    pid = svc.open_project(tex, root).id
    node = svc.get_state(pid).nodes[0]
    anchor = svc.make_anchor(pid, node.id, node.text.index("A "), node.text.index(" Afterwards"))
    prop = Proposal(id="review", source_anchors=[anchor])
    svc.add_proposals(pid, [prop])
    state = svc.attach_pdf(pid, first, expected_version=1)
    digest = sha256(first.read_bytes()).hexdigest()
    assert state.companion_pdf_sha256 == digest
    assert (root / "objects/sha256" / digest).read_bytes() == first.read_bytes()
    original = root / "artifacts/pdf/original.pdf"
    image = root / "artifacts/render/before_p001.png"
    raster = image.read_bytes()
    found = state.proposals[0].source_anchors[0]
    assert found.pdf_page == 1 and len(found.pdf_rects) == 2 and found.pdf_match_confidence == "exact"
    with pytest.raises(VersionConflict):
        svc.attach_pdf(pid, second, expected_version=1)
    assert original.read_bytes() == first.read_bytes()
    assert svc.attach_pdf(pid, second).proposals[0].source_anchors[0].pdf_page == 2
    assert image.read_bytes() != raster
    fresh = PaperStudioService()
    fresh.load_project(root)
    assert fresh.undo(pid).companion_pdf_sha256 == digest
    assert original.read_bytes() == first.read_bytes() and image.read_bytes() == raster
    assert fresh.redo(pid).pdf_pages[1].page == 2
    assert original.read_bytes() == second.read_bytes()
    assert fresh.regenerate(pid, [prop]).proposals[0].source_anchors[0].pdf_page == 2
    new = svc.open_project(tex, tmp_path / "bound", companion_pdf=first)
    assert svc.get_state(new.id).companion_pdf_sha256 == digest
    native = svc.open_project(first, tmp_path / "native", compare_path=second)
    state = svc.get_state(native.id)
    assert [p.side for p in state.pdf_pages] == ["before", "after", "after"]
    assert state.pdf_pages[-1].image_filename == "after_p002.png"
    state = svc.add_proposals(native.id, [Proposal(source_anchors=[state.nodes[0].anchor])])
    assert state.proposals[0].source_anchors[0].pdf_match_confidence == "exact"


@pytest.mark.skipif(pdf._pymupdf() is None, reason="optional renderer")
def test_bilateral_pdf_tracks_actual_merged_selection(tmp_path, monkeypatch):
    from paperstudio.models import PatchOp, Proposal
    from paperstudio.service import PaperStudioService

    tex = tmp_path / "main.tex"
    tex.write_bytes(b"Original wording.")
    root = tmp_path / "test.paperproject"
    svc = PaperStudioService()
    pid = svc.open_project(tex, root).id
    anchor = svc.get_state(pid).nodes[0].anchor
    proposal = Proposal(id="p", source_anchors=[anchor], suggested_ops=[
        PatchOp(op="replace", anchor=anchor, new_text="New wording.")])
    svc.add_proposals(pid, [proposal])
    calls = []

    def compile_pdf(files, paths, entrypoint, dest, *, allow_network_bundle):
        assert not allow_network_bundle
        text = next(value for key, value in files.items() if paths[key] == entrypoint).decode()
        calls.append(text)
        pages = [(0, [(50, 70, text)])]
        if text != "Original wording.":
            pages.insert(0, (0, [(50, 70, "A page inserted before the sentence.")]))
        _write_pdf(dest, *pages)
        return "compiled", text

    monkeypatch.setattr("paperstudio.service.compile_latex_to_pdf", compile_pdf)

    def preview(mode="preview"):
        state, status, _ = svc.compile_preview_pdf(pid, mode=mode, allow_network_bundle=False)
        assert status == "compiled"
        return state

    state = preview()
    assert calls == ["Original wording.", "New wording."]
    assert preview() == state and len(calls) == 2
    item = state.proposals[0]
    assert item.source_anchors[0].pdf_page == 1 and item.after_pdf_page == 2
    assert item.after_pdf_match_confidence == "exact" and len(item.after_pdf_rects) == 1
    assert svc.get_state(pid).proposals[0] == item
    assert [page.side for page in state.pdf_pages] == ["before", "after", "after"]
    assert (root / "artifacts/render/after_p002.png").exists()
    assert (root / "artifacts/pdf/revised.pdf").exists()
    assert preview("accepted").proposals[0].after_pdf_page == 1
    assert calls == ["Original wording.", "New wording."]
    assert not (root / "artifacts/render/after_p002.png").exists()
    assert svc.undo(pid).proposals[0].after_pdf_page == 2
    assert (root / "artifacts/render/after_p002.png").exists()
    assert svc.redo(pid).proposals[0].after_pdf_page == 1
    stale = svc.edit_proposal(pid, "p", "Custom wording.")
    assert stale.revised_pdf_stale and stale.proposals[0].after_pdf_page == 1
    assert (root / "artifacts/pdf/revised.pdf").is_file()
    assert (root / "artifacts/render/after_p001.png").is_file()
    assert preview().proposals[0].after_pdf_page == 2 and calls[-1] == "Custom wording."
    svc.decide_proposal(pid, "p", "reject")
    assert preview().proposals[0].after_pdf_page == 1 and len(calls) == 3
    assert tex.read_bytes() == b"Original wording."


def test_missing_preview_compiler_is_non_mutating(tmp_path, monkeypatch):
    from paperstudio.service import PaperStudioService

    path = tmp_path / "main.tex"
    path.write_bytes(b"Manuscript.")
    svc = PaperStudioService()
    pid = svc.open_project(path, tmp_path / "project").id
    monkeypatch.setattr("paperstudio.patch.export.shutil.which", lambda _: None)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    state, status, log = svc.compile_preview_pdf(pid)
    assert status == "compiler_unavailable" and log
    assert state == svc.get_state(pid) and not state.pdf_pages
    assert state.project.version == 0
