"""Venue measurements on materialized, accepted projects."""

import pytest

from paperstudio.manuscript.venue_audit import V11AuditRequest, audit_project_venue, read_current_venue_audit
from paperstudio.models import PatchOp, Proposal
from paperstudio.service import PaperStudioService
from paperstudio.venue import VENUE_POLICIES, VenuePolicy


def _project(tmp_path, text, *, entry="paper.tex", files=None):
    for path, content in {entry: text, **(files or {})}.items():
        (tmp_path / path).write_text(content, encoding="utf-8")
    svc = PaperStudioService()
    project = svc.open_project(tmp_path / entry, tmp_path / "draft.paperproject")
    return svc, project.id


@pytest.fixture
def journal(monkeypatch):
    policy = VenuePolicy(
        policy_id="optics_regular", venue="Frontiers in Optics", year=2031,
        track="journal", article_type="regular", submission_phase="initial",
        main_word_limit=4, abstract_word_limit=3, display_item_limit=1,
        exempt_regions=["ABSTRACT", "METHODS", "REFERENCES", "APPENDIX"],
    )
    monkeypatch.setitem(VENUE_POLICIES, policy.policy_id, policy)
    return policy


def test_real_journal_enforces_both_word_limits(tmp_path):
    policy = next(p for p in VENUE_POLICIES.values()
                  if p.rule_strength == "HARD" and p.main_word_limit and p.abstract_word_limit)
    abstract_words, main_words = policy.abstract_word_limit + 1, policy.main_word_limit + 1
    svc, pid = _project(
        tmp_path,
        r"\begin{document}\begin{abstract}\input{summary}\end{abstract}"
        r"\section{Introduction}\input{results}\end{document}",
        files={"summary.tex": "proof " * abstract_words, "results.tex": "lens " * main_words},
    )
    result = audit_project_venue(svc, pid, V11AuditRequest(venue=policy.venue, year=policy.year))
    assert result["policy"]["policy_id"] == policy.policy_id
    assert result["measurements"]["abstract_words"] == abstract_words
    assert result["measurements"]["main_body_words"] == main_words
    assert result["compliance"]["status"] == "FAIL"
    assert {finding["code"] for finding in result["compliance"]["findings"]} >= {
        "MAIN_WORD_LIMIT_EXCEEDED", "ABSTRACT_WORD_LIMIT_EXCEEDED",
    }
    assert read_current_venue_audit(svc, svc.get_state(pid)) == result


@pytest.mark.parametrize("summary", [
    r"\begin{abstract}We \input{summary}\end{abstract}",
    r"\abstract{We \input{summary}}",
    r"\section*{Abstract}We \input{summary}",
])
def test_limits_are_inclusive_and_count_only_active_prose(tmp_path, journal, summary):
    preamble = r"\documentclass{article}\newcommand{\method}{study}"
    start = r"\begin{document}"
    source = preamble + (summary + start if summary.startswith(r"\abstract") else start + summary)
    source += r"""
\section{Main results}
\input{body}\input{body}
\begin{figure*}\caption{An image in the manuscript.}\end{figure*}
\iffalse extra \begin{table} hidden \end{table}\fi
\section{Methods}These words are exempt.
\appendix More prose. \begin{table} appendix \end{table}
\end{document}
"""
    svc, pid = _project(tmp_path, source, files={
        "summary.tex": r"\method\ \emph{lenses} $f$ \cite{x}",
        "body.tex": "Light % comment\n bends. " + r"\[ a+b=c \]\label{optics}",
    })
    result = audit_project_venue(svc, pid, V11AuditRequest(venue=journal.venue))
    assert result["measurements"] == {
        "abstract_words": 3, "main_body_words": 4, "display_items_count": 1,
        "status": "VERIFIED", "uncertainties": [],
    }
    assert result["compliance"]["status"] == "PASS"


def test_only_accepted_revision_counts(tmp_path, journal):
    svc, pid = _project(tmp_path, r"\begin{document}\input{body}\end{document}",
                        files={"body.tex": "The light bends here."})
    node = next(n for n in svc.get_state(pid).nodes if n.type == "paragraph")
    svc.add_proposals(pid, [Proposal(id="revise", status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=node.anchor, new_text="The light bends slightly here."),
    ])])
    (tmp_path / "body.tex").write_text("Unrelated changes.", encoding="utf-8")
    result = audit_project_venue(svc, pid, V11AuditRequest(venue=journal.venue))
    assert result["measurements"]["main_body_words"] == 5
    assert result["compliance"]["status"] == "FAIL"


def test_ambiguity_track_type_phase_and_key_conflicts(tmp_path, journal, monkeypatch):
    svc, pid = _project(tmp_path, r"\begin{document}A prism.\end{document}")
    for i, update in enumerate([{"track": "workshop"}, {"article_type": "brief"},
                                {"submission_phase": "camera_ready"}]):
        other = journal.model_copy(update={"policy_id": f"optics_{i}", **update})
        monkeypatch.setitem(VENUE_POLICIES, other.policy_id, other)

    def audit(**query):
        return audit_project_venue(svc, pid, V11AuditRequest(save_snapshot=False, **query))

    for query in [
        {"venue": journal.venue}, {"venue": journal.policy_id, "year": journal.year + 1},
        {"venue": journal.venue, "submission_track": "workshop", "article_type": "brief"},
    ]:
        result = audit(**query)
        assert result["policy"] is None
        assert result["compliance"]["status"] == "UNKNOWN"
    result = audit(venue=journal.venue, year=journal.year, submission_track="journal",
                   article_type="regular", phase="initial", track="generative_vision")
    assert result["policy"]["policy_id"] == journal.policy_id
    assert result["appendix_guidance"]["track"] == "generative_vision"


def test_partial_tex_count_cannot_pass(tmp_path, journal):
    svc, pid = _project(tmp_path, r"\begin{document}\unrecognized{Words.}\end{document}")
    result = audit_project_venue(svc, pid, V11AuditRequest(venue=journal.venue))
    assert result["measurements"]["status"] == "REVIEW_REQUIRED"
    assert result["compliance"]["status"] == "UNKNOWN"
    assert any(f["code"] == "VENUE_MEASUREMENT_INCOMPLETE" for f in result["compliance"]["findings"])


def test_display_limit_counts_main_floats_only(tmp_path, journal):
    svc, pid = _project(tmp_path, r"""
        \begin{document}
        \begin{figure}\caption{One.}\end{figure}
        \begin{table*}\caption{Two.}\end{table*}
        \[ 1 + 1 = 2 \]
        \appendix \begin{figure}\caption{Three.}\end{figure}
        \end{document}
    """)
    result = audit_project_venue(svc, pid, V11AuditRequest(venue=journal.venue))
    assert result["measurements"]["display_items_count"] == 2
    assert result["compliance"]["status"] == "FAIL"
    assert any(f["code"] == "DISPLAY_ITEM_LIMIT_EXCEEDED" for f in result["compliance"]["findings"])


def test_markdown_abstract_and_body_are_separate(tmp_path, journal):
    svc, pid = _project(tmp_path, "# Draft\n\n## Abstract\n\nWe study light.\n\n"
                        "## Results\n\nThe light bends slightly here.\n\n"
                        "## Methods\n\nDetailed procedures.\n\n## Appendix\n\nMore text.",
                        entry="paper.md")
    result = audit_project_venue(svc, pid, V11AuditRequest(venue=journal.venue))
    assert result["measurements"]["abstract_words"] == 3
    assert result["measurements"]["main_body_words"] == 5
    assert result["compliance"]["status"] == "FAIL"
