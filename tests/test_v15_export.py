"""New synthetic release cases, including opaque assets, nested files and both privacy modes."""

import gzip
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import struct
from zipfile import ZIP_DEFLATED, ZipFile
import zlib

from pypdf import PdfWriter
import pytest

from paperstudio.ingest import SourceMap
from paperstudio.models import PatchOp, Project, ProjectState, Proposal, SourceFile, ValidationReport
from paperstudio.patch import apply_patches
from paperstudio.patch.export import detect_tex_compilers, export_files, restore_export
from paperstudio.release import (
    ExportLeak, build_export_zip, redact_metadata, scan_export_bytes, verify_export_tree,
)
from paperstudio.release.package import EXPORT_MANIFEST
from paperstudio.release.review import build_diagnosis_bundle_bytes, build_review_bundle_bytes
from paperstudio.service import PaperStudioService


def _zip(name, data, *, comment=b""):
    buf = BytesIO()
    with ZipFile(buf, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr(name, data)
        archive.comment = comment
    return buf.getvalue()


def _pdf(**metadata):
    buf = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.add_metadata({"/" + k: v for k, v in metadata.items()})
    writer.write(buf)
    return buf.getvalue()


def _png_chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def _posix(*parts):
    return "/".join(("", *parts))


def _share(*parts):
    return chr(92).join(("", "", *parts))


def _drive(letter, *parts):
    return chr(92).join((letter + ":", *parts)).encode()


def _file_uri(*parts):
    return "file:" + "/" * 2 + _posix(*parts)


@pytest.mark.parametrize("member, content", [
    ("notes.log", b"run location " + _drive("D", "Example Lab", "work", "notes.aux")),
    ("notes.aux", b"source=" + _posix("Users", "atlas", "notes.tex").encode()),
    ("build.fls", b"PWD " + _posix("home", "fixture", "sources").encode()),
    ("queue.txt", b"share:" + _share("filestore-03", "group", "source").encode()),
    ("queue.log", _share("?", "UNC", "storage", "group", "source").encode()),
    ("data.xml", b"<UserName>ObserverProduction</UserName>"),
    ("folder/", b"unexpected directory contents"),
    ("tmp.md", b"path:" + _posix("srv", "manuscripts", "source").encode()),
    ("metadata.xml", ("<file>" + _file_uri("tmp", "build", "result") + "</file>").encode()),
    ("note.htm", b"&#x2f;Users&#x2f;internal&#x2f;tree"),
    ("note.json", b'{"run":[{"username":"privateLogin"}]}'),
    ("note.json", b'{"run":[{"hostName":"labStation"}]}'),
    ("note.json", b'{"out":"%252Fhome%252Ffixture%252Fmain"}'),
    ("note.json", json.dumps({"value": _posix("Users", "Fixture", "file")})
     .replace("/", chr(92) + "u002f").encode()),
    ("note.json", json.dumps({"value": _share("fileshare", "private", "file")}).encode()),
    ("note.json", b'{"key":"x","key":"y"}'),
    ("supplement.bin", b"\0\0test\0" + _drive("C", "Users", "helper-folder", "doc") + b"\xff"),
    ("data.csv", ("column," + _posix("home", "synthetic", "work")).encode("utf-16")),
    ("nested.txt", b"relative/ClosedReview.paperproject/objects"),
    ("report.xml", b"<host>DESKTOP-F1XTURE</host>"),
    ("extra.synctex.gz", gzip.compress(b"Input:1:" + _posix("home", "writer", "src").encode())),
    ("appendix.pdf", _pdf(Title="Results from " + _posix("home", "team", "private"))),
    ("appendix.pdf", _pdf(Author="Synthetic Byline")),
    ("appendix.pdf", _pdf(UserName="SyntheticLogin")),
    ("notes.png", b"\x89PNG\r\n\x1a\n" + _png_chunk(
        b"zTXt", b"Comment\0\0" + zlib.compress(_posix("Users", "path").encode()),
    )),
    ("report.pdf", b"%PDF-1.7\n1 0 obj << /Type /Catalog >>"),
    ("broken.zip", b"PK\x03\x04invalid"),
    ("attachment.7z", b"unreadable archive"),
    ("../escape.txt", b"public bytes"),
])
def test_nested_leaks_and_uninspectable_members_fail_closed(member, content):
    payload = _zip("supplement.zip", _zip(member, content))
    with pytest.raises(ExportLeak) as failure:
        scan_export_bytes(payload)
    assert "synthetic" not in str(failure.value).lower()
    assert "privateLogin" not in str(failure.value)
    assert _posix("home") not in str(failure.value)


def test_scans_comments_disguised_archives_depth_and_both_machine_identities(monkeypatch):
    monkeypatch.setenv("USERNAME", "SyntheticReader17")
    monkeypatch.setenv("COMPUTERNAME", "SyntheticLab901")
    for name, data in (
        ("ok.zip", _zip("hidden.txt", b"Content", comment=b"by SyntheticReader17")),
        ("ok.bin", _zip("note", b"built on syntheticLAB901")),
        ("SyntheticLab901/report", b"report"),
        ("readme", b"see InboxSynthetic/a.txt"),
    ):
        with pytest.raises(ExportLeak):
            scan_export_bytes(_zip(name, data), project_dir="private/InboxSynthetic")
    nested = b"public"
    for _ in range(10):
        nested = _zip("payload", nested)
    with pytest.raises(ExportLeak, match="limit"):
        scan_export_bytes(nested)


def test_benign_paths_tex_commands_urls_and_binary_assets_are_lossless():
    files = {
        "paper.tex": rb"\newif\iffrost\input{chapters/snow}" + b"\r\n",
        "research/plot.log": b"relative plots/month.png, ratio 3/4, see https:" + b"/" * 2 + b"example.org/q/data\n",
        "calibration.bin": bytes(range(256)),
        "context.json": json.dumps({"tex": r"\newif\iffrost\input{chapters/snow}"}).encode(),
        "figures/report.pdf": _pdf(Author="Anonymous authors", Creator="Local Typesetter"),
        "supplement.zip": _zip("chapters/snow.tex", b"Fresh snowfall."),
    }
    payload = build_export_zip(files, directories=["empty", "figures"])
    with ZipFile(BytesIO(payload)) as archive:
        manifest = json.loads(archive.read(EXPORT_MANIFEST))
        assert manifest["export_mode"] == "anonymous"
        assert manifest["files"] == {name: sha256(raw).hexdigest() for name, raw in files.items()}
        assert all(archive.read(name) == raw for name, raw in files.items())
        assert "empty/" in archive.namelist()
    assert build_export_zip(files, directories=["empty", "figures"]) == payload


def test_redact_only_generated_metadata_and_keep_private_explicit(monkeypatch):
    monkeypatch.setenv("COMPUTERNAME", "FrostNode91")
    state = {"nested": [{"project_dir": "private", "detail": "Source in " + _posix("home", "guest", "run")},
                        {"machineName": "unnamed", "detail": "warning on FrostNode91"}]}
    assert redact_metadata(state) == {"nested": [{"detail": "[redacted]"}, {"detail": "[redacted]"}]}
    raw = json.dumps(state).encode()
    with pytest.raises(ExportLeak):
        build_export_zip({"report.json": raw})
    with pytest.raises(ValueError, match="private_audit"):
        build_export_zip({"report.json": raw}, export_mode="typo")
    private = build_export_zip({"report.json": raw}, export_mode="private_audit")
    with ZipFile(BytesIO(private)) as archive:
        assert archive.read("report.json") == raw
        assert json.loads(archive.read(EXPORT_MANIFEST))["export_mode"] == "private_audit"


def _manuscript(tmp_path, companion=b"\x00\xff"):
    raw = b"Samples are stable.\r\n"
    paper = SourceFile(path="paper.md", sha256=sha256(raw).hexdigest(), size_bytes=len(raw))
    asset = SourceFile(path="assets/probe.dat", sha256=sha256(companion).hexdigest(),
                       size_bytes=len(companion), encoding=None, read_only=True)
    anchor = SourceMap(raw).anchor(paper.id, 0, len(raw) - 2)
    proposal = Proposal(
        status="accept", source_anchors=[anchor],
        suggested_ops=[PatchOp(op="replace", anchor=anchor, new_text="Samples remain stable.")],
    )
    project = Project(name="Synthetic", project_dir=str(tmp_path / "private.paperproject"),
                      format="markdown", entrypoint=paper.path)
    state = ProjectState(project=project, files=[paper, asset], proposals=[proposal],
                         source_directories=["assets", "assets/empty"])
    inputs = {paper.id: raw, asset.id: companion}
    return state, inputs, apply_patches(state, inputs)


def test_directory_export_never_publishes_contaminated_source_or_changes_private_bytes(tmp_path):
    inputs = _manuscript(tmp_path, _zip("input.aux", _file_uri("home", "lab", "build").encode()))
    target = tmp_path / "release"
    with pytest.raises(ExportLeak):
        export_files(*inputs, target, validation=ValidationReport())
    assert not target.exists()
    private = export_files(*inputs, target, validation=ValidationReport(), export_mode="private_audit")
    assert private.export_mode == "private_audit" and private.success
    assert verify_export_tree(target)["export_mode"] == "private_audit"
    assert restore_export(target, tmp_path / "restored") == inputs[1]
    assert (tmp_path / "restored/assets/empty").is_dir()


@pytest.mark.parametrize("tamper", ["changes.diff", "assets/probe.dat", "extra.log", "reverse.json"])
def test_receipt_covers_every_file_and_prevents_partial_recovery(tmp_path, tamper):
    inputs = _manuscript(tmp_path)
    target = tmp_path / "release"
    export_files(*inputs, target, validation=ValidationReport(), export_mode="private_audit")
    receipt = verify_export_tree(target)
    assert set(receipt["files"]) == {"paper.md", "assets/probe.dat", "changes.diff", "reverse.json"}
    (target / tamper).write_bytes(b"changed")
    with pytest.raises(ValueError, match="SHA-256"):
        restore_export(target, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_both_bundle_types_hide_local_metadata_and_hash_what_was_packaged(tmp_path):
    path = tmp_path / "paper.md"
    path.write_bytes(b"# Reconstruction\r\n\r\nFrost clusters form in a chamber.\r\n")
    svc = PaperStudioService()
    project = svc.open_project(path, name="SeasonalChamber", project_dir=tmp_path / "WinterLab.paperproject")
    st = svc.get_state(project.id)
    node = next(n for n in st.nodes if "Frost clusters" in n.text)
    svc.add_proposals(project.id, [Proposal(id="sample", source_anchors=[node.anchor],
                                           actual_replacement_text="Ice clusters form in a chamber.")])
    for builder in (build_review_bundle_bytes, build_diagnosis_bundle_bytes):
        filename, payload = builder(svc, project.id)
        assert "SeasonalChamber" not in filename
        with ZipFile(BytesIO(payload)) as archive:
            entries = {info.filename: archive.read(info) for info in archive.infolist() if not info.is_dir()}
            assert not any(name.startswith("original_manuscript/") for name in entries)
            assert not ({"changes.diff", "reverse.json", "report.html"} & entries.keys())
            assert ("revised_manuscript/paper.md" in entries) == ("review_data.json" in entries)
            receipt = json.loads(entries.pop(EXPORT_MANIFEST))
            assert receipt["files"] == {k: sha256(v).hexdigest() for k, v in entries.items()}
            assert not any(b"WinterLab" in data or b"SeasonalChamber" in data for data in entries.values())
            if "review_data.json" in entries:
                data = json.loads(entries["review_data.json"])
                assert "project_dir" not in data["project"]
                assert data["signoffs_top"] == 0 and data["export_mode"] == "anonymous"
                assert set(data["citation_audits"]) == {"original", "revised"}
                assert data["citation_audit_scope"] == "revised"
                assert data["citation_audit"] == data["citation_audits"]["revised"]
                assert data["citation_audits"]["original"]["source_snapshot_sha256"] != (
                    data["citation_audits"]["revised"]["source_snapshot_sha256"]
                )
                assert data["analysis_binding"] != data["revised_analysis_binding"]
    name, payload = build_review_bundle_bytes(svc, project.id, export_mode="private_audit")
    assert "private_audit" in name
    with ZipFile(BytesIO(payload)) as archive:
        data = json.loads(archive.read("review_data.json"))
        assert data["project"]["project_dir"] == str(tmp_path / "WinterLab.paperproject")
        assert data["project"]["name"] == "SeasonalChamber"
        assert archive.read("original_manuscript/paper.md") == path.read_bytes()


def test_shared_compiler_detector_rejects_wrappers_and_relative_paths(tmp_path, monkeypatch):
    from paperstudio.patch import export

    suffix = ".exe" if os.name == "nt" else ""
    monkeypatch.setattr(export.shutil, "which", lambda name: {
        "pdflatex": str(tmp_path / ("pdflatex" + suffix)), "latexmk": str(tmp_path / "latexmk.cmd"),
        "tectonic": "./tectonic" + suffix,
    }.get(Path(name).stem))
    assert detect_tex_compilers() == {"pdflatex": str(tmp_path / ("pdflatex" + suffix))}


@pytest.mark.skipif(os.name != "nt", reason="Windows-specific MiKTeX discovery")
def test_shared_compiler_detector_finds_miktex_without_path(tmp_path, monkeypatch):
    from paperstudio.patch import export

    executable = tmp_path / "Programs/MiKTeX/miktex/bin/x64/pdflatex.exe"
    executable.parent.mkdir(parents=True)
    executable.touch()
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(export.shutil, "which", lambda name: None)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert detect_tex_compilers()["pdflatex"] == str(executable)


def test_full_review_hashes_both_binary_assets_and_preserves_empty_layout(tmp_path):
    svc = PaperStudioService()
    src = tmp_path / "tree"
    (src / "raw/unused").mkdir(parents=True)
    data = {
        "main.tex": b"\r\n".join([
            rb"\documentclass{article}", rb"\begin{document}", b"Snow layers form slowly.",
            rb"\cite{rain}\bibliography{reports}", rb"\end{document}", b"",
        ]),
        "raw/probe.zz9": bytes(range(256)),
        "reports.bib": b"@misc{rain,title={Rain droplets},year={2001}}\r\n",
        "tools.py": b"print('units')\r\n",
    }
    for path, content in data.items():
        (src / path).write_bytes(content)
    project = svc.open_project(src)
    (src / "raw/probe.zz9").write_bytes(b"later disk edit")
    cache = Path(project.project_dir) / "artifacts/analysis/per_edit_scores.json"
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text('{"candidate_hash":"stale"}', encoding="utf-8")
    with ZipFile(BytesIO(build_review_bundle_bytes(svc, project.id, export_mode="private_audit")[1])) as archive:
        assert "per_edit_independent_scores.json" not in archive.namelist()
        summary = json.loads(archive.read("review_data.json"))
        for side in ("original", "revised"):
            assert side + "_manuscript/raw/unused/" in archive.namelist()
            expected = summary["analysis"]["best_paper_audit"][side + "_source_sha256"]
            assert expected == {path: sha256(content).hexdigest() for path, content in data.items()}
            for path, content in data.items():
                assert archive.read(f"{side}_manuscript/{path}") == content
            report = summary["citation_audits"][side]
            assert report["total_bib_entries"] == report["total_cited_keys"] == 1
            assert report["analysis_binding"] == summary["analysis_binding"]
            assert report["undefined_keys"] == []


@pytest.mark.parametrize(("suffix", "text", "replacement"), [
    ("tex", rb"\begin{document}Granules form in a chamber \cite{frost}.\bibliography{refs}\end{document}",
     "frost,snow"),
    ("md", b"---\nbibliography: refs.bib\n---\nGranules form in a chamber [@frost].", "frost; @snow"),
])
def test_standalone_and_bundled_citation_summaries_follow_selection(tmp_path, suffix, text, replacement):
    from paperstudio.server.app import _collect_review_payload_pure

    src = tmp_path / f"notes.{suffix}"
    (tmp_path / "refs.bib").write_bytes(b"@misc{frost,title={Frost}}@misc{snow,title={Snow}}")
    src.write_bytes(text)
    svc = PaperStudioService()
    pid = svc.open_project(src).id
    n = next(n for n in svc.get_state(pid).nodes if "Granules" in n.text)
    svc.add_proposals(pid, [Proposal(id="cite", source_anchors=[n.anchor],
                                    actual_replacement_text=n.text.replace("frost", replacement))])
    for mode, keys in (("accepted", 1), ("preview", 2)):
        *_, citations, markdown, _, _ = _collect_review_payload_pure(svc, pid, mode)
        assert citations["total_cited_keys"] == keys
        summary = f"唯一引用键 {keys} ·"
        assert summary in markdown
        with ZipFile(BytesIO(build_review_bundle_bytes(svc, pid, mode)[1])) as archive:
            review = json.loads(archive.read("review_data.json"))
            assert review["citation_audits"]["original"]["total_cited_keys"] == 1
            assert review["citation_audits"]["revised"] == review["citation_audit"] == citations
            assert summary in archive.read("REVIEW_FOR_CHATGPT_AND_PEERS.md").decode()


def test_scientific_waiver_count_is_persisted_after_reload(tmp_path):
    manuscript = tmp_path / "trial.tex"
    manuscript.write_bytes(b"Frost increased yield.")
    svc = PaperStudioService()
    project = svc.open_project(manuscript)
    anchor = svc.get_state(project.id).nodes[0].anchor
    proposal = Proposal(id="negate", source_anchors=[anchor],
                        actual_replacement_text="Frost did not increase yield.")
    svc.add_proposals(project.id, [proposal])
    svc.decide_proposal(project.id, "negate", "accept")
    signed = svc.acknowledge_proposal(project.id, "negate", "Rechecked the synthetic observation.")
    assert signed.signoffs_top == 1
    reopened = PaperStudioService()
    reopened.load_project(project.project_dir)
    with ZipFile(BytesIO(build_review_bundle_bytes(reopened, project.id, "accepted", export_mode="private_audit")[1])) as archive:
        data = json.loads(archive.read("review_data.json"))
        assert data["signoffs_top"] == sum(bool(p["author_signoff"]) for p in data["proposals"]) == 1
    target = tmp_path / "out"
    assert reopened.export_project(project.id, target, include_report=True, export_mode="private_audit").success
    assert json.loads((target / "release_manifest.json").read_bytes())["signoffs_top"] == 1
    assert "paperstudio_report.html" in verify_export_tree(target)["files"]


def test_unrelated_companion_stays_an_independent_visual_reference(tmp_path):
    fitz = pytest.importorskip("fitz")
    manuscript = tmp_path / "chamber.md"
    manuscript.write_bytes(b"Snow crystals grow rapidly near a cold laboratory window.")
    companion = tmp_path / "external.pdf"
    with fitz.open() as doc:
        doc.new_page().insert_text((70, 100), "Deep ocean currents transport tropical fish into estuaries.")
        doc.save(companion)
    svc = PaperStudioService()
    project = svc.open_project(manuscript, companion_pdf=companion)
    with ZipFile(BytesIO(build_review_bundle_bytes(svc, project.id, export_mode="private_audit")[1])) as archive:
        report = json.loads(archive.read("review_data.json"))
        alignment = report["companion_pdf_alignment"]
        assert alignment["status"] == "mismatch" and not alignment["causal_attribution"]
        assert archive.read("pdfs/original.pdf") == companion.read_bytes()
        for name in ("REVIEW_FOR_CHATGPT_AND_PEERS.md", "review_report.html"):
            assert b"Visual comparison only" in archive.read(name)
        assert report["analysis"]["best_paper_audit"]["profile"]["measurement_source"] != "pdf"


def test_current_reverse_manifest_requires_the_file_inventory(tmp_path):
    target = tmp_path / "release"
    export_files(*_manuscript(tmp_path), target, validation=ValidationReport(), export_mode="private_audit")
    (target / EXPORT_MANIFEST).unlink()
    with pytest.raises(ValueError):
        restore_export(target, tmp_path / "out")
    assert not (tmp_path / "out").exists()
