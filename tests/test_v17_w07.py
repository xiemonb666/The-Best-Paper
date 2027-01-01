"""Mandatory venue statements follow the active, accepted TeX execution stream."""

import json

import pytest

from paperstudio.manuscript.venue_audit import (
    V11AuditRequest,
    _snapshot_digest,
    audit_project_venue,
    read_current_venue_audit,
)
from paperstudio.models import PatchOp, Proposal
from paperstudio.service import PaperStudioService
from paperstudio.venue import VENUE_POLICIES, audit_venue_compliance


_POLICY = VENUE_POLICIES["icml_2026_initial"]
_BODY = (
    "Independent reviewers should examine each recommendation for bias and record "
    "the consequences of any error before deployment in clinics."
)
_HEADING = r"\section*{Impact Statement}"
_STATEMENT = _HEADING + _BODY


def _check(fragment, expected):
    report = audit_venue_compliance(_POLICY, fragment)
    assert report.checked_mandatory_sections["Impact Statement"].startswith(expected)
    assert report.status == ("PASS" if expected == "PASS" else "FAIL")


@pytest.mark.parametrize(("env", "arg"), [
    ("SaveVerbatim", "{sample}"), ("BVerbatim", "[frame=single]"), ("LVerbatim", ""),
    ("VerbatimOut", "{sample.tex}"), ("alltt", ""), ("verbatim*", ""),
    ("Verbatim", ""), ("lstlisting", ""), ("minted", "{latex}"),
    ("comment", ""), ("filecontents*", "{sample.tex}"),
])
def test_opaque_environment_cannot_supply_a_heading_or_body(env, arg):
    example = "\\begin{" + env + "}" + arg + "\n" + _STATEMENT + "\n\\end{" + env + "}"
    _check(example, "MISSING")
    _check(_HEADING + "Brief.\n" + example, "EMPTY_OR_STUB")
    _check(example + "\n" + _STATEMENT, "PASS")


@pytest.mark.parametrize("example", [
    "\\VerbatimInput\n[frame=single,\nlabel={\n" + _STATEMENT + "\n}]\n{sample.tex}",
    "\\VerbatimInput[frame=lines,label={[top]\n" + _STATEMENT + "\n[bottom]}]{sample.tex}",
    r"\verb|" + _STATEMENT + "|",
    r"\iffalse" + "\n" + _STATEMENT + "\n" + r"\fi",
    r"\iffalse\iftrue Inner.\fi" + "\n" + _STATEMENT + "\n" + r"\else Normal.\fi",
    r"\ifnum0=1 " + _STATEMENT + r"\else Normal.\fi",
    "% " + _STATEMENT,
    _STATEMENT + r"\begin{document}Normal.\end{document}",
    r"\begin{document}Normal.\end{document}" + _STATEMENT,
    r"\begin{document}Normal." + "\nImpact Statement\n" + _BODY + r"\end{document}",
])
def test_nonexecuted_examples_never_pass(example):
    _check(example, "MISSING")


@pytest.mark.parametrize("definition", [
    r"\newcommand{\notice}", r"\providecommand{\notice}", r"\DeclareRobustCommand{\notice}",
    r"\def\notice", r"\gdef\notice", r"\NewDocumentCommand{\notice}{}",
])
def test_only_an_invoked_definition_counts(definition):
    declaration = definition + "{\n" + _STATEMENT + "\n}"
    _check(declaration + r"\begin{document}Normal.\end{document}", "MISSING")
    _check(declaration + r"\begin{document}Normal.\notice\end{document}", "PASS")


def test_definition_order_shadowing_and_substitution():
    good = r"\newcommand{\notice}{" + _STATEMENT + "}"
    bad = r"\newcommand{\notice}{Ordinary text.}"
    _check(good + r"\providecommand{\notice}{Skipped.}\notice", "PASS")
    _check(bad + r"\providecommand{\notice}{" + _STATEMENT + r"}\notice", "MISSING")
    _check(good + r"{\renewcommand{\notice}{Scoped.}\notice}", "MISSING")
    _check(good + r"{\renewcommand{\notice}{Scoped.}}\notice", "PASS")
    _check(bad + r"{\gdef\notice{" + _STATEMENT + r"}}\notice", "PASS")
    _check(r"\notice " + good, "MISSING")
    _check(r"\newcommand{\notice}[1]{\section*{Impact Statement}\emph{#1}}\notice{" + _BODY + "}", "PASS")


def test_nested_active_branch_and_inactive_order_markers():
    _check(r"\iffalse\iftrue\printbibliography\fi\else " + _STATEMENT + r"\fi", "PASS")
    _check(r"\ifnum0=1\printbibliography\else " + _STATEMENT + r"\fi", "PASS")
    _check(r"\iftrue\section{References}\else Other.\fi" + _STATEMENT, "ORDER_VIOLATION")
    _check(r"\newcommand{\refs}{\printbibliography}\refs" + _STATEMENT, "ORDER_VIOLATION")


def test_inline_headings_delimit_substantive_visible_prose():
    _check(r"\begin{document}\section[Short]{Impact Statement}" + _BODY + r"\end{document}", "PASS")
    _check(r"\section*{\textbf{Impact~Statement}}" + _BODY, "PASS")
    _check(r"\section{Other}\footnote{" + _STATEMENT + "}", "MISSING")
    _check(r"\section{Other}\caption{" + _STATEMENT + "}", "MISSING")
    _check(r"\section{Other}\title{" + _STATEMENT + "}", "MISSING")
    _check(_HEADING + r"None.\section{Discussion}" + _BODY, "EMPTY_OR_STUB")
    _check(_HEADING + r"None.\iffalse " + _BODY + r"\fi", "EMPTY_OR_STUB")
    _check(_HEADING + r"None.\label{" + _BODY + "}", "EMPTY_OR_STUB")
    _check(_HEADING + r"None.\def\words{" + _BODY + "}", "EMPTY_OR_STUB")
    _check(_HEADING + r"\def\words{" + _BODY + r"}\words", "PASS")


def test_markdown_fences_cannot_define_or_hide_a_statement():
    fenced = "```latex\n\\iffalse\n" + _STATEMENT + "\n```\n"
    _check(fenced, "MISSING")
    _check(fenced + "## Impact Statement\n" + _BODY, "PASS")


def test_each_required_section_needs_its_own_active_body():
    policy = VENUE_POLICIES["icml_2027_initial"]
    declaration = r"\newcommand{\disclose}{\section*{AI Disclosure Statement}" + _BODY + "}"
    paper = declaration + _STATEMENT + r"\iffalse\disclose\fi"
    report = audit_venue_compliance(policy, paper)
    assert report.checked_mandatory_sections == {"Impact Statement": "PASS", "AI Disclosure Statement": "MISSING"}
    assert audit_venue_compliance(policy, paper + r"\disclose").status == "PASS"


@pytest.mark.parametrize("invoked", [False, True])
def test_service_resolves_the_sealed_include_tree_in_order(tmp_path, invoked):
    source = tmp_path / "source"
    source.mkdir()
    files = {
        "main.tex": (
            r"\documentclass{article}\input{defs}\begin{document}"
            r"\section{Overview}Visible text.\iffalse\input{example}\fi\input{body}\end{document}"
        ),
        "defs.tex": r"\newcommand{\notice}{" + _STATEMENT + "}",
        "body.tex": (
            "\\VerbatimInput[frame=single,\nlabel={\n" + _STATEMENT + "\n}]{example.tex}\n"
            + r"\providecommand{\notice}{Skipped.}" + (r"\notice" if invoked else "Ordinary text.")
        ),
        "example.tex": _STATEMENT,
        "unused.tex": _STATEMENT,
    }
    for name, text in files.items():
        (source / name).write_text(text, encoding="utf-8")
    service = PaperStudioService()
    project = service.open_project(source / "main.tex", tmp_path / "audit.paperproject", source_bundle=True)
    (source / "defs.tex").write_text(r"\def\notice{Changed since import.}", encoding="utf-8")
    snapshot = audit_project_venue(service, project.id, V11AuditRequest())
    result = snapshot["compliance"]
    assert result["status"] == ("PASS" if invoked else "FAIL")
    assert result["checked_mandatory_sections"]["Impact Statement"] == ("PASS" if invoked else "MISSING")
    assert read_current_venue_audit(service, service.get_state(project.id)) == snapshot
    # An older, internally consistent audit did not bind the active-section evaluator.
    snapshot.pop("section_evaluator_version")
    snapshot["snapshot_sha256"] = _snapshot_digest(snapshot)
    path = tmp_path / "audit.paperproject" / "artifacts" / "v11" / "v11_snapshot.json"
    path.write_text(json.dumps(snapshot), encoding="utf-8")
    assert read_current_venue_audit(service, service.get_state(project.id)) is None


def test_service_rechecks_the_accepted_section_body(tmp_path):
    main = tmp_path / "main.tex"
    body = "A human reviewer carefully checks each recommendation before a doctor makes a final treatment decision."
    main.write_text(r"\begin{document}" + _HEADING + "\n" + body + "\n" + r"\end{document}", encoding="utf-8")
    service = PaperStudioService()
    project = service.open_project(main, tmp_path / "audit.paperproject")
    pid = project.id
    original = audit_project_venue(service, pid, V11AuditRequest())
    assert original["compliance"]["status"] == "PASS"
    node = next(n for n in service.get_state(pid).nodes if n.type == "paragraph")
    service.add_proposals(pid, [Proposal(id="shorten", status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=node.anchor, new_text=body.replace("carefully ", "")),
    ])])
    assert read_current_venue_audit(service, service.get_state(pid)) is None
    accepted = audit_project_venue(service, pid, V11AuditRequest())
    assert accepted["compliance"]["checked_mandatory_sections"]["Impact Statement"].startswith("EMPTY_OR_STUB")
