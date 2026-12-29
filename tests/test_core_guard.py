from hashlib import sha256

import pytest

from paperstudio.guard import guard_change, validate_merged, validate_structure
from paperstudio.ingest import SourceMap
from paperstudio.models import (
    Anchor, Claim, ClaimRelation, Dependency, PatchOp, Project, ProjectState, Proposal, SourceFile,
)


def _project(text, *, fmt="latex", **extras):
    main = "main.tex" if fmt == "latex" else "main.md"
    state = ProjectState(project=Project(name="test", project_dir=".", format=fmt, entrypoint=main))
    files = {name: src.encode() for name, src in {main: text, **extras}.items()}
    for name, data in files.items():
        state.files.append(SourceFile(
            id=name, path=name, sha256=sha256(data).hexdigest(), size_bytes=len(data),
        ))
    return state, files


def _anchor():
    return Anchor(source_file_id="main.tex", source_sha256=sha256(b"x").hexdigest(),
                  original_span_sha256=sha256(b"x").hexdigest(), byte_start=0, byte_end=1,
                  char_start=0, char_end=1, utf16_start=0, utf16_end=1, line_start=1, line_end=1)


@pytest.mark.parametrize(("before", "after", "code"), [
    ("FlashAttention increases FLOPs from 66.6 to 75.2 GFLOPs and cuts IO from 40.3 to 4.4 GB.",
     "FlashAttention increases FLOPs from 75.2 to 66.6 GFLOPs and cuts IO from 4.4 to 40.3 GB.",
     "metric_relation_drift"),
    ("66.6/75.2 GFLOPs", "75.2/66.6 GFLOPs", "metric_relation_drift"),
    ("40.3 GB → 4.4 GB", "40.3 GB ← 4.4 GB", "metric_relation_drift"),
    ("40.3 GB → 4.4 GB", "40.3 MB → 4.4 MB", "unit_drift"),
    ("3 GB/token", "3 GB/batch", "denominator_drift"),
    ("3 ms per query", "3 ms per sample", "denominator_drift"),
    ("12 out of 100", "12 out of 1000", "number_drift"),
    ("12 of 100", "12 and 100", "denominator_drift"),
    ("只需4.4 GB", "只需40.3 GB", "number_drift"),
    (r"\textbf{Cost} fell by 4\%.", r"\textbf{Cost} fell by 4 GB.", "unit_drift"),
    ("accuracy 91%, recall 86%", "recall 91%, accuracy 86%", "metric_binding_drift"),
    ("Accuracy 91%, Recall 86%", "Recall 91%, Accuracy 86%", "metric_binding_drift"),
    ("Model Alpha scored 91%, Model Beta scored 86%", "Model Beta scored 91%, Model Alpha scored 86%",
     "metric_binding_drift"),
    ("66.6 GFLOPs for vanilla, 75.2 GFLOPs for FlashAttention.",
     "66.6 GFLOPs for FlashAttention, 75.2 GFLOPs for vanilla.", "metric_binding_drift"),
    ("A and B cost 4 and 9 ms, respectively.", "B and A cost 4 and 9 ms, respectively.",
     "metric_binding_drift"),
    ("A uses 66.6 GFLOPs, B uses 75.2 GFLOPs.", "B uses 66.6 GFLOPs, A uses 75.2 GFLOPs.",
     "metric_binding_drift"),
    ("IO decreased from 40.3 to 4.4 GB.", "IO increased from 40.3 to 4.4 GB.", "direction_drift"),
    ("for each x there exists y", "there exists y for every x", "quantifier_order"),
    ("For each x exists y.", "For each y exists x.", "quantifier_binding"),
    (r"$\forall x\ \exists y$", r"$\exists y\ \forall x$", "quantifier_order"),
    ("Some models work.", "All models work.", "quantifier_drift"),
    ("This holds for even one example.", "This holds for any one example.", "quantifier_drift"),
    ("Although the class can contain arbitrarily many concepts, no such choice suffices.",
     "While allowing the class to contain arbitrarily many concepts, the construction defeats every such choice.",
     "quantifier_drift"),
    ("It may converge.", "It guarantees convergence.", "certainty_drift"),
    ("The domain is bounded.", "The domain is unbounded.", "bound_drift"),
    ("x < 1", "x <= 1", "operator_drift"),
    ("x < y", "y < x", "operator_drift"),
    ("Up to 5 ms.", "At least 5 ms.", "operator_drift"),
    ("Only if X holds, the method converges.", "The method converges.", "condition_drift"),
    ("A correlates with B.", "A causes B.", "causality_drift"),
    ("A did not improve loss.", "A improved loss.", "negation_drift"),
    ("The effect isn't significant.", "The effect is significant.", "negation_drift"),
    (r"$x + \alpha$", r"$x + \beta$", "math_symbol_drift"),
    (r"\alpha", r"\beta", "math_symbol_drift"),
    ("x + y", "x - y", "math_symbol_drift"),
    (r"$\mathbf{x}$", r"$x$", "math_symbol_drift"),
    (r"\begin{align}x &= y\end{align}", r"\begin{align}x &= z\end{align}", "math_symbol_drift"),
    (r"Cost $x^2$.", "Cost $x^2.", "math_delimiter_balance"),
    (r"\textbf{Cost}", r"\textbf{Cost", "brace_balance"),
])
def test_high_risk_claim_changes(before, after, code):
    report = guard_change(before, after)
    assert report.status == "BLOCK"
    assert report.change_class == "UNSUPPORTED_DRIFT"
    assert code in {check.code for check in report.checks}
    assert report.source == "computed" and all(c.source == "computed" for c in report.checks)


@pytest.mark.parametrize(("before", "after"), [
    ("The analysis yields this result.", "We obtain this result."),
    ("It takes 40.30 GB.", "It requires 40.3 GB."),
    (r"$x \leq 1$", r"\( x ≤ 1 \)"),
    ("Each x has some y.", "Every x has some y."),
    ("Accuracy is 90%.", "Accuracy is 90%."),
    ("accuracy 91%, recall 86%", "recall 86%, accuracy 91%"),
    ("IO fell from 40.3 to 4.4 GB.", "IO dropped from 40.3 GB to 4.4 GB."),
    ("Memory increased from 2 to 4 GB.", "Memory rose to 4 GB from 2 GB."),
    ("Accuracy improved by 1% and loss fell by 2%.", "Loss fell by 2% and accuracy improved by 1%."),
    ("We study bounded and unbounded costs.", "We analyze bounded and unbounded costs."),
])
def test_equivalent_paraphrases(before, after):
    report = guard_change(before, after)
    assert report.status == "PASS" and report.change_class == "EQUIVALENT"


def test_narrowing_and_verified_correction_do_not_trust_stale_status():
    narrow = guard_change("All inputs work.", "Some inputs work.")
    assert narrow.status == "WARN" and narrow.change_class == "NARROWED"
    anchor = _anchor()
    claim = Claim(text="Cost is 4.4 GB.", verified=True, evidence_source="human",
                  relations=[ClaimRelation(metric="IO", value="4.4", unit="GB", evidence_anchor=anchor)])
    proposal = Proposal(id="cost", claim_ids=[claim.id], guard_status="PASS", source_anchors=[anchor])
    report = guard_change("Cost is 40.3 GB.", claim.text, proposal=proposal, claims=[claim])
    assert report.status == "WARN" and report.change_class == "EVIDENCE_CORRECTED"
    assert all(c.proposal_id == "cost" and c.anchor == anchor for c in report.checks)
    for changed in (claim.model_copy(update={"verified": False}),
                    claim.model_copy(update={"evidence_source": "model"}),
                    claim.model_copy(update={"relations": []})):
        assert guard_change("Cost is 40.3 GB.", claim.text, proposal=proposal, claims=[changed]).status == "BLOCK"
    assert guard_change("Cost is 40.3 GB.", "Cost is 8 GB.", proposal=proposal, claims=[claim]).status == "BLOCK"


def test_claim_relation_vocabulary_detects_local_subject_swaps():
    claim = Claim(text="test", relations=[ClaimRelation(subject="proposed stack", baseline="earlier stack")])
    report = guard_change("proposed stack 7 ms, earlier stack 5 ms",
                          "earlier stack 7 ms, proposed stack 5 ms", claims=[claim])
    assert "metric_binding_drift" in {c.code for c in report.checks}


def test_numbered_references_are_flagged_separately_from_measurements():
    assert guard_change("Fig. 2 shows 3 GB.", "Figure 3 shows 3 GB.").status == "WARN"
    assert guard_change("Fig. 2 shows 3 GB.", "Figure 3 shows 4 GB.").status == "BLOCK"


@pytest.mark.parametrize(("change", "code"), [
    (r"\input{missing}", "missing_include"),
    (r"\label{sec:A}", "duplicate_label"),
    (r"\eqref{unknown}", "missing_reference"),
    (r"\cref{sec:A,nope}", "missing_reference"),
    (r"\citep[see][p. 3]{known,missing}", "missing_citation"),
    (r"\begin{align} a=b \end{equation}", "environment_balance"),
    (r"\] a=b \[", "math_delimiter_balance"),
    (r"}{", "brace_balance"),
    (r"\input{main}", "include_cycle"),
])
def test_latex_integrity_across_files(change, code):
    state, data = _project(
        "\\input{片段/a}\r\n\\eqref{eq:b} \\cite{known}\n\\cref{sec:A,eq:b}",
        **{"片段/a.tex": "\\section{A}\\label{sec:A}\\input{b} % $ \\label{sec:A}\n",
           "片段/b.tex": r"\begin{equation}x=y\label{eq:b}\end{equation}",
           "refs.bib": "@article{known,\ntitle={Test}}\n"},
    )
    assert validate_structure(state, data, data).status == "PASS"
    merged = {**data, "片段/b.tex": data["片段/b.tex"] + change.encode()}
    report = validate_structure(state, data, merged)
    assert code in {c.code for c in report.checks if c.status == "BLOCK"}


def test_opaque_text_and_preexisting_errors():
    state, data = _project(
        "\\verb|$\\ref{ignore}{| \\% \\{ \\} % $ }\n"
        "\\begin{verbatim}\\label{x}\\ref{x}$}\\end{verbatim}\n"
        "\\ref{broken}\n"
    )
    report = validate_structure(state, data, data)
    assert report.status == "WARN"
    assert [(c.code, c.details["key"]) for c in report.checks] == [("missing_reference", "broken")]
    assert validate_structure(state, data, {"main.tex": b"Fixed."}).status == "PASS"


def test_removed_bibliography_entry_cannot_be_rescued_by_stale_keys():
    state, data = _project(r"\cite{key}", **{"refs.bib": "@book{key, title={A}}"})
    state.bib_keys = ["key"]
    report = validate_structure(state, data, {**data, "refs.bib": b""})
    assert any(c.code == "missing_citation" and c.status == "BLOCK" for c in report.checks)
    state, data = _project(r"\cite{key} \bibitem{key} A")
    report = validate_structure(state, data, {"main.tex": br"\cite{key}"})
    assert any(c.code == "missing_citation" and c.status == "BLOCK" for c in report.checks)


def test_markdown_heading_footnote_and_opaque_regions():
    state, data = _project(
        "# A Result\n[section](#a-result) [^a] [see][id]\n[^a]: Details.\n[id]: https://example.test\n"
        "~~~tex\n$\\label{hidden}{\n~~~\n\x60$bad\x60\n", fmt="markdown",
    )
    assert validate_structure(state, data, data).status == "PASS"
    bad = data["main.md"].replace(b"# A Result", b"# Renamed").replace(b"[^a]:", b"[^b]:")
    report = validate_structure(state, data, {"main.md": bad})
    assert {c.details["key"] for c in report.checks if c.status == "BLOCK"} == {"a-result", "md:^a"}


@pytest.mark.parametrize(("text", "code"), [
    ("Use $x$. Let $x$ denote the cost.", "symbol_before_definition"),
    ("Use $x$.", "undefined_symbol"),
])
def test_merged_reading_order_follows_include_expansion(text, code):
    state, data = _project(r"\input{defs}\input{body}", **{
        "defs.tex": "Let $x$ denote the cost.", "body.tex": "Use $x$.",
    })
    report = validate_merged(state, data, {**data, "defs.tex": b"", "body.tex": text.encode()})
    assert report.status == "WARN" and code in {c.code for c in report.checks}


def test_denote_predicate_does_not_define_its_object():
    state, data = _project("We audit costs. Let ARC denote the audit score. Use ARC.")
    assert validate_merged(state, data, data).status == "PASS"
    draft = {"main.tex": b"Use ARC. Denote ARC by the audit score."}
    assert validate_merged(state, data, draft).status == "WARN"


def test_existing_symbol_warning_and_hidden_labels():
    state, data = _project(r"Use \(\lambda\). Let \(\lambda\) denote the score.")
    report = validate_merged(state, data, data)
    assert report.status == "WARN" and report.checks[0].details["pre_existing"]
    state, data = _project(r"\label{x} Let $x$ denote the score. Use $x$.")
    assert validate_merged(state, data, data).status == "PASS"


def test_dependency_actions_preview_and_self_contained_custom_edit():
    state, original = _project("Introduction.")
    source = SourceMap(original["main.tex"])
    a = Proposal(id="M2", status="reject", suggested_ops=[
        PatchOp(op="insert", anchor=source.anchor("main.tex", 0, 0), new_text="Define GATE as the cost. "),
    ])
    b = Proposal(id="M4", status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=source.anchor("main.tex", 0, len(source.text)), new_text="Use GATE."),
    ])
    state.proposals = [a, b]
    state.dependencies = [Dependency(source_proposal_id="M4", target_proposal_id="M2",
                                     kind="requires_definition", reason="M4 uses the gate.")]
    merged = {"main.tex": b"Use GATE."}
    report = validate_merged(state, original, merged)
    assert report.status == "BLOCK"
    assert report.checks[0].proposal_id == "M4"
    assert report.checks[0].resolution_options == ["accept_dependencies", "edit_self_contained"]
    for selected in [set(), {"M2"}, {"M2", "M4"}]:
        assert validate_merged(state, original, merged, selected_ids=selected).status == "PASS"
    state.dependencies[0].term = "GATE"
    b.status = "custom"
    b.custom_ops = b.suggested_ops.copy()
    assert validate_merged(state, original, merged).status == "BLOCK"
    for text in [b"Define GATE as the cost. Use GATE.", b"Use the cost."]:
        assert validate_merged(state, original, {"main.tex": text}).status == "PASS"
    state.dependencies[0].term = "transition rule"
    draft = {"main.tex": b"We define the transition rule as follows. Use the transition rule."}
    assert validate_merged(state, original, draft).status == "PASS"


def test_symmetric_dependencies_and_ordering():
    state, data = _project("Original.")
    for name, text in [("A", "First."), ("B", "Second.")]:
        state.proposals.append(Proposal(id=name, status="accept",
                                        suggested_ops=[PatchOp(op="replace", anchor=_anchor(), new_text=text)]))
    edge = Dependency(source_proposal_id="B", target_proposal_id="A", kind="co_required")
    state.dependencies = [edge]
    assert validate_merged(state, data, data, selected_ids={"A"}).status == "BLOCK"
    edge.kind = "conflicts_with"
    assert validate_merged(state, data, data).status == "BLOCK"
    edge.kind = "ordering"
    assert validate_merged(state, data, {"main.tex": b"First. Second."}).status == "PASS"
    assert validate_merged(state, data, {"main.tex": b"Second. First."}).status == "BLOCK"


@pytest.mark.parametrize(("before", "after"), [
    ("The theorem rules out any polynomial bound.", "A polynomial bound cannot hold."),
    ("The theorem refutes the conjecture.", "The conjecture is impossible."),
    ("The theorem precludes this choice.", "This choice cannot work."),
])
def test_equivalent_negative_and_capability(before, after):
    result = guard_change(before, after)
    assert result.status != "BLOCK", result
    assert not {"negation_drift", "certainty_drift"} & {c.code for c in result.checks}


@pytest.mark.parametrize(("before", "after"), [
    ("The argument limits the sample size.",
     "The argument bounds the sample size. It does not settle the size of a compression description."),
    ("This does not resolve the problem.",
     "This does not resolve the problem. It is not yet the compression lower bound."),
])
def test_scope_review(before, after):
    result = guard_change(before, after)
    assert result.status == "WARN"
    assert result.change_class == "NARROWED"
    assert "negation_added_scope" in {c.code for c in result.checks}


@pytest.mark.parametrize(("before", "after"), [
    ("A improved loss.", "A did not improve loss."),
    ("A improved loss.", "A did not improve loss. It is not yet a proof."),
    ("A did not improve loss.", "A improved loss. It is not yet a proof."),
    ("This settles the problem.", "This does not settle the problem. We give details."),
    ("A improved loss. B converges.", "A did not improve loss. B converges."),
])
def test_scope_cannot_hide_reversal(before, after):
    assert guard_change(before, after).status == "BLOCK"


def test_definition_ignores_english_prose():
    text = ("To show its scope and to explain it, we rely on data with or without labels. "
            "We write to show how. We call its method useful. We introduce and analyze it. "
            "We define on demand. We introduce with care. We define or compare. "
            "The word scope appears again. We write scope here.")
    state, data = _project(text.lower())
    result = validate_merged(state, data, data)
    assert not [c for c in result.checks if c.code == "symbol_before_definition"]


@pytest.mark.parametrize("text", [
    "Use $x$. Let $x$ denote the cost.",
    "Use ARC. Denote ARC by a score.",
    r"Use \(\lambda\). Let \(\lambda\) denote cost.",
    "Use latency. We define latency := time.",
    r"Use cost. Define cost \coloneqq time.",
    "Use $rate$. Let $rate$ vary.",
    "Use x_1. Let x_1 vary.",
])
def test_definition_keeps_notation(text):
    state, data = _project(text)
    result = validate_merged(state, data, data)
    assert "symbol_before_definition" in {c.code for c in result.checks}


def test_math_article_and_ordinary_predicate_are_distinct():
    text = "A color is a label. This color represents a test. Let $a$ denote cost."
    state, data = _project(text)
    result = validate_merged(state, data, data)
    assert not [c for c in result.checks if c.code == "symbol_before_definition"]


@pytest.mark.parametrize(("before", "after"), [
    ("254 of 278", "254 of the 278"),
    ("254 of 278", "254 out of the 278"),
    ("254 out of 278", "254 out of the 278"),
    ("The cost was 15 ms.", r"\parbox{0.8\linewidth}{The cost was 15 ms.}"),
    ("The cost was 15 ms.", r"\parbox{0.5\textwidth}{The cost was 15 ms.}\vspace{12pt}"),
    (r"Take $Q_{p+1}$.", r"Take $Q_{p+1}$. This explains $Q_{p+1}$."),
    (r"Take $x_{t-1}$.", r"Take $x_{t-1}$. This explains $x_{t-1}$."),
])
def test_wave3_measurement_noise(before, after):
    result = guard_change(before, after)
    assert result.status != "BLOCK", result
    assert not {"number_drift", "denominator_drift"} & {c.code for c in result.checks}


@pytest.mark.parametrize(("before", "after", "code"), [
    ("A improved loss.", "A did not improve loss.", "negation_drift"),
    ("A did not improve loss.", "A improved loss without retraining.", "negation_drift"),
    ("The model works with labels.", "The model works without labels.", "negation_drift"),
    ("Some models work.", "All models work.", "quantifier_drift"),
    ("For each x exists y.", "Exists y for every x.", "quantifier_order"),
    ("254 of 278", "254 of the 280", "number_drift"),
    ("15 ms", "16 ms", "number_drift"),
    ("66.6 GFLOPs", "75.2 GFLOPs", "number_drift"),
    ("91.37%", "91.38%", "number_drift"),
    ("x < 1", "x < 2", "number_drift"),
    (r"$Q_{p+1}$", r"$Q_{p+2}$", "math_symbol_drift"),
])
def test_wave3_guard_evidence_and_red_lines(before, after, code):
    result = guard_change(before, after)
    assert any(c.code == code and c.status == "BLOCK" for c in result.checks), result
    for check in result.checks:
        details = check.details
        assert details["summary_zh"].endswith("。")
        for name in ("before_tokens", "after_tokens"):
            assert len(details[name]) <= 8 and all(isinstance(t, str) for t in details[name])


@pytest.mark.parametrize(("before", "after", "code"), [
    (r"\begin{equation}y=x\end{equation}",
     r"Each variable has a role. \begin{equation}y=x\end{equation}", "quantifier_added_context"),
    (r"$x=y$.", r"Every term is visible here: $x=y$.", "quantifier_added_context"),
    ("The model converges.", "The model converges without retraining.", "negation_added_scope"),
    ("The result holds.", "The result holds. This is not a general result.", "negation_added_scope"),
    (r"\begin{equation}y=x\end{equation}",
     r"We compute the output without extra labels. \begin{equation}y=x\end{equation}", "negation_added_scope"),
    ("This does not prove the claim.", "This does not prove the claim. It does not require extra data.",
     "negation_added_scope"),
])
def test_wave3_review_explanations(before, after, code):
    result = guard_change(before, after)
    assert result.status == "WARN" and code in {c.code for c in result.checks}, result


def test_measurement_details_are_concrete_and_bounded():
    result = guard_change("15 ms", "20 ms")
    assert result.checks[0].details["before_tokens"] == ["15"]
    assert result.checks[0].details["after_tokens"] == ["20"]
    result = guard_change("1 2 3 4 5 6 7 8 9 10", "1 2 3 4 5 6 7 8 9 11")
    assert len(result.checks[0].details["before_tokens"]) == 8


def test_display_wrapped_explanation_retains_constraint():
    before = r"\begin{equation}S=\{j:j\neq p\}\end{equation}"
    after = r"Each index $j\neq p$ appears here: " + before
    result = guard_change(before, after)
    assert result.status == "WARN" and "quantifier_added_context" in {c.code for c in result.checks}
    assert guard_change(before, after.replace(r"j\neq p", "j=p", 1)).status == "BLOCK"
    assert guard_change(before, "This does not estimate the effect: " + before).status == "WARN"
    assert guard_change("This estimates the effect.", "This does not estimate the effect. See below.").status == "BLOCK"
