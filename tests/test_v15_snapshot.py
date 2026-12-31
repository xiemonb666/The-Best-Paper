"""Invented source trees and companion documents for import and rollback checks."""

from hashlib import sha256
import json
from pathlib import Path
import stat
from types import SimpleNamespace

import pytest

from paperstudio.ingest import ingest
from paperstudio.ingest.pdf import _pymupdf
from paperstudio.models import PatchOp, PdfPageInfo, Project, ProjectState, Proposal
from paperstudio.patch import PatchError, apply_patches, render_merged_preview
from paperstudio.patch.companion import assess_companion, clear_companion_locations
from paperstudio.storage import ProjectStore, VersionConflict, snapshot


def _new(tmp_path, files, *, directory=False):
    root, project = tmp_path / "manuscript", tmp_path / "revision"
    for relative, data in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    source = root if directory else root / "main.tex"
    bundle = ingest(source)
    dirs = snapshot.complete_bundle(bundle, source, project)
    state = ProjectState(project=Project(name="Synthetic", project_dir=str(project),
                                        format=bundle.format, entrypoint=bundle.entrypoint),
                         source_directories=dirs, files=bundle.files, nodes=bundle.nodes)
    return state, bundle.objects, root, project


def test_declared_directory_preserves_unknown_binary_and_empty_folders(tmp_path):
    files = {"main.tex": b"% Input\r\nSnow samples.\r\n", "paper.sty": b"\x00\xff\r\n",
             "scripts/draw.R": b"print(2)\r\n", "figures/a.bin": bytes(range(256)),
             "data/unfamiliar.plt7": b"\x00\x86\x00", "refs.bib": b"@misc{north,title={Test}}",
             "asset-without-extension": b"\xff\xfe\x00", ".latexmkrc": b"1;\n"}
    (tmp_path / "manuscript/figures/unused").mkdir(parents=True)
    state, objects, root, project = _new(tmp_path, files, directory=True)
    state.pdf_pages = [PdfPageInfo(page=1, width=616, height=804, image_filename="before_p001.png")]
    original = snapshot.capture_original(state, objects)
    assert original["directories"] == ["data", "figures", "figures/unused", "scripts"]
    assert original["files"] == [{"path": name, "size_bytes": len(data), "sha256": sha256(data).hexdigest()}
                                 for name, data in sorted(files.items())]
    assert (project / "snapshots/original/source/figures/unused").is_dir()
    (root / "main.tex").write_bytes(b"External author revision.")
    (root / "figures/a.bin").unlink()
    assert snapshot.read_original(project) == (original, files)
    state2, restored = snapshot.read_original_bundle(project)
    assert state2.nodes == state.nodes and state2.pdf_pages == state.pdf_pages and restored == objects
    assert snapshot.read_original_state(project).project.project_dir == str(project)
    with pytest.raises(FileExistsError):
        snapshot.capture_original(state, objects)
    assert (root / "main.tex").read_bytes() == b"External author revision."
    assert not (root / "figures/a.bin").exists()


def test_single_entry_support_files_are_opaque_and_other_projects_are_private(tmp_path):
    selected = {"main.tex": b"Cloud bands shift near dusk.\n\\input{mix/chapter}\n",
                "mix/chapter.tex": b"The clouds moved.", "format.sty": b"\xff%opaque",
                "extra.bib": b"bibliography", "plot.py": b"pass", "scripts/sweep.R": b"q()",
                "figures/2026/calibration.mystery": b"\x80\x00", "figures/2026/axes.pdf": b"figure"}
    ignored = {"unrelated.docx": b"unrelated", "notes.pdf": b"other", ".env": b"private",
               "figures/notes.docx": b"private", "scripts-backup/other.py": b"other",
               "mix/personal.pdf": b"other", "mix/certificate.pem": b"private",
               "letters/plot.py": b"private", "code/.git/HEAD": b"private", "code/model.py": b"other",
               "data/project.sqlite3": b"other project", "data/main.tex": b"other project",
               "plots/old.paperproject/main.tex": b"other project", "charts/main.tex": b"other project",
               "charts/data.bin": b"other project"}
    state, objects, _, _ = _new(tmp_path, selected | ignored)
    assert snapshot.by_path(state, objects) == selected
    assert all(item.read_only and item.encoding is None for item in state.files if not item.occurrence_ids)
    original = snapshot.capture_original(state, objects)
    anchor = state.nodes[0].anchor
    state.proposals = [Proposal(id="change", status="accept", source_anchors=[anchor],
                                suggested_ops=[PatchOp(op="replace", anchor=anchor,
                                                       new_text="Cloud bands move at dusk.")])]
    merged = apply_patches(state, objects).merged
    revised = snapshot.revised_snapshot(state, merged)
    assert revised["tree_sha256"] != original["tree_sha256"]
    assert snapshot.by_path(state, merged) == (selected | {
        "main.tex": b"Cloud bands move at dusk.\n\\input{mix/chapter}\n",
    })
    assert snapshot.read_original(state.project.project_dir)[1] == selected


@pytest.mark.parametrize("corrupt", ["blob", "index", "drop", "add", "layout", "folder"])
def test_changed_original_never_yields_a_partial_restore(tmp_path, corrupt):
    state, objects, _, project = _new(tmp_path, {"main.tex": b"Wind.\n", "measure.py": b"\x00\xff"})
    snapshot.capture_original(state, objects)
    root = project / "snapshots/original"
    if corrupt == "blob":
        (root / "source/measure.py").write_bytes(b"XX")
    elif corrupt == "drop":
        (root / "source/main.tex").unlink()
    elif corrupt == "add":
        (root / "source/other.txt").write_bytes(b"x")
    elif corrupt == "layout":
        path = root / "state.json"
        data = json.loads(path.read_bytes())
        data["pdf_pages"] = [{"page": 1, "image_filename": "unrelated.png", "width": 5, "height": 2}]
        path.write_text(json.dumps(data), encoding="utf-8")
    elif corrupt == "folder":
        (root / "source/new").mkdir()
    else:
        path = root / "manifest.json"
        path.write_text('{"files": [{"path": "../unrelated"}]}', encoding="utf-8")
    with pytest.raises(ValueError, match="snapshot"):
        snapshot.read_original_bundle(project)


def test_mid_capture_failure_is_retryable_and_does_not_touch_input(tmp_path, monkeypatch):
    state, objects, root, project = _new(tmp_path, {"main.tex": b"Rain.", "run.py": b"1"})
    write = snapshot._write

    def fail_on_state(path, data):
        if path.name == "state.json":
            raise OSError("injected interruption")
        write(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(snapshot, "_write", fail_on_state)
        with pytest.raises(OSError, match="interruption"):
            snapshot.capture_original(state, objects)
    assert not list((project / "snapshots").iterdir())
    assert (root / "main.tex").read_bytes() == b"Rain."
    snapshot.capture_original(state, objects)
    assert snapshot.read_original_bundle(project)[1] == objects


def test_independent_import_revision_rejects_a_self_consistent_replacement(tmp_path):
    state, objects, _, project = _new(tmp_path, {"main.tex": b"River fog."})
    store = ProjectStore(project)
    initial = store.create(state, objects)
    alternate, data, _, _ = _new(tmp_path / "other", {"main.tex": b"Mountain fog."})
    alternate.project = initial.project.model_copy()
    # Internally valid checksums and matching project ID, wrong source bytes.
    snapshot.capture_original(alternate, data)
    with pytest.raises(ValueError, match="import revision"):
        snapshot.read_original_bundle(project)
    assert store.load() == initial and store.history() == []


def test_shifted_asset_during_import_and_linked_snapshot_are_rejected(tmp_path, monkeypatch):
    files = {"main.tex": b"Wind.", "figure.eps": b"original"}
    state, objects, source, project = _new(tmp_path, files, directory=True)
    bundle = ingest(source)
    (source / "figure.eps").unlink()
    with pytest.raises(ValueError, match="changed during import"):
        snapshot.complete_bundle(bundle, source, project)
    snapshot.capture_original(state, objects)
    linked = project / "snapshots/original/source/figure.eps"
    real = Path.lstat

    def reparse_point(self, *args, **kwargs):
        info = real(self, *args, **kwargs)
        if self == linked:
            return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        return info

    monkeypatch.setattr(Path, "lstat", reparse_point)
    with pytest.raises(ValueError, match="Linked path"):
        snapshot.read_original_bundle(project)


def test_preflight_rejects_paths_and_bad_source_inventory(tmp_path):
    state, objects, _, project = _new(tmp_path, {"main.tex": b"Wind."})
    with pytest.raises(ValueError):
        snapshot.revised_snapshot(state, {})
    with pytest.raises(ValueError):
        snapshot.revised_snapshot(state, objects | {"extra": b"x"})
    for folder in ("../outside", "main.tex", "a/./b", "CON", r"dir\file", "D:" + "/outside"):
        state.source_directories = [folder]
        with pytest.raises(ValueError):
            snapshot.capture_original(state, objects)
    assert not project.exists()
    state.source_directories = []
    with pytest.raises(ValueError, match="SHA-256"):
        snapshot.capture_original(state, dict.fromkeys(objects, b"forged"))
    assert not (project / "snapshots/original").exists()


@pytest.mark.parametrize("merge", [apply_patches, render_merged_preview])
def test_patch_and_preview_only_accept_the_reviewed_binary_inventory(tmp_path, merge):
    state, objects, _, _ = _new(tmp_path, {"main.tex": b"Rain.", "figure.eps": b"\xff\x10"})
    merge(state, objects)
    with pytest.raises(PatchError, match="stale_source"):
        merge(state, objects | {"unindexed": b"additional"})
    with pytest.raises(PatchError, match="stale_source"):
        merge(state, objects | {state.files[1].id: b"\x00\x10"})
    state.files.append(state.files[0].model_copy())
    with pytest.raises(PatchError, match="stale_source"):
        merge(state, objects)


def test_managed_rollback_restores_bytes_inventory_layout_and_history_atomically(tmp_path):
    files = {"main.tex": b"Fog.\r\n", "figures/panel.dat": bytes(range(32)),
             "layout.sty": b"old", "scripts/draw.py": b"print(8)"}
    state, objects, source, project = _new(tmp_path, files, directory=True)
    state.pdf_pages = [PdfPageInfo(page=1, width=600, height=800, image_filename="before_p001.png")]
    snapshot.capture_original(state, objects)
    store = ProjectStore(project)
    initial = store.create(state, objects)
    changed, assets, _, _ = _new(tmp_path / "update", {
        "main.tex": b"Rain.", "figures/panel.dat": b"changed", "new/alternate.style7": b"additional",
    }, directory=True)
    changed.project = initial.project.model_copy()
    current = store.sync_sources(changed, assets, expected_version=0)
    assert not current.pdf_pages and current.source_directories == ["figures", "new"]
    (source / "main.tex").write_bytes(b"Author workspace edit.")
    previous, baseline = snapshot.read_original_bundle(project)
    previous.project.version = current.project.version

    def restore(hook=None):
        return store.sync_sources(previous, baseline, action="rollback_project",
                                  expected_version=previous.project.version, before_commit=hook)

    def interrupted(saved):
        assert saved.files == initial.files and saved.pdf_pages == initial.pdf_pages
        raise OSError("layout publication interrupted")

    with pytest.raises(OSError, match="interrupted"):
        restore(interrupted)
    assert store.load() == current
    assert [event.action for event in store.history()] == ["sync_external_source"]
    reset = restore()
    assert reset.pdf_pages == initial.pdf_pages and reset.nodes == initial.nodes
    assert reset.source_directories == initial.source_directories
    assert snapshot.by_path(reset, {f.id: store.read_object(f.sha256) for f in reset.files}) == files
    assert (source / "main.tex").read_bytes() == b"Author workspace edit."
    assert store.history()[-1].action == "rollback_project"
    with pytest.raises(VersionConflict):
        restore()
    assert store.undo(expected_version=reset.project.version).files == current.files
    assert store.redo(expected_version=reset.project.version + 1).files == initial.files


def _pdf(*lines):
    fitz = _pymupdf()
    if not fitz:
        pytest.skip("optional PDF test fixture generator unavailable")
    with fitz.open() as doc:
        page = doc.new_page()
        for i, line in enumerate(lines):
            page.insert_text((40, 50 + 28 * i), line, fontsize=10)
        return doc.tobytes()


def test_layout_recovery_rebuilds_only_digest_aliases_and_checks_geometry(tmp_path, monkeypatch):
    state, objects, _, project = _new(tmp_path, {"main.tex": b"Winter winds reach the western shore."})
    pdf = _pdf("Winter winds reach the western shore.")
    digest = sha256(pdf).hexdigest()
    state.companion_pdf_sha256 = digest
    state.pdf_pages = [PdfPageInfo(page=1, width=595, height=842, image_filename="../../outside.png")]
    store = ProjectStore(project)
    store.create(state, objects)
    store._put_object(digest, pdf)
    assert snapshot.prewarm_layout(store, state) == {"before": digest}
    cache = project / "artifacts/by-sha256" / digest
    assert (cache / "original.pdf").read_bytes() == pdf
    image = cache / "before_p001.png"
    assert image.read_bytes().startswith(b"\x89PNG")
    assert not (project / "artifacts/render").exists()
    assert not (project / "artifacts/outside.png").exists()
    with monkeypatch.context() as patch:
        patch.setattr(snapshot, "render_pdf_pages", lambda *a, **kw: pytest.fail("redundant render"))
        snapshot.prewarm_layout(store, state)
    image.unlink()
    state.pdf_pages[0].width += 1
    with pytest.raises(ValueError, match="layout"):
        snapshot.prewarm_layout(store, state)
    assert not image.exists()
    assert store.load().project.version == 0


def test_companion_requires_actual_alignment_and_keeps_visual_comparison(tmp_path):
    title = "Winter winds around the coastal ridge"
    body = "Independent sensors recorded stronger winds near the western shore."
    raw = (r"\title{" + title + "}\n\\begin{document}\n" + body + "\n\\end{document}").encode()
    state, _, _, _ = _new(tmp_path, {"main.tex": raw})
    actual = _pdf(title, body)
    assessment = assess_companion(state, actual)
    assert assessment["status"] == "matched" and assessment["causal_attribution"]
    assert assessment["metrics"]["source_coverage"] == 1
    assert assessment["pdf_sha256"] == sha256(actual).hexdigest()
    different = _pdf(title, "Biologists counted moths at twilight above the desert plateau.")
    wrong = assess_companion(state, different)
    assert wrong["status"] == "mismatch" and not wrong["causal_attribution"]
    assert wrong["metrics"]["title_coverage"] == 1
    assert "Visual comparison only" in wrong["warning"]
    assert assess_companion(state, _pdf())["status"] == "unverified"
    assert not assess_companion(state, b"%PDF-broken")["causal_attribution"]
    assert assess_companion(state, actual, compiled_from_source=True)["compiled_from_source"]
    anchor = state.nodes[-2].anchor.model_copy(deep=True)
    anchor.pdf_page, anchor.pdf_match_confidence = 1, "exact"
    anchor.pdf_rects = [[.1, .1, .2, .2]]
    anchor.pdf_page_rects = {1: anchor.pdf_rects}
    state.pdf_pages = [PdfPageInfo(page=1, width=620, height=780, image_filename="before_p001.png")]
    state.proposals = [Proposal(source_anchors=[anchor], match_confidence="exact",
                                suggested_ops=[PatchOp(op="delete", anchor=anchor.model_copy(deep=True))])]
    clear_companion_locations(state.proposals)
    proposal = state.proposals[0]
    assert proposal.match_confidence == "unmatched"
    for item in (proposal.source_anchors[0], proposal.suggested_ops[0].anchor):
        assert item.pdf_page is None and not item.pdf_rects and not item.pdf_page_rects
    assert state.pdf_pages[0].image_filename == "before_p001.png"


def test_short_shared_phrase_or_reordered_word_bag_is_insufficient(tmp_path):
    raw = b"Seabirds gather around the western marsh before the first frost."
    state, _, _, _ = _new(tmp_path, {"main.tex": raw})
    reordered = _pdf("frost first the before marsh western the around gather Seabirds")
    assessment = assess_companion(state, reordered)
    assert assessment["metrics"]["term_coverage"] == 1
    assert not assessment["causal_attribution"]
    assert not assess_companion(state, _pdf("Seabirds gather around"))["causal_attribution"]


def test_companion_changed_sign_or_passage_order_cannot_certify_an_edit(tmp_path):
    first = "Seabirds gather around the western marsh before the first frost."
    last = "We observed a difference of +5 percent across all three stations."
    state, _, _, _ = _new(tmp_path, {"main.tex": (first + "\n\n" + last).encode()})
    assert assess_companion(state, _pdf(first, last))["causal_attribution"]
    assert not assess_companion(state, _pdf(last, first))["causal_attribution"]
    assert not assess_companion(state, _pdf(first, last.replace("+5", "-5")))["causal_attribution"]


def test_layout_transition_recovers_added_removed_and_replaced_aliases_after_late_failure(tmp_path):
    state, objects, _, project = _new(tmp_path, {"main.tex": b"Wind."})
    state.companion_pdf_sha256 = "a" * 64
    state.pdf_pages = [PdfPageInfo(page=1, width=1, height=1, image_filename="ignored")]
    store = ProjectStore(project)
    previous = store.create(state, objects)
    target = previous.model_copy(deep=True)
    target.companion_pdf_sha256 = None
    target.revised_pdf_sha256 = "b" * 64
    target.pdf_pages = [PdfPageInfo(page=1, side="after", width=1, height=1, image_filename="ignored")]
    aliases = project / "artifacts"
    original = aliases / "pdf/original.pdf"
    revised = aliases / "pdf/revised.pdf"
    before = aliases / "render/before_p001.png"
    after = aliases / "render/after_p001.png"
    extra = aliases / "render/before_p901.png"
    original.parent.mkdir(parents=True)
    before.parent.mkdir(parents=True)
    original.write_bytes(b"author")
    before.write_bytes(b"before")
    extra.write_bytes(b"unrelated")
    with pytest.raises(OSError, match="failure after publication"):
        with snapshot.layout_transition(store, previous, target) as protect, store.atomic():
            protect()
            original.unlink()
            before.write_bytes(b"wrong")
            after.write_bytes(b"after")
            revised.write_bytes(b"replacement")
            store.save(target, action="attach_pdf", expected_version=0)
            raise OSError("failure after publication")
    assert store.load() == previous
    assert before.read_bytes() == b"before" and original.read_bytes() == b"author"
    assert not after.exists() and not revised.exists() and extra.read_bytes() == b"unrelated"
    with pytest.raises(VersionConflict):
        with snapshot.layout_transition(store, previous, target):
            original.write_bytes(b"another writer committed first")
            raise VersionConflict(0, 1)
    assert original.read_bytes() == b"another writer committed first"


@pytest.mark.parametrize("cache_failure", ["missing", "corrupt"])
def test_service_rolls_back_synced_assets_after_reopen_and_protects_external_input(tmp_path, cache_failure):
    from paperstudio.service import PaperStudioService

    text = "Independent sensors observed wind at the three stations."
    files = {"main.tex": text.encode(), "figures/grid.unfamiliar": b"\x00\xff",
             "calc.py": b"print(4)", "source.sty": b"% source"}
    _, _, source, project = _new(tmp_path, files)
    companion = tmp_path / "independent.pdf"
    companion.write_bytes(_pdf(text))
    svc = PaperStudioService()
    pid = svc.open_project(source / "main.tex", project, companion_pdf=companion).id
    initial = svc.get_state(pid)
    baseline = snapshot.read_original(project)
    assert baseline[1] == files
    assert initial.companion_assessment["causal_attribution"]
    aliases = project / "artifacts"
    before = aliases / "render/before_p001.png"
    raster = before.read_bytes()
    receipt = initial.ingest_metadata["import_layout"]["before"]
    assert receipt["images"][before.name] == sha256(raster).hexdigest()
    changed = svc.sync_external_source(pid, {
        "main.tex": b"Storm clouds approached the stations.",
        "figures/grid.unfamiliar": b"changed", "new/added.asset": b"extra",
    })
    assert "new/added.asset" in {f.path for f in changed.files}
    assert not before.exists()
    (source / "main.tex").write_bytes(b"Unrelated author edit.")
    svc.close_project(pid)
    cached = aliases / "by-sha256" / initial.companion_pdf_sha256 / before.name
    if cache_failure == "missing":
        cached.unlink()
    else:
        cached.write_bytes(b"corrupt raster")
    session = PaperStudioService()
    session.load_project(project)
    reset = session.rollback_project(pid, expected_version=changed.project.version)
    assert reset.files == initial.files and reset.pdf_pages == initial.pdf_pages
    assert reset.companion_assessment == initial.companion_assessment
    assert (aliases / "pdf/original.pdf").read_bytes() == companion.read_bytes()
    assert before.read_bytes() == raster
    assert snapshot.read_original(project) == baseline
    assert (source / "main.tex").read_bytes() == b"Unrelated author edit."
    assert session.undo(pid).files == changed.files
    assert session.redo(pid).files == initial.files


def test_service_rescinds_stale_highlights_but_keeps_mismatched_pdf(tmp_path):
    from paperstudio.service import PaperStudioService

    words = "The lighthouse recorded regular fog along the northwest channel."
    _, _, source, project = _new(tmp_path, {"main.tex": words.encode()})
    companion = tmp_path / "paper.pdf"
    companion.write_bytes(_pdf(words))
    svc = PaperStudioService()
    pid = svc.open_project(source / "main.tex", project, companion_pdf=companion).id
    proposal = Proposal(source_anchors=[svc.get_state(pid).nodes[0].anchor])
    active = svc.add_proposals(pid, [proposal])
    assert active.proposals[0].source_anchors[0].pdf_page == 1
    companion.write_bytes(_pdf("Researchers detected butterflies above the eastern plateau."))
    updated = svc.attach_pdf(pid, companion)
    assert updated.companion_assessment["status"] == "mismatch"
    assert not updated.companion_assessment["causal_attribution"]
    assert updated.proposals[0].source_anchors[0].pdf_page is None
    assert updated.proposals[0].match_confidence == "unmatched"
    assert updated.pdf_pages and (project / "artifacts/pdf/original.pdf").read_bytes() == companion.read_bytes()


def test_service_late_failure_restores_database_sidecars_and_page_aliases(tmp_path, monkeypatch):
    from paperstudio import service

    text = "Station logs recorded brief showers over the northern valley."
    _, _, source, project = _new(tmp_path, {"main.tex": text.encode()})
    companion = tmp_path / "gauges.pdf"
    companion.write_bytes(_pdf(text))
    svc = service.PaperStudioService()
    pid = svc.open_project(source, project, companion_pdf=companion).id
    current = svc.sync_external_source(pid, {"main.tex": b"Fresh changes."})
    aliases = project / "artifacts"
    record = aliases / "analysis/latest.json"
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_bytes(b"previous measurements")
    before = aliases / "render/before_p001.png"
    original = aliases / "pdf/original.pdf"
    assert not before.exists() and not original.exists()

    def fail_late(*args):
        assert before.exists() and original.exists() and not record.exists()
        raise OSError("injected evidence publication failure")

    monkeypatch.setattr(service, "_publish_evidence", fail_late)
    with pytest.raises(OSError, match="injected evidence"):
        svc.rollback_project(pid)
    assert svc.get_state(pid) == current
    assert not before.exists() and not original.exists()
    assert record.read_bytes() == b"previous measurements"


def _graphic_pair(kind, color, words):
    fitz = _pymupdf()
    if not fitz:
        pytest.skip("optional graphics backend unavailable")
    with fitz.open() as figure, fitz.open() as manuscript:
        area = fitz.Rect(10, 10, 90, 55)
        plot = figure.new_page(width=100, height=70)
        plot.draw_rect(area, fill=color)
        page = manuscript.new_page()
        page.insert_text((50, 50), words, fontsize=10)
        target = fitz.Rect(50, 130, 250, 270)
        if kind == "vector":
            asset = figure.tobytes()
            page.show_pdf_page(target, figure, 0)
        else:
            pix = plot.get_pixmap().tobytes("png")
            if kind == "raster":
                asset = pix
                page.insert_image(target, stream=asset)
            else:
                with fitz.open() as wrapped:
                    p = wrapped.new_page(width=100, height=70)
                    p.insert_image(p.rect, stream=pix)
                    asset = wrapped.tobytes()
                    page.show_pdf_page(target, wrapped, 0)
        return asset, manuscript.tobytes()


@pytest.mark.parametrize("kind", ["vector", "raster", "wrapped_raster"])
def test_identical_pdf_text_cannot_hide_a_changed_figure(tmp_path, kind):
    text = "Wind sensors recorded stronger gusts along the entire western coastline."
    source, companion = _graphic_pair(kind, (0, 0, 1), text)
    _, wrong = _graphic_pair(kind, (1, 0, 0), text)
    suffix = ".png" if kind == "raster" else ".pdf"
    state, objects, _, _ = _new(tmp_path, {
        "main.tex": (text + "\n\\begin{figure}\\includegraphics{figures/wind}\\end{figure}").encode(),
        "figures/wind" + suffix: source,
        "figures/unused.pdf": b"unrelated file",
    })
    correct = assess_companion(state, companion, objects=objects)
    assert correct["status"] == "matched"
    assert correct["graphics"]["matched"] == 1
    receipt = correct["graphics"]["assets"][0]
    assert receipt["pages"] == [1] and receipt["source_sha256"] == sha256(source).hexdigest()
    changed = assess_companion(state, wrong, objects=snapshot.by_path(state, objects))
    assert changed["metrics"]["source_coverage"] == 1
    assert changed["status"] == "mismatch"
    assert changed["graphics"]["mismatch"] == 1 and not changed["causal_attribution"]
    assert not assess_companion(state, companion)["causal_attribution"]


def test_unverifiable_vector_asset_or_repacked_pdf_remains_visual_only(tmp_path):
    text = "Weather stations recorded mild temperatures over the low northern hills."
    state, objects, _, _ = _new(tmp_path, {
        "main.tex": (text + "\n\\graphicspath{{figures/}}\n\\includegraphics{wind.pdf}").encode(),
        "figures/wind.pdf": b"not a readable drawing",
    })
    result = assess_companion(state, _pdf(text), objects=objects)
    assert result["graphics"]["unverified"] == 1
    assert result["status"] == "unverified" and not result["causal_attribution"]
