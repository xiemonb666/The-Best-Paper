"""Portable TeX import through actual directory entries and snapshot capture."""

from pathlib import Path

import pytest

from paperstudio.ingest import ingest
from paperstudio.ingest.tex_metrics import analyze_tex_tree
from paperstudio.models import Project, ProjectState
from paperstudio.storage import snapshot


def _write(root: Path, files: dict[str, str]) -> Path:
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(content.encode())
    return root / "main.tex"


@pytest.mark.parametrize("directory", [False, True])
def test_case_only_reference_holds_without_opening_an_alias(tmp_path, directory):
    entry = _write(tmp_path / "src", {
        "main.tex": r"First.\input{Parts/season} Last.",
        "parts/Season.TEX": "Must not be counted.",
    })
    source = entry.parent if directory else entry
    bundle = ingest(source)
    project = tmp_path / "project"
    dirs = snapshot.complete_bundle(bundle, source, project)
    assert bundle.metadata["tex_path_issues"] == [{
        "status": "HOLD", "reason": "CASE_MISMATCH", "at": "Parts/season",
        "facts": {"unique_candidate": "parts/Season.TEX"},
    }]
    assert any("CASE_MISMATCH" in warning and "parts/Season.TEX" in warning
               for warning in bundle.warnings)
    assert bundle.metadata["tex_metrics"]["status"] == "REVIEW_REQUIRED"
    assert bundle.metadata["tex_metrics"]["regions"]["main_body"]["prose_words"] == 2
    assert [f.path for f in bundle.files if f.occurrence_ids] == ["main.tex"]
    state = ProjectState(
        project=Project(name="Draft", project_dir=str(project), format="latex", entrypoint="main.tex"),
        files=bundle.files, nodes=bundle.nodes, source_directories=dirs, ingest_metadata=bundle.metadata,
    )
    snapshot.capture_original(state, bundle.objects)
    restored, objects = snapshot.read_original_bundle(project)
    assert restored.ingest_metadata["tex_path_issues"] == bundle.metadata["tex_path_issues"]
    assert snapshot.by_path(restored, objects) == {
        f.path: (entry.parent / f.path).read_bytes() for f in bundle.files
    }
    if directory:
        assert "parts/Season.TEX" in snapshot.by_path(restored, objects)


def test_exact_sibling_beats_root_case_variant_and_preserves_all_bytes(tmp_path):
    source = _write(tmp_path / "src", {
        "main.tex": r"\input{Book/Intro}",
        "Book/Intro.tex": r"\input{notes}",
        "NOTES.tex": "A different paper.",
        "Book/notes.tex": "Cold air.\r\n",
    })
    bundle = ingest(source)
    snapshot.complete_bundle(bundle, source, tmp_path / "project")
    assert not bundle.metadata.get("tex_path_issues")
    assert {f.path for f in bundle.files} == {"main.tex", "Book/Intro.tex", "Book/notes.tex"}
    assert bundle.metadata["tex_metrics"]["regions"]["main_body"]["prose_words"] == 2
    assert b"Cold air.\r\n" in bundle.objects.values()


def test_case_collision_blocks_instead_of_picking_first(tmp_path, monkeypatch):
    source = _write(tmp_path / "src", {"main.tex": r"\input{observations}", "Observations.tex": "Wind."})
    real = Path.iterdir

    def directory_entries(path):
        # Emulate a case-sensitive source volume on a Windows test machine.
        yield from real(path)
        if path == source.parent:
            yield path / "OBSERVATIONS.tex"

    lstat = Path.lstat

    def file_info(path):
        if path.name == "OBSERVATIONS.tex":
            return lstat(source.parent / "Observations.tex")
        return lstat(path)

    monkeypatch.setattr(Path, "iterdir", directory_entries)
    monkeypatch.setattr(Path, "lstat", file_info)
    bundle = ingest(source)
    assert bundle.metadata["tex_path_issues"] == [
        {"status": "BLOCK", "reason": "AMBIGUOUS_PATH", "at": "observations", "facts": {}},
    ]
    with pytest.raises(ValueError, match="AMBIGUOUS_PATH"):
        snapshot.complete_bundle(bundle, source, tmp_path / "project")

    # Exact lookup is unambiguous, but copying both spellings to a portable
    # snapshot would lose one file. Validate again against physical inventory.
    source.write_bytes(rb"\input{Observations}")
    exact = ingest(source)
    assert not exact.metadata.get("tex_path_issues")
    assert b"Wind." in exact.objects.values()
    with pytest.raises(ValueError, match="AMBIGUOUS_PATH"):
        snapshot.complete_bundle(exact, source.parent, tmp_path / "project")


@pytest.mark.parametrize("alias", ["Volume/second.tex", "volume/FIRST.tex"])
def test_declared_inventory_rejects_even_parent_directory_collisions(tmp_path, alias):
    source = _write(tmp_path / "src", {"main.tex": r"\input{volume/first}", "volume/first.tex": "Dry."})
    bundle = ingest(source)
    bundle.files.append(bundle.files[-1].model_copy(update={"id": "other", "path": alias}))
    with pytest.raises(ValueError, match="AMBIGUOUS_PATH"):
        snapshot.complete_bundle(bundle, source, tmp_path / "project")


@pytest.mark.parametrize("ref", ["../notes", "./sub/../notes", "/notes", "Z:" + "/notes", r"..\notes"])
def test_active_unsafe_path_never_reaches_snapshot(tmp_path, ref):
    source = _write(tmp_path / "src", {
        "main.tex": r"\input{unit/notes}",
        "unit/notes.tex": rf"\input{{{ref}}}",
        "notes.tex": "Must not be read.",
    })
    bundle = ingest(source)
    assert b"Must not be read." not in bundle.objects.values()
    with pytest.raises(ValueError, match="UNSAFE_PATH"):
        snapshot.complete_bundle(bundle, source, tmp_path / "project")


def test_only_active_missing_targets_hold_including_macro_expansion(tmp_path):
    source = _write(tmp_path / "src", {
        "main.tex": (r"\iffalse\input{../notes}\fi % \input{wrong}" "\n"
                     r"\newcommand{\where}{absent}\input{\where}"),
    })
    bundle = ingest(source)
    snapshot.complete_bundle(bundle, source, tmp_path / "project")
    assert bundle.metadata["tex_path_issues"] == [
        {"status": "HOLD", "reason": "MISSING_TARGET", "at": "absent", "facts": {}},
    ]
    assert any("MISSING_TARGET" in message for message in bundle.warnings)


def test_case_change_between_parse_and_capture_is_not_silently_accepted(tmp_path):
    source = _write(tmp_path / "src", {"main.tex": r"\input{notes}", "notes.tex": "Air."})
    bundle = ingest(source)
    (source.parent / "notes.tex").rename(source.parent / "temp.tex")
    (source.parent / "temp.tex").rename(source.parent / "Notes.tex")
    with pytest.raises(ValueError, match="CASE_MISMATCH"):
        snapshot.complete_bundle(bundle, source, tmp_path / "project")


def test_sealed_metrics_cannot_normalize_away_parent_traversal(tmp_path):
    report = analyze_tex_tree(tmp_path, "nested/main.tex", files={
        "nested/main.tex": rb"\input{../notes}",
        "notes.tex": b"Must not count.",
    })
    assert report["status"] == "REVIEW_REQUIRED"
    assert report["regions"]["main_body"]["prose_words"] == 0
