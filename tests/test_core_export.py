import json
import os
import subprocess
from hashlib import sha256
from pathlib import Path

import pytest

from paperstudio.ingest.common import SourceMap
from paperstudio.models import (
    PatchOp, Project, ProjectState, Proposal, SourceFile, ValidationReport,
)
from paperstudio.patch import apply_patches, export
from paperstudio.patch.export import export_files, restore_export
from tests._valid_pdf import make_valid_pdf


def manuscript(tmp_path, *, latex=False, replacement="修订"):
    name = "main.tex" if latex else "章节/摘要.md"
    text = ("% 注释\r\n" if latex else "# 标题\r\n") + "α🚀\noriginal"
    data = text.encode()
    asset = b"\x89PNG\r\n\x1a\n\x00\xff"
    paper = SourceFile(path=name, size_bytes=len(data), sha256=sha256(data).hexdigest())
    image = SourceFile(path="img/figure.png", read_only=True, encoding=None,
                       size_bytes=len(asset), sha256=sha256(asset).hexdigest())
    anchor = SourceMap(data).anchor(paper.id, text.index("original"), len(text))
    proposal = Proposal(
        title="Edit", kind="replace", status="accept", source_anchors=[anchor],
        suggested_ops=[PatchOp(op="replace", anchor=anchor, new_text=replacement)],
    )
    project = Project(name="论文", project_dir=str(tmp_path / "p.paperproject"),
                      format="latex" if latex else "markdown", entrypoint=name)
    state = ProjectState(project=project, files=[paper, image], proposals=[proposal])
    originals = {paper.id: data, image.id: asset}
    return state, originals, apply_patches(state, originals)


def test_export_and_standalone_reverse(tmp_path):
    state, originals, result = manuscript(tmp_path)
    out = tmp_path / "export"
    out.mkdir()
    report = ValidationReport(status="WARN", change_class="NARROWED")
    exported = export_files(state, originals, result, out, export_mode="private_audit", validation=report)
    assert exported.success and exported.compiler_status == "not_requested"
    assert (exported.changed_file_count, exported.effective_edit_count) == (1, 1)
    assert exported.compiled_pdf_path is exported.compiled_pdf_sha256 is None
    assert exported.validation.status == "WARN"
    assert exported.validation.change_class == "NARROWED"
    assert (out / "章节/摘要.md").read_bytes() == "# 标题\r\nα🚀\n修订".encode()
    diff = Path(exported.diff_path).read_bytes()
    assert diff.startswith("--- a/章节/摘要.md\n+++ b/章节/摘要.md\n".encode())
    assert b"-original\n\\ No newline at end of file\n" in diff
    assert "+修订\n\\ No newline at end of file\n".encode() in diff
    assert b"figure.png" not in diff
    manifest = json.loads(Path(exported.reverse_path).read_bytes())
    assert manifest["selected_ids"] == [state.proposals[0].id]
    restored = tmp_path / "restored"
    assert restore_export(out, restored) == originals
    for file in state.files:
        assert (out / file.path).read_bytes() == result.merged[file.id]
        assert (restored / file.path).read_bytes() == originals[file.id]
    assert sorted(p.relative_to(restored).as_posix() for p in restored.rglob("*") if p.is_file()) \
        == sorted(exported.files)
    with pytest.raises(FileExistsError):
        restore_export(out, restored)


@pytest.mark.parametrize("tamper", ["source", "asset", "reverse", "path", "missing_file"])
def test_tamper_prevents_restore(tmp_path, tamper):
    state, originals, result = manuscript(tmp_path)
    out = tmp_path / "out"
    export_files(state, originals, result, out, export_mode="private_audit", validation=ValidationReport(status="PASS"))
    if tamper in ("source", "asset"):
        (out / state.files[int(tamper == "asset")].path).write_bytes(b"tampered")
    else:
        path = out / "reverse.json"
        manifest = json.loads(path.read_bytes())
        if tamper == "path":
            manifest["files"][0]["path"] = "../escaped"
        elif tamper == "missing_file":
            manifest["files"].pop()
        else:
            manifest["reverse_ops"][0]["new_text"] = "tampered"
        path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError):
        restore_export(out, tmp_path / "restored")
    assert not (tmp_path / "restored").exists()
    assert not (tmp_path / "escaped").exists()


@pytest.mark.parametrize("path", [
    "../escape", "/" + "root", "X:" + "/project", r"..\escape", "nul.txt", "file:ads",
    "reverse.JSON", "changes.diff", "img/FIGURE.PNG", "img",
])
def test_reject_unsafe_and_colliding_names(tmp_path, path):
    state, originals, result = manuscript(tmp_path)
    state.files[0].path = path
    with pytest.raises(ValueError):
        export_files(state, originals, result, tmp_path / "out",
                     validation=ValidationReport(status="PASS"))
    assert not (tmp_path / "out").exists()


def test_stale_sources_and_existing_output(tmp_path):
    state, originals, result = manuscript(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    sentinel = out / "user.txt"
    sentinel.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        export_files(state, originals, result, out, validation=ValidationReport(status="PASS"))
    assert list(out.iterdir()) == [sentinel] and sentinel.read_bytes() == b"keep"
    originals[state.files[0].id] = b"stale"
    with pytest.raises(ValueError, match="Stale"):
        export_files(state, originals, result, tmp_path / "new",
                     validation=ValidationReport(status="PASS"))


def test_pending_preview_and_invalid_inverse_never_publish(tmp_path):
    state, originals, result = manuscript(tmp_path)
    out = tmp_path / "out"
    report = ValidationReport(status="PASS")
    result.reverse_ops.clear()
    with pytest.raises(ValueError, match="Original SHA-256"):
        export_files(state, originals, result, out, validation=report)
    assert not out.exists()
    state.proposals[0].status = "pending"
    preview = apply_patches(state, originals, mode="preview")
    with pytest.raises(ValueError, match="undecided"):
        export_files(state, originals, preview, out, validation=report)
    assert not out.exists()
    accepted = apply_patches(state, originals)
    exported = export_files(state, originals, accepted, out, export_mode="private_audit", validation=report)
    assert exported.success and Path(exported.diff_path).read_bytes() == b""
    assert (exported.changed_file_count, exported.effective_edit_count) == (0, 0)
    assert restore_export(out, tmp_path / "restore") == originals


def test_pre_and_post_export_guards(tmp_path, monkeypatch):
    def forbidden(*args):
        pytest.fail("Cannot run a compiler on a blocked manuscript")

    monkeypatch.setattr("paperstudio.patch.export._compile", forbidden)
    state, originals, result = manuscript(tmp_path, latex=True, replacement="broken{")
    for status in ("BLOCK", "PASS"):
        out = tmp_path / status
        exported = export_files(state, originals, result, out,
                                validation=ValidationReport(status=status), compile_tex=True)
        assert not exported.success and exported.validation.status == "BLOCK"
        assert not out.exists()
    assert any(c.status == "BLOCK" for c in exported.validation.checks)


@pytest.fixture(autouse=True)
def _isolated_compiler_home(tmp_path, monkeypatch):
    # Compiler-discovery tests mock PATH. Also isolate the optional user installation.
    monkeypatch.setattr(Path, "home", lambda: tmp_path)


def test_compiler_opt_in_and_absence(tmp_path, monkeypatch):
    state, originals, result = manuscript(tmp_path, latex=True)
    attempts = []
    monkeypatch.setattr("paperstudio.patch.export.shutil.which", lambda s: attempts.append(s))
    report = ValidationReport(status="PASS")
    assert export_files(state, originals, result, tmp_path / "plain", validation=report).success
    assert not attempts
    exported = export_files(state, originals, result, tmp_path / "out",
                            validation=report, compile_tex=True)
    assert attempts and exported.success and exported.compiler_status == "compiler_unavailable"
    assert exported.warnings


@pytest.mark.parametrize("engine", ["tectonic", "pdflatex", "miktex", "timeout", "failure"])
def test_controlled_compilation(tmp_path, monkeypatch, engine):
    state, originals, result = manuscript(tmp_path, latex=True)
    out = tmp_path / "out"
    program = "tectonic" if engine == "tectonic" else "pdflatex"
    monkeypatch.setenv("PRIVATE_KEY", "never forward")
    monkeypatch.setattr("paperstudio.patch.export.shutil.which",
                        lambda name: str(tmp_path / name) if name.startswith(program) else None)

    def run(argv, **kwargs):
        assert kwargs["shell"] is False and kwargs["stdin"] == subprocess.DEVNULL
        assert "PRIVATE_KEY" not in kwargs["env"] and kwargs["env"]["shell_escape"] == "f"
        assert kwargs["timeout"] <= 60 and kwargs["cwd"] != out
        if argv[-1] == "--version":
            return subprocess.CompletedProcess(argv, 0, stdout=b"MiKTeX" if engine == "miktex" else b"TeX Live")
        assert argv[-1] == "./main.tex"
        if engine == "tectonic":
            assert {"--only-cached", "--untrusted"} <= set(argv)
            output = Path(argv[argv.index("--outdir") + 1])
        else:
            if engine == "miktex":
                assert {"--disable-installer", "--disable-write18"} <= set(argv)
            else:
                assert "-no-shell-escape" in argv
            output = Path(argv[-2].split("=", 1)[1])
        (kwargs["cwd"] / "main.tex").write_bytes(b"isolated change")
        if engine == "timeout":
            raise subprocess.TimeoutExpired(argv, 60)
        if engine == "failure":
            return subprocess.CompletedProcess(argv, 1)
        (output / "main.pdf").write_bytes(make_valid_pdf("controlled"))
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr("paperstudio.patch.export.subprocess.run", run)
    exported = export_files(state, originals, result, out, export_mode="private_audit",
                            validation=ValidationReport(status="PASS"), compile_tex=True)
    assert exported.success
    assert exported.compiler_status == {"timeout": "timeout", "failure": "failed"}.get(engine, "compiled")
    assert (out / "main.tex").read_bytes() == result.merged[state.files[0].id]
    assert not (out / "main.pdf").exists()
    if engine in ("failure", "timeout"):
        assert exported.compiled_pdf_path is exported.compiled_pdf_sha256 is None
        assert not (out / "compiled").exists()
    else:
        assert Path(exported.compiled_pdf_path) == out / "compiled/main.pdf"
        assert Path(exported.compiled_pdf_path).read_bytes() == make_valid_pdf("controlled")
        assert exported.compiled_pdf_sha256 == sha256(make_valid_pdf("controlled")).hexdigest()
        assert restore_export(out, tmp_path / "restore") == originals


@pytest.mark.parametrize("timeout, pdftex", [(False, False), (False, True), (True, False)])
def test_latexmk_fallback_is_offline_and_isolated(tmp_path, monkeypatch, timeout, pdftex):
    state, originals, result = manuscript(tmp_path, latex=True)
    attempts = []
    out = tmp_path / "out"

    def which(name):
        attempts.append(Path(name).stem)
        if Path(name).stem == "latexmk" or pdftex and Path(name).stem == "pdftex":
            return str(tmp_path / name)

    def run(argv, **kwargs):
        assert Path(argv[0]).stem == "latexmk" and argv[-1] == "./main.tex"
        assert {"-norc", "-pdf", "-bibtex-", "-use-make-"} <= set(argv)
        assert kwargs["timeout"] == 60 and kwargs["shell"] is False
        assert kwargs["stdin"] == subprocess.DEVNULL
        assert "PERL5OPT" not in kwargs["env"] and kwargs["env"]["shell_escape"] == "f"
        assert kwargs["env"]["NoDefaultCurrentDirectoryInExePath"] == "1"
        policy = argv[argv.index("-e") + 1]
        assert "$makeindex = 'internal paperstudio_refuse" in policy
        assert "$allow_switch = 0" in policy and "@cus_dep_list = ()" in policy
        backend = next(s for s in argv if s.startswith("-pdflatex="))
        assert ("-fmt=pdflatex" in backend) == pdftex
        assert "-no-shell-escape" in backend and "-no-parse-first-line" in backend
        assert "main.tex" not in backend and backend.endswith("%S")
        cwd = kwargs["cwd"]
        assert cwd != out and not (cwd / "reverse.json").exists()
        (cwd / "main.tex").write_bytes(b"isolated")
        if timeout:
            raise subprocess.TimeoutExpired(argv, 60)
        output = cwd / next(s.split("=", 1)[1] for s in argv if s.startswith("-outdir="))
        assert output.parent == cwd
        (output / "main.pdf").write_bytes(make_valid_pdf("latexmk"))
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setenv("PERL5OPT", "-MUnsafe")
    monkeypatch.setattr("paperstudio.patch.export.shutil.which", which)
    monkeypatch.setattr("paperstudio.patch.export.subprocess.run", run)
    exported = export_files(state, originals, result, out,
                            validation=ValidationReport(), compile_tex=True)
    assert attempts == ["tectonic", "pdflatex", "latexmk", "pdftex"]
    assert exported.success and exported.compiler_status == ("timeout" if timeout else "compiled")
    assert (out / "main.tex").read_bytes() == result.merged[state.files[0].id]
    assert not (out / "paperstudio-build").exists()


@pytest.mark.parametrize("unsafe", [
    "bad&name.tex", "-evil.tex", "nested/unsafe name.png", ".latexmkrc",
    "old.fdb_latexmk", "pdflatex.exe", "latexmk.cmd",
])
def test_latexmk_refuses_unsafe_input_or_wrapper(tmp_path, monkeypatch, unsafe):
    state, originals, result = manuscript(tmp_path, latex=True)
    if unsafe.endswith(".tex"):
        state.files[0].path = state.project.entrypoint = unsafe
    elif unsafe != "latexmk.cmd":
        state.files[1].path = unsafe

    def which(name):
        if Path(name).stem == "latexmk":
            return str(tmp_path / ("latexmk.cmd" if unsafe == "latexmk.cmd" else name))

    monkeypatch.setattr("paperstudio.patch.export.shutil.which", which)
    monkeypatch.setattr("paperstudio.patch.export.subprocess.run",
                        lambda *a, **kw: pytest.fail("Unsafe launcher or source"))
    exported = export_files(state, originals, result, tmp_path / "out",
                            validation=ValidationReport(), compile_tex=True)
    assert exported.success and exported.compiler_status in ("failed", "compiler_unavailable")
    assert exported.warnings


@pytest.mark.parametrize("network", [False, True])
def test_compile_preview_local_tectonic(tmp_path, monkeypatch, network):
    from paperstudio.patch.export import compile_latex_to_pdf

    engine = tmp_path / ".local/bin" / ("tectonic.exe" if os.name == "nt" else "tectonic")
    engine.parent.mkdir(parents=True)
    engine.touch(mode=0o755)
    monkeypatch.setattr("paperstudio.patch.export.shutil.which", lambda _: None)
    source = b"\\pdfoutput=1\r\n\\documentclass{article}\r\n"
    files = {"a": source, "b": b"\\pdfoutput=1"}
    paths = {"a": Path("main.tex"), "b": Path("logo.png")}

    def run(argv, **kwargs):
        assert Path(argv[0]) == engine
        assert ("--only-cached" in argv) != network and "--untrusted" in argv
        assert kwargs["env"]["TECTONIC_UNTRUSTED_MODE"] == "1"
        assert kwargs["env"]["shell_escape"] == "f" and not kwargs["shell"]
        assert (kwargs["cwd"] / "main.tex").read_bytes().startswith(b"% stripped for xetex/tectonic\r\n")
        assert (kwargs["cwd"] / "logo.png").read_bytes() == files["b"]
        output = Path(argv[argv.index("--outdir")+1])
        (output / "main.pdf").write_bytes(b"%PDF-1.7")
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr("paperstudio.patch.export.subprocess.run", run)
    dest = tmp_path / "out/revised.pdf"
    status, _ = compile_latex_to_pdf(files, paths, paths["a"], dest, allow_network_bundle=network)
    assert status == "compiled" and dest.read_bytes() == b"%PDF-1.7" and files["a"] == source
    with pytest.raises(ValueError, match="Unsafe source path"):
        compile_latex_to_pdf(files, {**paths, "b": Path("../escape")}, paths["a"], dest)


@pytest.mark.parametrize("existing", ["Full.pdf", "compiled/Full.pdf", "COMPILED/full.PDF",
                                      "compiled", "compiled/Full.pdf/asset.png"])
def test_full_tex_export_avoids_collisions_and_restores_only_inputs(tmp_path, monkeypatch, existing):
    state, originals, patch = manuscript(tmp_path, latex=True)
    state.project.entrypoint = state.files[0].path = "source/Full.tex"
    state.files[1].path = existing
    if existing.lower().endswith(".pdf"):
        valid_existing = make_valid_pdf("existing-input")
        originals[state.files[1].id] = valid_existing
        patch.merged[state.files[1].id] = valid_existing
        state.files[1].size_bytes = len(valid_existing)
        state.files[1].sha256 = sha256(valid_existing).hexdigest()
    pdf = make_valid_pdf("compiled")

    def compile_tex(tree, entry, *, out_pdf):
        assert entry == Path("source/Full.tex")
        assert out_pdf.name == "Full.pdf" and out_pdf.is_relative_to(tree)
        assert not out_pdf.exists()
        export._write_pdf(out_pdf, pdf)
        return "compiled", "ok"

    monkeypatch.setattr(export, "_compile", compile_tex)
    out = tmp_path / "out"
    out.mkdir()
    result = export_files(state, originals, patch, out, export_mode="private_audit", validation=ValidationReport(), compile_tex=True)
    relative = Path(result.compiled_pdf_path).relative_to(out)
    assert result.compiler_status == "compiled" and result.success
    assert (out / relative).read_bytes() == pdf
    assert result.compiled_pdf_sha256 == sha256(pdf).hexdigest()
    assert (out / existing).read_bytes() == originals[state.files[1].id]
    assert relative.as_posix() not in result.files
    if existing == "Full.pdf":
        assert relative.as_posix() == "compiled/Full.pdf"
    restored = tmp_path / "restored"
    assert restore_export(out, restored) == originals
    assert not (restored / relative).exists()


def test_pdf_write_failure_preserves_current_preview(tmp_path, monkeypatch):
    target = tmp_path / "current.pdf"
    target.write_bytes(b"old")

    def fail(source, destination):
        assert source.parent == target.parent and destination == target
        assert source.read_bytes() == b"%PDF-new" and target.read_bytes() == b"old"
        raise OSError("publication failed")

    monkeypatch.setattr(export.os, "replace", fail)
    with pytest.raises(OSError, match="publication failed"):
        export._write_pdf(target, b"%PDF-new")
    assert target.read_bytes() == b"old" and list(tmp_path.iterdir()) == [target]


@pytest.mark.skipif(os.name != "nt", reason="Windows executable discovery")
def test_windows_miktex_discovery_and_quoted_path(tmp_path, monkeypatch):
    monkeypatch.setattr(export.shutil, "which", lambda name: None)
    monkeypatch.setenv("PATH", ".")
    local = tmp_path / "AppData/Local/Programs/MiKTeX/miktex/bin/x64/pdflatex.exe"
    local.parent.mkdir(parents=True)
    local.touch()
    assert Path(export._executable("pdflatex")) == local
    explicit = tmp_path / "Quoted TeX/pdflatex.exe"
    explicit.parent.mkdir()
    explicit.touch()
    monkeypatch.setenv("PATH", f'".;";"{explicit.parent}"')
    assert Path(export._executable("pdflatex")) == explicit


def test_latexmk_after_failed_pdflatex_and_quoted_path(tmp_path, monkeypatch):
    folder = tmp_path / "TeX Live"
    folder.mkdir()
    monkeypatch.setenv("PATH", os.pathsep.join([".", f'"{folder}"', "rel"]))
    monkeypatch.setattr(export, "_executable", lambda name: str(folder / name)
                        if name in ("pdflatex", "latexmk") else None)
    attempts = []

    def run(argv, **kwargs):
        exe = Path(argv[0]).stem
        if argv[-1] == "--version":
            return subprocess.CompletedProcess(argv, 0, stdout=b"", stderr=b"MiKTeX")
        attempts.append(exe)
        if exe == "pdflatex":
            assert "--disable-installer" in argv and "--disable-write18" in argv
            return subprocess.CompletedProcess(argv, 1)
        assert exe == "latexmk"
        assert kwargs["env"]["PATH"] == str(folder)
        backend = next(s for s in argv if s.startswith("-pdflatex="))
        assert "--disable-installer" not in backend
        out = kwargs["cwd"] / "paperstudio-build"
        (out / "Full.pdf").write_bytes(b"%PDF-fallback")
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(export.subprocess, "run", run)
    target = tmp_path / "result.pdf"
    status, log = export.compile_latex_to_pdf(
        {"a": b"source"}, {"a": Path("Full.tex")}, Path("Full.tex"), target)
    assert status == "compiled" and "pdflatex (failed)" in log
    assert attempts == ["pdflatex", "latexmk"] and target.read_bytes() == b"%PDF-fallback"


@pytest.mark.parametrize("scenario", ["prebuilt", "biber", "console_warning", "missing_biber"])
def test_subdir_bibliography_and_combined_logs(tmp_path, monkeypatch, scenario):
    entry = Path("paper/Full.tex")
    files = {"a": rb"\usepackage{biblatex}"}
    paths = {"a": entry}
    if scenario == "prebuilt":
        files["b"] = b"prebuilt"
        paths["b"] = entry.with_suffix(".bbl")
    tools = ["pdflatex"]
    if scenario == "biber":
        tools.append("biber")
    monkeypatch.setattr(export, "_executable",
                        lambda name: str(tmp_path / name) if name in tools else None)
    attempts = []

    def run(argv, **kwargs):
        if argv[-1] == "--version":
            return subprocess.CompletedProcess(argv, 0, stdout=b"TeX Live")
        name = Path(argv[0]).stem
        attempts.append(name)
        if name == "biber":
            assert argv[-1] == "./Full.bcf"
            (kwargs["cwd"] / "Full.bbl").write_bytes(b"resolved")
        else:
            out = Path(argv[-2].split("=", 1)[1])
            (out / "Full.pdf").write_bytes(b"%PDF-sample")
            (out / "Full.log").write_bytes(b"clean")
            if scenario == "console_warning":
                kwargs["stdout"].write(b"LaTeX Warning: There were undefined references.")
            else:
                (out / "Full.bcf").write_bytes(b"<control/>")
            if scenario == "prebuilt":
                assert (kwargs["cwd"] / "Full.bbl").read_bytes() == b"prebuilt"
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(export.subprocess, "run", run)
    target = tmp_path / "target.pdf"
    status, log = export.compile_latex_to_pdf(files, paths, entry, target)
    if scenario in ("console_warning", "missing_biber"):
        assert status == "failed" and not target.exists()
        assert ("Unresolved" if scenario == "console_warning" else "Biber") in log
    else:
        assert status == "compiled" and target.read_bytes() == b"%PDF-sample"
        assert attempts.count("biber") == int(scenario == "biber")
