"""Cross-check release metadata and one manuscript through the public CLI."""

import json
from pathlib import Path
import tomllib

from typer.testing import CliRunner

from paperstudio import __version__, cli
from paperstudio.storage import ProjectStore


def test_python_and_web_release_versions_agree():
    root = Path(__file__).resolve().parents[1]
    frontend = root / "frontend"
    python = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    package = json.loads((frontend / "package.json").read_bytes())
    lock = json.loads((frontend / "package-lock.json").read_bytes())
    assert python["project"]["version"] == __version__ == package["version"]
    assert lock["version"] == lock["packages"][""]["version"] == __version__
    assert f"APP_VERSION = 'v{__version__}'" in (frontend / "src/version.ts").read_text(encoding="utf-8")
    for guide in ("README.md", "README.zh-CN.md"):
        assert f"Version v{__version__}" in (root / guide).read_text(encoding="utf-8")


def test_icml_interval_and_appendix_survive_offline_research(tmp_path):
    main = tmp_path / "main.tex"
    main.write_text(
        r"""\documentclass{article}
\begin{document}
\twocolumn[\icmltitle{Restriction to the Unit Interval}]
\section{Main result}
Let $T=S \cap [0,1)$. See Appendix A for the proof.
\begin{theorem}\label{thm:subset}Every element of $T$ is in $S$.\end{theorem}
\appendix
\input{proofs}
\end{document}""", encoding="utf-8",
    )
    (tmp_path / "proofs.tex").write_text(
        r"\section{Proofs}Theorem~\ref{thm:subset} follows by intersection.", encoding="utf-8",
    )
    project = tmp_path / "interval.paperproject"
    runner = CliRunner()

    def invoke(*args):
        result = runner.invoke(cli.app, [*map(str, args), "--json"])
        assert result.exit_code == 0, result.output
        return json.loads(result.stdout)

    opened = invoke("open", main, "--project", project)
    assert not opened["warnings"]
    assert any(node.label == "thm:subset" for node in ProjectStore(project).load().nodes)
    run = invoke("research", project, "--mode", "offline")
    assert run["status"] == "complete" and run["execution_source"] == "offline_rules_only"
    assert run["evaluated_units"] and not run["uncovered_units"]
    assert not run["science_track"]["sufficiency_gate"]["should_halt_polishing"]
    assert not run["model_runs"] and not run["truncation_occurred"]
    assert invoke("research-get", project)["run_id"] == run["run_id"]
    title = invoke("venue", project, "--venue", "ICML", "--year", 2027)["title_lab"]
    assert title["original_bundle"]["full_title"] == "Restriction to the Unit Interval"
    assert title["original_audit"]["status"] == "PASS"
