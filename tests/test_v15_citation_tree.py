"""Original, synthetic snapshot pairs. No project store or network is needed."""

import pytest

from paperstudio.citation import measure_tree_citation_layers, tree_citation_audit
from paperstudio.citation.verifier import CitationAuditReport, _duplicates, _entry
from paperstudio.docgraph.models import FieldMeasurement
from paperstudio.release import source_snapshot_sha256


def test_revised_source_cannot_borrow_original_inventory_or_dormant_library():
    original = {
        "main.tex": rb"\begin{document}\input{part}\bibliography{refs}\end{document}",
        "part.tex": rb"Orchards bloom early \cite{survey}.",
        "refs.bib": b"@misc{survey, title={Orchard observations}}",
        "inactive.bib": b"@misc{invented, title={Unrelated test fixture}}",
        "unused.tex": rb"\bibitem{invented} Also dormant.",
        "comparison/later.tex": rb"\cite{wrong}",
        "images/a.png": b"\x89PNG\r\n",
    }
    revised = {**original, "part.tex": rb"Orchards bloom late \cite{invented}."}
    before = tree_citation_audit(original, "main.tex")
    after = tree_citation_audit(revised, "main.tex")
    assert before["source_snapshot_sha256"] == source_snapshot_sha256(original)
    assert after["source_snapshot_sha256"] == source_snapshot_sha256(revised)
    assert before["source_snapshot_sha256"] != after["source_snapshot_sha256"]
    assert before["undefined_keys"] == [] and after["undefined_keys"] == ["invented"]
    assert after["unused_keys"] == ["survey"]
    assert before["citation_layers"]["bib_presence"]["status"] == "MEASURED"
    assert after["citation_layers"]["bib_presence"]["status"] == "EVIDENCE_CONFLICT"
    assert after["citation_layers"]["bib_presence"]["evidence"]["bibliography_files"] == ["refs.bib"]
    for row, key in ((before, "survey"), (after, "invented")):
        assert row["citation_layers"]["in_text_links"]["evidence"]["source_keys"] == {key: 1}
        assert row["total_bib_entries"] == row["total_cited_keys"] == 1
        for name in ("external_metadata", "claim_text_support"):
            field = row["citation_layers"][name]
            assert field["status"] == "EXTRACTION_FAILED"
            assert field["value"] is None and not field["evidence"]["checked"]
            assert field["reason"] and field["measurable_n"] == 0
    # Editing only the bibliography must recompute key closure as well.
    repaired = tree_citation_audit({**revised, "refs.bib": b"@misc{invented, title={Test}}"}, "main.tex")
    assert repaired["undefined_keys"] == []
    assert repaired["citation_layers"]["bib_presence"]["status"] == "MEASURED"
    assert before == tree_citation_audit(original, "main.tex")


def test_active_repeated_includes_inline_items_and_comment_boundaries():
    tree = {
        "paper/main.tex": rb"""\includeonly{body}
            \newcommand{\neverused}{\cite{ghost}}
            \begin{document}\include{draft}\include{body}
            \iffalse \input{absent}\cite{no} \else \input{parts/note}\fi
            \iftrue \input{parts/note} \else \input{absent}\fi
            \begin{thebibliography}{1}\input{items}\end{thebibliography}
            \end{document}\input{unreachable}\cite{dead}""",
        "paper/body.tex": rb"""90\% visible \citep[see][p. 2]{a,b}. % \cite{comment}
            \verb|\cite{ignored}| \begin{verbatim}\bibitem{fake}\end{verbatim}
            \nocite{*}\nocite{c}\addbibresource[location=local]{refs.bib}""",
        "paper/parts/note.tex": rb"\input{extra}\endinput \cite{discarded}",
        "paper/parts/extra.tex": rb"\textcite{a}",
        "paper/items.tex": rb"\bibitem[Sample (2019)]{b} Sample text. Related to \cite{c}.",
        "paper/refs.bib": b"% @misc{ignore, year=2020}\n@misc{a, year=2020}@book{c, year=2021}",
        "paper/draft.tex": rb"\cite{inactive}",
    }
    report = tree_citation_audit(tree, r"paper\main.tex")
    assert not report["warnings"]
    links, bib = (report["citation_layers"][k] for k in ("in_text_links", "bib_presence"))
    assert links["value"] == {"commands": 3, "keys": 2, "key_mentions": 4}
    assert links["evidence"]["source_keys"] == {"a": 3, "b": 1}
    assert links["evidence"]["source_occurrences"]["paper/parts/extra.tex"] == 2
    assert bib["value"]["entries"] == 3
    assert bib["evidence"]["defined_keys"] == ["a", "b", "c"]
    assert bib["evidence"]["inline_keys"] == ["b"]
    assert bib["evidence"]["nocite_keys"] == ["*", "c"]


def test_matching_titles_do_not_erase_publication_version_or_substitute_for_support():
    refs = [
        ("inproceedings", "short", {"booktitle": "Synthetic Conference"}),
        ("article", "long", {"journal": "Synthetic Letters", "note": "Extended version"}),
    ]
    common = {"author": "Pia Elm", "title": "Rare glyphs", "year": "2025"}
    audit = CitationAuditReport(entries=[_entry(kind, key, {**common, **extra}, 1)
                                         for kind, key, extra in refs])
    _duplicates(audit)
    assert not audit.duplicate_keys
    tree = {
        "main.tex": rb"Details \cite{short,long}.\bibliography{refs}",
        "refs.bib": "".join(
            "@" + kind + "{" + key + "," +
            ",".join(f"{k}={{{v}}}" for k, v in {**common, **extra}.items()) + "}"
            for kind, key, extra in refs
        ).encode(),
    }
    report = tree_citation_audit(tree, "main.tex")
    assert [e["publication_version"] for e in report["entries"]] == ["conference", "extended"]
    assert all(e["verification_status"] == "UNVERIFIED_OFFLINE" for e in report["entries"])
    assert report["total_bib_entries"] == report["total_cited_keys"] == 2
    assert report["citation_layers"]["claim_text_support"]["value"] is None


@pytest.mark.parametrize("extra", [
    {}, {"lost.tex": b"\xff"}, {"lost.tex": rb"\input{main}"},
    {"lost.tex": rb"\cite{\dynamicKey}"}, {"lost.tex": rb"\newcommand{\n}{\cite{x}}\n"},
    {"lost.tex": rb"\newif\ifuncertain \ifuncertain \cite{unknown}\fi"},
])
def test_incomplete_body_does_not_certify_absence(extra):
    report = tree_citation_audit({"main.tex": rb"Text \input{lost}", **extra}, "main.tex")
    assert report["total_cited_keys"] is None and report["warnings"]
    assert set(report["citation_layers"]) == {
        "in_text_links", "bib_presence", "external_metadata", "claim_text_support",
    }
    for layer in report["citation_layers"].values():
        assert FieldMeasurement.model_validate(layer).status == "EXTRACTION_FAILED"
        assert layer["value"] is None and layer["reason"]


@pytest.mark.parametrize("bib", [
    {}, {"refs.bib": b"\xff"}, {"refs.bib": b"@misc{z,title={broken}"}, {"refs.bib": b"not BibTeX"},
])
def test_unavailable_bibliography_does_not_prove_undefined_or_erase_body_evidence(bib):
    report = tree_citation_audit({"main.tex": rb"\cite{z}\bibliography{refs}", **bib}, "main.tex")
    assert report["total_cited_keys"] == 1
    assert report["total_bib_entries"] is None and report["warnings"]
    assert not report["undefined_keys"]
    layer = report["citation_layers"]["bib_presence"]
    assert layer["status"] == "EXTRACTION_FAILED"
    assert not layer["evidence"]["complete"] and layer["evidence"]["unresolved_keys"] == ["z"]


def test_duplicate_inline_and_bib_definition_are_a_conflict():
    tree = {"main.tex": rb"\cite{a}\bibitem{a} Alpha.\bibliography{refs}",
            "refs.bib": b"@book{a,title={Alpha}}"}
    report = tree_citation_audit(tree, "main.tex")
    assert report["total_bib_entries"] == 2 and report["duplicate_keys"] == ["a"]
    assert report["citation_layers"]["bib_presence"]["status"] == "EVIDENCE_CONFLICT"


def test_dynamic_inline_definition_does_not_erase_visible_body_links():
    layers = measure_tree_citation_layers({"main.tex": rb"\cite{x}\bibitem{\unknown} A."}, "main.tex")
    assert layers["in_text_links"]["value"]["keys"] == 1
    assert layers["bib_presence"]["status"] == "EXTRACTION_FAILED"


def test_unfamiliar_pandoc_keys_explicit_encoding_and_benign_absence():
    tree = {"note.md": b"---\nbibliography:\n - 'rare.bib'\n---\nCaf\xe9 [@az:2; -@north-9].",
            "rare.bib": b"@misc{az:2, year=2023}@misc{north-9, year=2022}"}
    layers = measure_tree_citation_layers(tree, "note.md", encodings={"note.md": "latin1"})
    assert layers["in_text_links"]["value"]["keys"] == 2
    assert layers["bib_presence"]["status"] == "MEASURED"
    no_cites = measure_tree_citation_layers({"note.md": b"A note.\n<!-- [@x] -->"}, "note.md")
    for name in ("in_text_links", "bib_presence"):
        assert no_cites[name]["status"] == "VERIFIED_ABSENT" and no_cites[name]["value"] == 0
    for name in ("claim_text_support", "external_metadata"):
        assert no_cites[name]["status"] == "STRUCTURALLY_NA"


def test_pdf_failures_use_only_the_requested_bytes():
    layers = measure_tree_citation_layers({"main.pdf": b"broken", "other.tex": rb"\cite{x}"}, "main.pdf")
    assert layers["in_text_links"]["status"] == layers["bib_presence"]["status"] == "EXTRACTION_FAILED"
    assert layers["claim_text_support"]["value"] is None
