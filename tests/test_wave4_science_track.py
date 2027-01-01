"""Check named scores and referenced appendices against visible evidence."""

from pathlib import Path

import pytest

from paperstudio.ingest import ingest
from paperstudio.models import Project, ProjectState
from paperstudio.research.science_track import (
    check_claim_against_evidence,
    check_scientific_sufficiency,
    reconstruct_scientific_decision,
)


def _ground(claim: str, section: str):
    return check_claim_against_evidence("c", claim, "s", sections={"s": section})


@pytest.mark.parametrize(("claim", "supported", "swapped"), [
    ("Alpha 0.91, Beta 0.78", "Beta 0.78, Alpha 0.91", "Beta 0.91, Alpha 0.78"),
    ("X 0.91 and Y 0.78", "Y 0.78 and X 0.91", "Y 0.91 and X 0.78"),
    ("Alpha 91, Beta 78", "Thus Beta 78, Alpha 91.", "Thus Beta 91, Alpha 78."),
    ("Alpha scores .91 and Beta scores .78.", "Hence Beta scores .78 and Alpha scores .91.",
     "Hence Beta scores .91 and Alpha scores .78."),
    ("alpha -0.2, beta +0.8", "beta +0.8, alpha -0.2", "Thus beta -0.2, alpha +0.8."),
])
def test_unitless_scores_stay_with_their_entities(claim: str, supported: str, swapped: str) -> None:
    assert _ground(claim, supported)["status"] == "PASS"
    result = _ground(claim, swapped)
    assert result["status"] == "HOLD"
    assert result["facts"]["unsupported_bindings"]


@pytest.mark.parametrize("evidence", [
    "Thus Beta 0.91, Alpha 0.78.",
    "Thus Alpha 0.91, Beta had no reported score.",
    "Thus Alpha 0.91, Beta 0.78%.",
    "Thus Alpha 0.91, Beta 0.78. Alpha 0.78, Beta 0.91.",
])
def test_inferential_prose_cannot_override_unitless_score_mismatches(evidence: str) -> None:
    assert _ground("Alpha 0.91, Beta 0.78", evidence)["status"] == "HOLD"


def test_numerical_prose_is_not_implicitly_a_named_score() -> None:
    assert _ground("Every even integer is divisible by 2.", "Proof. Each even integer is twice an integer.")["status"] == "PASS"


def _state(tmp_path: Path, text: str, filename: str = "main.tex") -> ProjectState:
    path = tmp_path / filename
    if path.suffix == ".tex":
        text = "\\documentclass{article}\n\\begin{document}\n\\section{Results}\n" + text + "\n\\end{document}"
    path.write_text(text, encoding="utf-8")
    doc = ingest(path)
    project = Project(name="Draft", project_dir=str(tmp_path), format=doc.format, entrypoint=doc.entrypoint)
    return ProjectState(project=project, files=doc.files, nodes=doc.nodes)


def _gate(state: ProjectState):
    gate = check_scientific_sufficiency(state)
    assert gate == reconstruct_scientific_decision(state).sufficiency_gate
    return gate


@pytest.mark.parametrize("marker", [r"\appendix", r"\begin{appendices}"])
def test_appendix_transition_does_not_capture_preceding_prose(tmp_path: Path, marker: str) -> None:
    state = _state(tmp_path, "See Appendix A.\n" + marker + "\n\\section{Proofs}\nDetails here.")
    prose = [n for n in state.nodes if n.type == "paragraph"]
    assert [(n.text, n.metadata["zone"]) for n in prose] == [
        ("See Appendix A.", "main"), ("Details here.", "appendix"),
    ]
    assert not _gate(state).should_halt_polishing


@pytest.mark.parametrize("tail", [
    r"\appendix",
    "\\appendix\n% Reserved for proofs.",
    r"\appendix\iffalse\section{Proofs}Hidden.\fi",
    r"\appendix\label{app:proof}\clearpage",
    r"\begin{appendices}\end{appendices}",
    r"\section{Why the appendix matters}Ordinary prose.",
    r"\section{Discussion of Appendix A}Ordinary prose.",
])
def test_empty_transition_or_heading_mention_is_not_an_appendix(tmp_path: Path, tail: str) -> None:
    state = _state(tmp_path, "See Appendix A for the argument.\n" + tail)
    gate = _gate(state)
    assert gate.should_halt_polishing
    assert any("Appendix A" in gap for gap in gate.blocking_gaps)


@pytest.mark.parametrize("tail", [
    r"\appendix",
    r"\appendix\label{app:proof}\clearpage",
    r"\begin{appendices}\end{appendices}\section{Conclusion}Main paper.",
])
def test_no_generic_target_from_controls_or_out_of_scope_prose(tmp_path: Path, tail: str) -> None:
    state = _state(tmp_path, "See the appendix for details.\n" + tail)
    assert _gate(state).should_halt_polishing


def test_existing_projects_prefer_source_order_over_stale_zone_metadata(tmp_path: Path) -> None:
    state = _state(tmp_path, "See the appendix.\n\\appendix")
    old_nodes = [
        n.model_copy(update={"metadata": {"zone": "appendix"}}) if n.type == "paragraph" else n
        for n in state.nodes
    ]
    assert check_scientific_sufficiency(state, root_nodes=old_nodes).should_halt_polishing


@pytest.mark.parametrize(("reference", "appendix", "missing"), [
    ("Appendix A and Appendix Z", r"\appendix\section{Proofs}Details.", "Appendix Z"),
    ("Appendix B", r"\appendix\section{Proofs}\subsection{Lemma}Details.", "Appendix B"),
    ("Appendix B", r"\appendix\chapter{Proofs}\section{Lemma}Details.", "Appendix B"),
    ("Appendix~Z", r"\section*{Appendix A: Proofs}Details.", "Appendix Z"),
    ("Appendix A", r"\section*{Appendix Z: Proofs}Details.", "Appendix A"),
])
def test_only_matching_appendix_identifiers_resolve(tmp_path: Path, reference: str, appendix: str, missing: str) -> None:
    gate = _gate(_state(tmp_path, f"See {reference} for details.\n{appendix}"))
    assert gate.should_halt_polishing
    assert any(f"reference(s): {missing}." in gap for gap in gate.blocking_gaps)


@pytest.mark.parametrize(("reference", "appendix"), [
    ("Appendix A", r"\appendix\section{Proofs}"),
    ("Appendix B", r"\appendix\section{Proofs}\section{More results}Details."),
    ("Appendix B", r"\appendix\section{Appendix A}\section{More results}Details."),
    ("Appendix~Z", r"\section*{Appendix Z: Proofs}Details."),
    ("the appendix", r"\appendix Further details appear here."),
    ("Appendix A", r"\iftrue\appendix\section{Proofs}Details.\fi"),
])
def test_visible_matching_appendices_resolve(tmp_path: Path, reference: str, appendix: str) -> None:
    assert not _gate(_state(tmp_path, f"See {reference} for details.\n{appendix}")).should_halt_polishing


@pytest.mark.parametrize(("heading", "missing"), [
    ("Appendix B: Derivation", False),
    ("Discussion of the appendix", True),
    ("Appendix A: Derivation", True),
])
def test_markdown_references_require_a_matching_heading_even_in_an_appendix_named_file(
    tmp_path: Path, heading: str, missing: bool,
) -> None:
    text = f"# Results\n\nSee Appendix B.\n\n## {heading}\n\nDetails."
    assert _gate(_state(tmp_path, text, "appendix-notes.md")).should_halt_polishing is missing


def test_appendix_identifier_cannot_come_from_the_next_paragraph(tmp_path: Path) -> None:
    text = "# Results\n\nSee the appendix for details.\n\n## Appendix\n\nA derivation follows."
    assert not _gate(_state(tmp_path, text, "main.md")).should_halt_polishing
