"""Regression checks for the shared syntax scanner and merged guard."""

from hashlib import sha256

import pytest

from paperstudio.guard import guard_change, validate_merged
from paperstudio.guard._merged import _first_uses
from paperstudio.guard._syntax import citation_spans, latex_comments, scan, visible, without_links
from paperstudio.ingest import SourceMap
from paperstudio.models import AuthorSignOff, PatchOp, Project, ProjectState, Proposal, SourceFile
from paperstudio.service import _evaluate, _guard_proposal


@pytest.mark.parametrize(("opening", "closing"), [
    (r"\[", r"\]"), (r"\begin{align*}", r"\end{align*}"), ("$$", "$$"),
])
def test_text_in_math_has_an_independent_delimiter_stack(opening, closing):
    expression = r"f(x)=1\quad\text{if {both} $x > 0$ and \(x < y\)}"
    text = opening + expression + closing + " and $z$."
    syntax = scan(text)
    assert not syntax.issues
    assert syntax.math == [expression, "z"]
    assert [text[a:b] for a, b in syntax.math_spans] == syntax.math
    for broken in (text.replace("0$", "0"), text.replace(r"\)", "$"), text.replace("}", "", 1)):
        assert scan(broken).issues
    assert scan(opening + "$x$" + closing).issues["math_delimiter_balance"]


def test_urls_and_verb_are_opaque_but_href_text_stays_visible():
    text = (r"\url{a%20b} \path{d%20e} \href{f%20g}{Use $x$ and \cite{body}} "
            r"\verb|% $| 90\% %only if X holds." "\r\n"
            r"\\% We did not replicate it." "\n" r"\cite{tail}")
    masked, _ = visible(text, markdown=False)
    assert list(latex_comments(text)) == ["only if X holds.", " We did not replicate it."]
    assert len(masked) == len(text) and masked.index("Use") == text.index("Use")
    assert masked.count("\n") == 2 and masked.count("\r") == 1
    assert "20" not in masked and r"90\%" in masked
    syntax = scan(masked)
    assert not syntax.issues and syntax.math == ["x"] and syntax.cites == {"body": 1, "tail": 1}


def test_multigroup_references_and_citations_preserve_raw_offsets():
    cite = "\\cites[see]{a,b}\n[also][p. 7]{c}{d}"
    text = r"\crefrange{x}{y}{ordinary text} " + cite + r" and \cite{e}."
    syntax = scan(text)
    assert syntax.refs == {"x": 1, "y": 1}
    assert syntax.cites == dict.fromkeys("abcde", 1)
    assert [(text[a:b], keys) for a, b, keys in citation_spans(text)] == [
        (cite, ["a", "b", "c", "d"]), (r"\cite{e}", ["e"]),
    ]
    plain = without_links(text)
    assert len(plain) == len(text) and "\n" in plain and "{ordinary text}" in plain
    assert "{y}" not in plain and "{d}" not in plain


def test_duplicate_slugs_respect_explicit_and_implicit_collisions():
    text = "# Intro\n# Other {#intro-1}\n# Intro-2\n" + "# Intro\n" * 3000
    syntax = scan(text, markdown=True)
    assert syntax.labels == {"intro": 1, **{f"intro-{i}": 1 for i in range(1, 3003)}}


def test_first_uses_index_preserves_boundaries_and_mathematical_articles():
    text = r"A test of a method. \ARC ARCx \lambda_1 $  a$ ARC-based \lambda. Use X_1, A-10-based."
    assert _first_uses(text, {"ARC", "a", r"\lambda", "X_1", "A-10", "X", "lambda"}) == {
        "ARC": text.index("ARC-based"), "a": text.index("a$"), r"\lambda": text.index(r"\lambda."),
        "X_1": text.index("X_1"), "A-10": text.index("A-10"),
    }


def test_guard_summaries_are_available_in_both_languages():
    review = guard_change("Accuracy was 90%.", "Accuracy was 94%.")
    assert review.status == "BLOCK"
    for check in review.checks:
        assert check.details["summary_en"] == check.message and check.message.isascii()
        assert check.details["summary_zh"].endswith("。")


def _transfer():
    before = "A does not converge. B does converge."
    after = "A does converge. B does not converge."
    raw = (before + "\n\nC does not converge. D does converge.").encode()
    path = "main.tex"
    source = SourceMap(raw)
    op = PatchOp(op="replace", anchor=source.anchor(path, 0, len(before)), new_text=after)
    proposal = Proposal(id="transfer", status="accept", suggested_ops=[op])
    state = ProjectState(
        project=Project(name="Review", project_dir=".", entrypoint=path, format="latex"),
        files=[SourceFile(id=path, path=path, size_bytes=len(raw), sha256=sha256(raw).hexdigest())],
        proposals=[proposal],
    )
    originals = {path: raw}
    review, digest = _guard_proposal(state, proposal, originals, {})
    assert any(c.status == "BLOCK" and c.code == "negation_drift" for c in review.checks)
    proposal.author_signoff = AuthorSignOff(pair_sha256=digest, codes=["negation_drift"], reason="Checked.")
    return state, originals


def test_signed_transfer_is_reported_once_and_only_for_the_current_pair():
    state, originals = _transfer()
    report, result = _evaluate(state, originals)
    assert [(c.proposal_id, c.status) for c in report.checks if c.code == "negation_drift"] == [
        ("transfer", "WARN"),
    ]
    assert report.status == "WARN"
    # No implicit trust in saved checks outside a fresh evaluation.
    assert validate_merged(state, originals, result.merged).status == "BLOCK"
    state.proposals[0].suggested_ops[0].new_text += " "
    assert _evaluate(state, originals)[0].status == "BLOCK"
    assert state.proposals[0].author_signoff is None


def test_single_author_signoff_does_not_waive_a_combined_transfer():
    state, originals = _transfer()
    source = SourceMap(originals["main.tex"])
    anchor = source.anchor("main.tex", source.text.index("C does"), len(source.text))
    state.proposals.append(Proposal(id="other", status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=anchor, new_text="C does converge. D does not converge."),
    ]))
    report, _ = _evaluate(state, originals)
    assert any(c.code == "negation_drift" and c.status == "BLOCK" and c.proposal_id is None
               for c in report.checks)
