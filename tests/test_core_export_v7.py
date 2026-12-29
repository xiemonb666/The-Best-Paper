"""Compiler fallback, final-pass validation and optional offline engine tests."""

import os
import subprocess
from pathlib import Path

import pytest

from paperstudio.patch import export


_MAIN = Path("paper.tex")
_SOURCE = (
    b"\\pdfoutput=1\n\\documentclass{article}\n\\begin{document}\n"
    b"See \\ref{sec:a} and \\cite{key}.\\section{Example}\\label{sec:a}\n"
    b"\\bibliographystyle{plain}\\bibliography{bib/refs}\n\\end{document}\n"
)
_BIB = b"@misc{key, author={Anne Tester}, title={A Sample Work}, year={2020}}"
_AUX = b"\\relax\n\\citation{key}\n\\bibstyle{plain}\n\\bibdata{bib/refs}\n"
_WARNING = b"LaTeX Warning: There were undefined references.\n"


def compile_paper(target, source=_SOURCE):
    return export.compile_latex_to_pdf(
        {"a": source, "b": _BIB}, {"a": _MAIN, "b": Path("bib/refs.bib")}, _MAIN, target,
    )


def install_tools(tmp_path, monkeypatch, *names):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(
        export.shutil, "which",
        lambda name: str(tmp_path / name) if Path(name).stem in names else None,
    )


@pytest.mark.parametrize("first", ["exit", "timeout", "missing", "invalid", "unresolved"])
@pytest.mark.parametrize("miktex", [False, True])
def test_rebuild_with_clean_pdftex_source_and_bibtex(tmp_path, monkeypatch, first, miktex):
    install_tools(tmp_path, monkeypatch, "tectonic", "pdflatex", "bibtex")
    monkeypatch.setenv("PRIVATE_KEY", "not inherited")
    calls = []
    target = tmp_path / "paper.pdf"

    def run(argv, *, cwd, env, stdin, shell, timeout, **kwargs):
        exe = Path(argv[0]).stem
        assert not target.exists()
        assert not shell and stdin == subprocess.DEVNULL and timeout <= 60
        assert "PRIVATE_KEY" not in env and env["shell_escape"] == "f"
        assert env["openin_any"] == env["openout_any"] == "p"
        if argv[-1] == "--version":
            assert exe == "pdflatex"
            version = b"MiKTeX" if miktex else b"TeX Live"
            return subprocess.CompletedProcess(argv, 0, stdout=version)
        calls.append(exe)
        if exe == "tectonic":
            assert {"--only-cached", "--untrusted", "--keep-logs"} <= set(argv)
            assert b"\\pdfoutput=1" not in (cwd / _MAIN).read_bytes()
            (cwd / _MAIN).write_bytes(b"stale")
            out = Path(argv[argv.index("--outdir") + 1])
            if first != "missing":
                (out / "paper.pdf").write_bytes(b"bad" if first == "invalid" else b"%PDF-old")
            if first == "timeout":
                raise subprocess.TimeoutExpired(argv, 60)
            if first == "unresolved":
                (out / "paper.log").write_bytes(_WARNING)
            return subprocess.CompletedProcess(argv, int(first == "exit"))
        if exe == "bibtex":
            assert argv[-1] == "./paper.aux" and (cwd / "paper.aux").read_bytes() == _AUX
            assert ("--disable-installer" in argv) == miktex
            assert env["BIBINPUTS"] == env["BSTINPUTS"]
            root = Path(env["BIBINPUTS"].removesuffix(os.pathsep))
            assert (root / "bib/refs.bib").read_bytes() == _BIB
            (cwd / "paper.bbl").write_bytes(b"resolved")
        else:
            assert exe == "pdflatex" and argv[-1] == "./paper.tex"
            assert (cwd / _MAIN).read_bytes() == _SOURCE
            assert ("--disable-write18" if miktex else "-no-shell-escape") in argv
            out = Path(argv[-2].split("=", 1)[1])
            number = calls.count("pdflatex")
            if number > 1:
                assert (out / "paper.bbl").read_bytes() == b"resolved"
            (out / "paper.aux").write_bytes(_AUX)
            (out / "paper.pdf").write_bytes(f"%PDF-pass-{number}".encode())
            if number < 3:
                (out / "paper.log").write_bytes(_WARNING)
                kwargs["stdout"].write(_WARNING)
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(export.subprocess, "run", run)
    status, log = compile_paper(target)
    assert status == "compiled" and "tectonic (" in log and "pdflatex (compiled)" in log
    assert calls == ["tectonic", "pdflatex", "bibtex", "pdflatex", "pdflatex"]
    assert target.read_bytes() == b"%PDF-pass-3"


@pytest.mark.parametrize("failure", ["missing", "wrapper", "nonzero", "empty", "warning", "timeout"])
def test_bibtex_failure_never_overwrites_prior_preview(tmp_path, monkeypatch, failure):
    install_tools(tmp_path, monkeypatch, "pdflatex", "bibtex")
    if failure in ("missing", "wrapper"):
        def which(name):
            if Path(name).stem == "pdflatex":
                return str(tmp_path / name)
            if Path(name).stem == "bibtex" and failure == "wrapper":
                return str(tmp_path / "bibtex.cmd")
        monkeypatch.setattr(export.shutil, "which", which)
    target = tmp_path / "existing.pdf"
    target.write_bytes(b"preserve")

    def run(argv, **kwargs):
        if argv[-1] == "--version":
            return subprocess.CompletedProcess(argv, 0, stdout=b"TeX Live")
        if Path(argv[0]).stem == "pdflatex":
            out = Path(argv[-2].split("=", 1)[1])
            (out / "paper.pdf").write_bytes(b"%PDF-incomplete")
            (out / "paper.aux").write_bytes(_AUX)
        else:
            assert failure not in ("missing", "wrapper")
            if failure == "timeout":
                raise subprocess.TimeoutExpired(argv, 60)
            if failure == "warning":
                (kwargs["cwd"] / "paper.bbl").write_bytes(b"invalid")
                kwargs["stdout"].write(b"Warning--I didn't find a database entry for key")
            if failure == "empty":
                (kwargs["cwd"] / "paper.bbl").touch()
            if failure == "nonzero":
                return subprocess.CompletedProcess(argv, 1)
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(export.subprocess, "run", run)
    status, log = compile_paper(target)
    assert status == ("timeout" if failure == "timeout" else "failed")
    assert "bibtex" in log.lower() or failure == "timeout"
    assert target.read_bytes() == b"preserve"


@pytest.mark.parametrize("prebuilt", [False, True])
def test_inline_or_prebuilt_bibliography_needs_no_bibtex(tmp_path, monkeypatch, prebuilt):
    install_tools(tmp_path, monkeypatch, "pdflatex")
    calls = []

    def run(argv, **kwargs):
        assert Path(argv[0]).stem == "pdflatex"
        if argv[-1] == "--version":
            return subprocess.CompletedProcess(argv, 0, stdout=b"TeX Live")
        calls.append(argv[0])
        out = Path(argv[-2].split("=", 1)[1])
        aux = _AUX if prebuilt else b"\\citation{key}\n\\bibcite{key}{1}\n"
        (out / "paper.aux").write_bytes(aux)
        (out / "paper.pdf").write_bytes(b"%PDF-resolved")
        (out / "paper.log").write_bytes(_WARNING if len(calls) == 1 else b"")
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(export.subprocess, "run", run)
    bbl = b"\\begin{thebibliography}{1}\\bibitem{key}A. Tester.\\end{thebibliography}"
    files, paths = {"a": _SOURCE}, {"a": _MAIN}
    if prebuilt:
        files["b"], paths["b"] = bbl, Path("paper.bbl")
    else:
        files["a"] = _SOURCE.replace(b"\\bibliographystyle{plain}\\bibliography{bib/refs}", bbl)
    target = tmp_path / "paper.pdf"
    status, _ = export.compile_latex_to_pdf(files, paths, _MAIN, target)
    assert status == "compiled" and len(calls) == 3 and target.exists()


@pytest.mark.parametrize("problem", [
    b"Package natbib Warning: Citation 'missing' on page 1 undefined.",
    b"LaTeX Warning: There were undefined references.",
    b"Package biblatex Warning: Please (re)run Biber on the file:",
    b"LaTeX Warning: Label(s) may have changed. Rerun to get cross-references right.",
    b"No file paper.bbl.",
])
@pytest.mark.parametrize("console_only", [False, True])
def test_final_warning_before_long_log_tail(tmp_path, monkeypatch, problem, console_only):
    install_tools(tmp_path, monkeypatch, "pdflatex")
    calls = []

    def run(argv, **kwargs):
        if argv[-1] == "--version":
            return subprocess.CompletedProcess(argv, 0, stdout=b"TeX Live")
        calls.append(argv[0])
        out = Path(argv[-2].split("=", 1)[1])
        (out / "paper.pdf").write_bytes(b"%PDF-unresolved")
        data = b"x" * 65520 + b"\n" + problem + b"\n" + b"y" * 80000
        if console_only:
            kwargs["stdout"].write(data)
        else:
            (out / "paper.log").write_bytes(data)
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(export.subprocess, "run", run)
    target = tmp_path / "paper.pdf"
    status, log = compile_paper(target, b"\\ref{missing}")
    assert len(calls) == 3 and status == "failed" and not target.exists()
    assert "Unresolved" in log and len(log) < 16384


def test_only_final_pass_can_supply_pdf(tmp_path, monkeypatch):
    install_tools(tmp_path, monkeypatch, "pdflatex")
    calls = []

    def run(argv, **kwargs):
        if argv[-1] == "--version":
            return subprocess.CompletedProcess(argv, 0, stdout=b"TeX Live")
        calls.append(argv[0])
        if len(calls) < 3:
            out = Path(argv[-2].split("=", 1)[1])
            (out / "paper.pdf").write_bytes(b"%PDF-stale")
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(export.subprocess, "run", run)
    target = tmp_path / "paper.pdf"
    status, _ = compile_paper(target, b"\\ref{foo}")
    assert status == "failed" and not target.exists()


@pytest.mark.parametrize("engine", ["tectonic", "pdflatex"])
def test_real_offline_references_and_citations(tmp_path, monkeypatch, engine):
    """Exercise a real installed engine, including its real final-pass diagnostics."""
    executable = export._executable
    if not executable(engine) or (engine == "pdflatex" and not executable("bibtex")):
        pytest.skip(f"No local {engine} toolchain")
    monkeypatch.setattr(export, "_executable",
                        lambda name: executable(name) if name in (engine, "bibtex") else None)
    target = tmp_path / "paper.pdf"
    status, log = compile_paper(target)
    if engine == "tectonic" and status == "failed" and any(
        msg in log.lower() for msg in ("not cached", "bundle cache", "not cached locally",
                                      "not found in cache", "no default bundle")
    ):
        pytest.skip("Tectonic's offline bundle is unavailable")
    assert status == "compiled", log
    from pypdf import PdfReader

    text = PdfReader(target).pages[0].extract_text()
    assert "??" not in text and "[?]" not in text and "sample" in text.lower()
    prior = target.read_bytes()
    for token in (b"\\cite{key}", b"\\ref{sec:a}"):
        status, log = compile_paper(target, _SOURCE.replace(token, token[:-1] + b"nope}"))
        assert status == "failed" and "Unresolved" in log, log
        assert target.read_bytes() == prior
