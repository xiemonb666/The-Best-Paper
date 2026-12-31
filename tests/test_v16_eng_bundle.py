"""In-memory TeX traversal and portable resolution, using synthetic manuscripts."""

import pytest

from paperstudio.ingest import open_tex_bundle


def test_operational_regions_and_active_dependencies():
    files = {
        "work/draft.tex": r"""\documentclass{article}
\newcommand{\repeatpart}{\input{parts/fragment}}
\begin{document}
\section*[Running title]{Long \emph{heading}}
We \textbf{observe} $g(x)$ growth.\label{key}\ref{key}\citep[see][p. 9]{one,two}
% \input{missing} \appendix
\iffalse \input{disabled} \iftrue invisible \fi \else Active.\fi
\repeatpart
\appendix\include{parts/extra}
\end{document}
\input{unreachable}""",
        "work/parts/fragment.tex": r"Stable rate. \[g(x)>0\] \input local",
        "work/parts/local.tex": r"\begin{equation}a=b\label{identity}\end{equation}",
        "work/parts/extra.tex": r"\subsection{Further checks}Also true. \repeatpart",
        "work/unused.tex": "Unused.",
    }
    assert open_tex_bundle("work/draft.tex", files) == {
        "status": "PASS", "reason": "PARSED", "at": "work/draft.tex",
        "facts": {
            "main_words": 6, "main_displays": 2,
            "appendix_words": 4, "appendix_displays": 2,
            "used_files": sorted(files.keys() - {"work/unused.tex"}),
        },
    }


def test_equation_units_escaped_comments_and_opaque_inputs():
    result = open_tex_bundle("text.tex", {"text.tex": r"""
Assume % fake \input{absent}
independent samples. Accuracy is 90\% today.
\verb|\input{fake}| \begin{verbatim}\input{fake}\end{verbatim}
\(a+b\) $$r=2$$ \begin{align*}a&=b\\c&=d\end{align*}
\begin{appendices}One conclusion. \begin{equation*}a^2\end{equation*}\end{appendices}
"""})
    assert result["facts"] == {
        "main_words": 7, "main_displays": 2, "appendix_words": 2,
        "appendix_displays": 1, "used_files": ["text.tex"],
    }


def test_exact_spelling_wins_and_fallback_never_guesses_between_siblings():
    files = {"report.tex": r"\input{Sect/A}", "Sect/A.tex": "Short.", "sect/a.tex": "Much longer."}
    result = open_tex_bundle("report.tex", files)
    assert result["facts"]["main_words"] == 1
    assert result["facts"]["used_files"] == ["Sect/A.tex", "report.tex"]
    files["report.tex"] = r"\input{SECT/a}"
    for portable in (True, False):
        assert open_tex_bundle("report.tex", files, portable) == {
            "status": "BLOCK", "reason": "AMBIGUOUS_PATH", "at": "SECT/a", "facts": {},
        }


def test_unique_fallback_reports_original_ref_and_actual_candidate():
    files = {
        "draft.tex": r"\include{parts/outline}",
        "parts/outline.tex": r"\input{Résumé}",
        "parts/RÉSUMÉ.TEX": "Two words.",
    }
    assert open_tex_bundle("draft.tex", files) == {
        "status": "HOLD", "reason": "CASE_MISMATCH", "at": "Résumé",
        "facts": {"unique_candidate": "parts/RÉSUMÉ.TEX"},
    }
    result = open_tex_bundle("draft.tex", files, portable=False)
    assert result["status"] == "PASS"
    assert result["facts"]["main_words"] == 2
    assert result["facts"]["used_files"] == sorted(files)


def test_entry_resolution_and_missing_input_use_no_filesystem(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "disk.tex").write_text("Exists only on disk.", encoding="utf-8")
    files = {"actual.tex": r"\input{disk}"}
    assert open_tex_bundle("ACTUAL.tex", files) == {
        "status": "HOLD", "reason": "CASE_MISMATCH", "at": "ACTUAL.tex",
        "facts": {"unique_candidate": "actual.tex"},
    }
    assert open_tex_bundle("actual.tex", files) == {
        "status": "HOLD", "reason": "MISSING_TARGET", "at": "disk", "facts": {},
    }
    assert open_tex_bundle("disk.tex", {}) == {
        "status": "HOLD", "reason": "MISSING_TARGET", "at": "disk.tex", "facts": {},
    }


@pytest.mark.parametrize("target", [
    "../out.tex", "sub/../sibling.tex", r"..\out.tex", "/" + "tmp/item.tex",
    "D:" + "/item.tex", "D:relative.tex", "\\" * 2 + r"server\share\item.tex", "file.tex:stream",
])
def test_unsafe_include_is_blocked_even_after_an_earlier_missing_input(target):
    source = r"\input{absent}\input{" + target + "}"
    assert open_tex_bundle("start.tex", {"start.tex": source}) == {
        "status": "BLOCK", "reason": "UNSAFE_PATH", "at": target, "facts": {},
    }


def test_reject_unsafe_entry_and_inventory_before_normalizing_parent_segments():
    assert open_tex_bundle("part/../draft.tex", {"draft.tex": "Text."})["status"] == "BLOCK"
    assert open_tex_bundle("draft.tex", {"draft.tex": "Text.", "../out": ""})["status"] == "BLOCK"
    assert open_tex_bundle("./draft.tex", {"draft.tex": "Text."})["status"] == "PASS"


def test_large_literal_source_is_not_charged_as_macro_expansion():
    chapter = "x" * (8 * 1024 * 1024) + r" ends. \appendix Tail."
    result = open_tex_bundle("draft.tex", {"draft.tex": chapter})
    assert result["facts"]["main_words"] == 2
    assert result["facts"]["appendix_words"] == 1


@pytest.mark.parametrize(("source", "reason"), [
    (r"Visible. \input{./draft}", "INCLUDE_CYCLE"),
    (r"Visible. \[a+b", "UNCLOSED_MATH"),
    (r"Visible. \iffalse Hidden.", "UNCLOSED_CONDITIONAL"),
    (r"Visible. \newcommand{\again}{\again}\again", "RECURSIVE_MACRO"),
])
def test_uncertain_measurements_do_not_leak_partial_counts(source, reason):
    assert open_tex_bundle("draft.tex", {"draft.tex": source}) == {
        "status": "HOLD", "reason": reason, "at": "draft.tex", "facts": {},
    }
