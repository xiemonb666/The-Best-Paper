"""The reading projection may omit TeX syntax, but must never move source anchors."""

from hashlib import sha256

import pytest

from paperstudio.ingest import ingest_latex
from paperstudio.ingest._visibility import mask_inactive_tex, visible_tex_nodes
from paperstudio.models import Project, ProjectState
from paperstudio.research.science_track import (
    check_scientific_sufficiency,
    reconstruct_scientific_decision,
)


def _ingest(tmp_path, source):
    path = tmp_path / "paper.tex"
    path.write_bytes(source.encode())
    doc = ingest_latex(path)
    for node in doc.nodes:
        anchor = node.anchor
        raw = doc.objects[anchor.source_file_id][anchor.byte_start:anchor.byte_end]
        assert raw == node.text.encode()
        assert anchor.original_span_sha256 == sha256(raw).hexdigest()
        assert source[anchor.char_start:anchor.char_end] == node.text
    project = Project(name="Draft", project_dir=str(tmp_path), format="latex", entrypoint=path.name)
    return ProjectState(project=project, files=doc.files, nodes=doc.nodes)


@pytest.mark.parametrize("newline", ["\r", "\r\n", "\n"])
def test_assumption_crosses_inline_and_comment_only_lines(tmp_path, newline):
    raw = newline.join([
        "\ufeff" + r"\section{Setup}",
        r"Assume % False. Suppose hidden claims are true.",
        r"  % \begin{proof} a spurious proof \end{proof}",
        r"  independent samples with 95\% coverage.",
        "",
        "A separate paragraph follows.",
    ])
    state = _ingest(tmp_path, raw)
    paragraphs = [n for n in state.nodes if n.type == "paragraph"]
    assert len(paragraphs) == 2
    first, last = paragraphs
    assert (first.anchor.line_start, first.anchor.line_end, last.anchor.line_start) == (2, 4, 6)
    assert first.read_only and not last.read_only
    reading = visible_tex_nodes(state.nodes)
    decision = reconstruct_scientific_decision(state.model_copy(update={"nodes": reading}))
    premise, = decision.assumptions
    assert premise.statement == r"Assume independent samples with 95\% coverage."
    assert premise.source_node_id == first.id
    assert "False" in first.text
    assert next(n for n in reading if n.id == first.id).read_only
    assert not next(n for n in reading if n.id == last.id).read_only


@pytest.mark.parametrize("branch", [
    r"\iffalse \begin{proof}An argument.\end{proof} \fi",
    r"\iffalse \iftrue \begin{proof}An argument.\end{proof} \fi \else Active words.\fi",
    r"\iftrue Active words.\else \begin{proof}An argument.\end{proof}\fi",
    r"\iftrue Active words.\iffalse \begin{proof}An argument.\end{proof}\fi Extra.\fi",
    r"\iffalse \begin{proof}An unfinished argument.",
    r"\begin{comment}\begin{proof}A discarded example.\end{proof}\end{comment}",
])
def test_disabled_proof_is_not_evidence_even_on_raw_body_scans(tmp_path, branch):
    state = _ingest(tmp_path, "We prove convergence of the sequence.\n" + branch)
    assert all(n.type != "proof" for n in state.nodes)
    assert check_scientific_sufficiency(state).should_halt_polishing
    reading = visible_tex_nodes(state.nodes)
    assert all(r"\begin{proof}" not in n.text for n in reading)
    assert any("Active words." in n.text for n in reading) == ("Active words." in branch)


def test_disabled_end_and_metadata_inside_theorem_do_not_escape(tmp_path):
    state = _ingest(tmp_path, r"""\begin{theorem}
We prove convergence of the sequence.
\iffalse\end{theorem}\begin{proof}Ghost.\end{proof}\label{ghost}\input{nowhere}\fi
Assume % Two unrelated sentences. This is hidden.
independent bounded observations.\label{live}
\end{theorem}""")
    theorem, = state.nodes
    assert theorem.type == "theorem" and theorem.label == "live"
    assert theorem.metadata["labels"] == ["live"]
    reading = visible_tex_nodes(state.nodes)
    assert check_scientific_sufficiency(state, root_nodes=reading).should_halt_polishing
    assert "Assume independent bounded observations." in reading[0].text
    assert "Ghost" not in reading[0].text


def test_active_proof_and_percent_escape_parity(tmp_path):
    state = _ingest(tmp_path, r"""We prove convergence of the sequence.
\iffalse Unused.\else\begin{proof}An actual argument.\end{proof}\fi""")
    reading = visible_tex_nodes(state.nodes)
    assert not check_scientific_sufficiency(state, root_nodes=reading).should_halt_polishing
    proof, = [n for n in reading if n.type == "proof"]
    assert proof.text == r"\begin{proof}An actual argument.\end{proof}"
    raw = "🙂 " + r"25\% visible \\% hidden \fi" + "\r\n" + r"\\\% literal"
    masked = mask_inactive_tex(raw)
    assert len(masked) == len(raw)
    assert masked.index("\r\n") == raw.index("\r\n")
    assert masked.startswith("🙂 " + r"25\% visible \\") and masked.endswith(r"\\\% literal")
    assert "hidden" not in masked


def test_literal_control_sequences_and_nested_conditions_preserve_offsets():
    text = (
        r"\verb|\iffalse| Active. \iffalse \ifdefined\ifdraft Ignored.\else Lost.\fi"
        " % \\else\n" + r" Hidden.\else \iftrue Retained.\else Hidden.\fi \fi Last."
    )
    masked = mask_inactive_tex(text)
    assert " ".join(masked.split()) == "Active. Retained. Last."
    for word in ("Active.", "Retained.", "Last."):
        assert masked.index(word) == text.index(word)


def test_deferred_conditionals_and_trailing_comments_do_not_hide_prose(tmp_path):
    state = _ingest(tmp_path, r"""\newcommand{\switchLater}{\iffalse}
Visible premise. % initial note
% another note

Another paragraph.""")
    _, first, note, next_note, second = state.nodes
    assert (first.text, second.text) == ("Visible premise.", "Another paragraph.")
    assert not first.read_only and not second.read_only
    assert note.type == next_note.type == "comment"
    assert (note.text, next_note.text) == ("% initial note", "% another note")
    assert [n.text for n in visible_tex_nodes(state.nodes)] == [first.text, second.text]


def test_service_analyzes_visible_prose_without_mutating_stored_source(tmp_path):
    from paperstudio.service import PaperStudioService

    source = tmp_path / "draft.tex"
    source.write_bytes(rb"""\begin{document}
We prove convergence of this estimator.

Assume % Unrelated. Suppose these observations are biased.
independent samples with bounded support.
\begin{proof}\iffalse Deferred argument.\fi\end{proof}
\end{document}""")
    service = PaperStudioService()
    project = service.open_project(source, project_dir=tmp_path / "review.paperproject")
    before = service.get_state(project.id)
    science = service.research_analysis(project.id)["science_track"]
    premise, = science["assumptions"]
    assert premise["statement"] == "Assume independent samples with bounded support."
    assert science["sufficiency_gate"]["should_halt_polishing"]
    assert service.get_state(project.id).nodes == before.nodes


def test_directory_entrypoint_keeps_actual_filename(tmp_path):
    (tmp_path / "MAIN.TeX").write_bytes(rb"\input{body}")
    (tmp_path / "body.tex").write_bytes(b"Body.")
    doc = ingest_latex(tmp_path)
    assert doc.entrypoint == doc.files[0].path == "MAIN.TeX"
