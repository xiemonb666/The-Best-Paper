"""Matched corruption/control experiments for physical, scientific and release integrity."""

import json
from dataclasses import FrozenInstanceError, replace
from hashlib import sha256

import pytest

try:
    import pymupdf as pdf
except ImportError:
    pdf = pytest.importorskip("fitz")

from paperstudio.manuscript import (
    EdgeKind,
    RegionKind,
    build_full_rebuild_plan,
    build_include_graph,
    build_manuscript_graph_from_nodes,
    build_pdf_page_inventory,
    cross_check_compiled_dependencies,
    enumerate_source_atoms,
    relocate_proof_to_appendix_atomic,
    stitch_preserved_appendix_pdf,
    verify_source_to_delivery_conservation,
)
from paperstudio.release import (
    EvidenceManifest,
    GateEvidence,
    ReleaseEvaluator,
    anonymity_evidence,
    asset_integrity_evidence,
    deliver_release_bundle,
    issue_release_certificate,
    proof_dependency_evidence,
    required_sections_evidence,
    source_snapshot_sha256,
    verify_certificate_against_artifact,
)
from paperstudio.venue.page_budget import measure_compiled_page_budget
from paperstudio.venue.registry import resolve_venue_policy


POLICY = resolve_venue_policy("icml_2026_initial")
IMPACT = (
    "Impact Statement",
    "This study uses public data and describes potential harms to readers.",
    "Future deployments require further checks for bias and privacy risks.",
)
MAIN = [("Lemma 1. Bounds hold.", "x = 1", "Table 1. Results")]
APPENDIX = [("Appendix A", "Proof. Done."), ("Proof. Second step.",), ("Proof. Last step.",)]
TEX = (
    r"\begin{lemma}Bounds hold.\end{lemma}"
    r"\begin{equation}x = 1\end{equation}"
    r"\begin{table}\caption{Results}\end{table}"
    r"\appendix\section{Appendix A}\begin{proof}Done.\end{proof}"
    r"\begin{proof}Second step.\end{proof}\begin{proof}Last step.\end{proof}"
)


def _sha(data):
    return sha256(data).hexdigest()


def _pdf(path, pages, *, toc=None, author="", header=""):
    """Render physical test fixtures. None denotes a proof raster with no text layer."""
    with pdf.open() as doc:
        for lines in pages:
            page = doc.new_page(width=440, height=580)
            if header:
                page.insert_text((45, 26), header)
            if lines is None:
                with pdf.open() as scan:
                    original = scan.new_page(width=440, height=580)
                    original.insert_text((45, 110), "Proof. This is only visible in the scan.")
                    page.insert_image(page.rect, pixmap=original.get_pixmap())
                continue
            for i, line in enumerate(lines):
                page.insert_text((45, 92 + i * 40), line, fontsize=10)
        if toc:
            doc.set_toc(toc)
        if author:
            doc.set_metadata({"author": author})
        path.write_bytes(doc.tobytes())
    return path


def _check(inventory, path, src=None, dest=None, mode="B-Preserve"):
    return verify_source_to_delivery_conservation(
        inventory,
        path,
        inventory.source_atoms if src is None else src,
        enumerate_source_atoms(path) if dest is None else dest,
        mode,
    )


@pytest.mark.parametrize(
    "operation", ["last", "middle", "joint_deletion", "reorder", "substitution"]
)
def test_preserve_detects_physical_sabotage_with_stale_ledgers(tmp_path, operation):
    # 1, 2, 4, 10 and same-length substitution. Keep the caller's evidence
    # unchanged to ensure the verifier really reads the delivered document.
    pages = [("For details see Appendix A.",), *APPENDIX]
    original = _pdf(tmp_path / "original.pdf", pages)
    inv = build_pdf_page_inventory(original)
    assert inv.page_count == 4 and inv.appendix_start_page == 2
    clean = _check(inv, original)
    assert clean.gate_status == "PASS"
    assert clean.source_coverage == clean.scientific_coverage == 1
    assert clean.editorial_coverage == clean.rendered_coverage == 1
    with pytest.raises(FrozenInstanceError):
        clean.source_coverage = 0
    if operation == "last":
        pages.pop()
    elif operation == "middle":
        del pages[2]
    elif operation == "joint_deletion":
        pages = [("The short manuscript.",)]
    elif operation == "reorder":
        pages[2], pages[3] = pages[3], pages[2]
    else:
        pages[2] = ("Proof. Different claim.",)
    changed = _pdf(tmp_path / "changed.pdf", pages)
    failed = _check(inv, changed, dest=inv.source_atoms)
    assert failed.gate_status == "FAIL" and failed.rendered_coverage < 1


def test_missing_appendix_file_and_compiler_record_disagreement(tmp_path):
    # 3. Source expansion and the compiler recorder independently expose loss.
    files = {
        "main.tex": r"\begin{document}See \ref{app:d}.\appendix\input{app/d}\end{document}",
        "app/d.tex": r"\section{Details}\label{app:d}\begin{proof}By induction.\end{proof}",
    }
    graph = build_include_graph(files, "main.tex")
    assert graph.ok and graph.nodes[-2].zone == "appendix"
    for ext, content in {
        "fls": "INPUT ./main.tex\nINPUT ./app/d.tex\n",
        "aux": r"\newlabel{app:d}{{D}{2}}",
        "log": "Output written on main.pdf (2 pages).",
        "bbl": r"\bibitem{a}Demo",
        "toc": r"\contentsline{section}{Details}{2}",
    }.items():
        (tmp_path / f"main.{ext}").write_text(content, encoding="utf-8")
    assert cross_check_compiled_dependencies(graph, tmp_path).ok
    broken = build_include_graph({"main.tex": files["main.tex"]}, "main.tex")
    assert not broken.ok and broken.missing_files == ("app/d.tex",)
    assert not cross_check_compiled_dependencies(broken, tmp_path).ok
    (tmp_path / "main.fls").write_text("INPUT main.tex\n", encoding="utf-8")
    (tmp_path / "main.log").write_text("LaTeX Warning: There were undefined references.")
    errors = cross_check_compiled_dependencies(graph, tmp_path).errors
    assert any("app/d.tex" in error for error in errors)
    assert any("undefined" in error for error in errors)


@pytest.mark.parametrize("drop", ["both_links", "limitation_and_dependency", "nested_equation"])
def test_independent_source_atoms_survive_joint_deletions(tmp_path, drop):
    # 5, 6. Local reference checks can be clean after both endpoints disappear.
    source = (
        r"\begin{limitation}\label{lim}Only finite sets.\end{limitation}"
        r"\begin{theorem}\label{thm}The bound holds.\end{theorem}"
        r"\begin{proof}Apply \ref{lim} to \ref{thm}.\[x=1\]\end{proof}"
    )
    if drop == "both_links":
        changed = source.replace(r"\label{thm}", "").replace(r"\ref{thm}", "")
    elif drop == "limitation_and_dependency":
        changed = source[source.index(r"\begin{theorem}") :].replace(r"Apply \ref{lim} to ", "")
    else:
        changed = source.replace(r"\[x=1\]", "")
    atoms = enumerate_source_atoms({"main.tex": source})
    assert [a.kind for a in atoms] == ["limitation", "theorem", "proof", "equation"]
    doc = _pdf(tmp_path / "paper.pdf", MAIN)
    inv = build_pdf_page_inventory(doc)
    assert _check(inv, doc, atoms, atoms, "A").passed
    after = enumerate_source_atoms({"main.tex": changed})
    report = _check(inv, doc, atoms, after, "A")
    assert report.scientific_coverage < 1 and not report.passed


def test_missing_both_ledgers_and_unresolved_atoms(tmp_path):
    path = _pdf(tmp_path / "source.pdf", MAIN + APPENDIX)
    inv = build_pdf_page_inventory(path)
    atoms = inv.source_atoms
    assert _check(inv, path).passed
    assert not _check(inv, path, atoms[1:], atoms[1:]).passed
    assert not _check(inv, path, (), ()).passed
    for disposition in ("UNRESOLVED", "REMOVED_WITH_EXPLICIT_JUSTIFICATION", "MERGED_WITH_TRACE"):
        changed = (replace(atoms[0], disposition=disposition), *atoms[1:])
        assert not _check(inv, path, atoms, changed).passed
    assert not _check(replace(inv, pages=inv.pages[:-1]), path).passed


def test_mixed_boundary_requires_classification_and_keeps_both_halves(tmp_path):
    # 14. The first appendix lines occupy the lower half of physical page 10.
    main = [(f"Main text on physical page {n}.",) for n in range(1, 10)]
    mixed = ("References", "[1] Author.", "", "", "", "", "Appendix A", "Proof. Done.")
    source = _pdf(
        tmp_path / "original.pdf",
        [*main, mixed, *APPENDIX[1:]],
        toc=[[1, "Appendix A", 10], [2, "Details", 11]],
    )
    inv = build_pdf_page_inventory(source)
    assert inv.mixed_boundary_pages == (10,)
    page = inv.pages[9]
    assert page.regions == (RegionKind.REFERENCES, RegionKind.APPENDIX)
    assert page.region_hints[-1].bbox[1] > page.media_box[-1] / 2
    compiled = _pdf(tmp_path / "main.pdf", main)
    output = tmp_path / "output.pdf"
    with pytest.raises(ValueError, match="mixed"):
        stitch_preserved_appendix_pdf(source, compiled, output, 10)
    assert not output.exists()
    stitch = stitch_preserved_appendix_pdf(source, compiled, output, 10, "preserve_whole_page")
    assert stitch.passed and stitch.mixed_boundary and not stitch.lossless
    assert _check(inv, output).passed
    dropped = _pdf(tmp_path / "lost.pdf", [*main, mixed[:2], *APPENDIX[1:]])
    assert not _check(inv, dropped).passed


def test_scanned_proof_is_a_physical_obligation(tmp_path):
    # 15. Page 3 has a rendered proof and zero extractable characters.
    source = _pdf(tmp_path / "scan.pdf", [*MAIN, APPENDIX[0], None, APPENDIX[-1]])
    inv = build_pdf_page_inventory(source)
    scan = inv.pages[2]
    assert not scan.has_extractable_text and scan.visual_block_count == 1
    assert scan.extraction_status == "IMAGE_ONLY" and scan.source_page == 3
    assert scan.regions == (RegionKind.APPENDIX,) and _check(inv, source).passed
    dropped = _pdf(tmp_path / "lost.pdf", [*MAIN, APPENDIX[0], APPENDIX[-1]])
    assert not _check(inv, dropped).passed
    assert not build_full_rebuild_plan(inv, {"main.tex": TEX}, source).passed


def test_shared_input_and_atomic_rollback():
    # 16. The same physical span has two semantic occurrences.
    proof = r"\begin{proof}\label{pf}Assume x is positive. Thus x is nonzero.\end{proof}"
    single = {"main.tex": r"\begin{document}\input{shared}\end{document}", "shared.tex": proof}
    shared = {**single, "main.tex": r"\input{shared}\appendix\input{shared}"}
    graph = build_include_graph(shared, "main.tex")
    assert graph.repeated_files == ("shared.tex",)
    nodes = [node for node in graph.nodes if node.file_id == "shared.tex"]
    assert [n.zone for n in nodes] == ["main", "appendix"]
    assert len({n.stable_atom_id for n in nodes}) == 2
    assert nodes[0].source_span == nodes[1].source_span
    with pytest.raises(ValueError, match="shared"):
        graph.assert_single_occurrence("shared.tex")
    before = shared.copy()
    with pytest.raises(ValueError):
        relocate_proof_to_appendix_atomic(shared, "main.tex", "pf", "app.tex", "By positivity.")
    assert shared == before
    before = single.copy()
    with pytest.raises(ValueError, match="Undefined"):
        relocate_proof_to_appendix_atomic(
            single, "main.tex", "pf", "app.tex", r"See \ref{missing}."
        )
    assert single == before
    result = relocate_proof_to_appendix_atomic(
        single, "main.tex", "pf", "app.tex", "By positivity."
    )
    assert single == before and result["app.tex"].count(proof) == 1
    assert r"\ref{appendix:proof:pf}" in result["shared.tex"]
    assert "Assume x is positive." in result["shared.tex"]
    assert r"\input{app.tex}" in result["main.tex"]
    assert build_include_graph(result, "main.tex").ok


def test_only_proof_cycles_are_prohibited():
    graph = build_manuscript_graph_from_nodes(
        [
            {"id": "thm", "type": "theorem", "text": r"\label{t}See \ref{f} and \ref{tab}."},
            {"id": "pf", "type": "proof", "text": r"By \ref{l}."},
            {"id": "fig", "type": "figure", "text": r"\label{f}See \ref{t}."},
            {"id": "tab", "type": "table", "text": r"\label{tab}"},
            {"id": "ap", "type": "other", "text": r"\begin{appendices}"},
            {"id": "lemma", "type": "lemma", "text": r"\label{l}"},
        ]
    )
    assert len(RegionKind) == 18 and len(EdgeKind) == 12
    assert graph.nodes["lemma"].zone == RegionKind.APPENDIX
    edges = {(e.source, e.target, e.kind) for e in graph.edges}
    assert {
        ("pf", "thm", "proves"),
        ("pf", "lemma", "depends_on"),
        ("fig", "thm", "refers_to"),
        ("thm", "fig", "refers_to"),
        ("thm", "tab", "refers_to"),
    } <= edges
    assert graph.check_proof_dag_acyclic()
    graph.add_edge("lemma", "thm", "depends_on")
    assert not graph.check_proof_dag_acyclic()


def test_stitch_rebases_bookmarks_and_detects_metadata_headers_and_numbering(tmp_path):
    old = [("Theorem 1. Bounds hold.",), ("Appendix A", "Proof of Theorem 1.")]
    path = _pdf(
        tmp_path / "source.pdf", old, header="Running title: Original", toc=[[1, "Appendix A", 2]]
    )
    out = tmp_path / "combined.pdf"
    good = _pdf(
        tmp_path / "main.pdf",
        [("New introduction.",), old[0]],
        header="Running title: Original",
        toc=[[1, "Introduction", 1]],
    )
    clean = stitch_preserved_appendix_pdf(path, good, out, 2)
    assert clean.lossless and clean.page_mapping == ((2, 3),)
    result = build_pdf_page_inventory(out)
    assert result.pages[2].bookmark_titles == ("Appendix A",)
    bad = _pdf(
        tmp_path / "bad.pdf",
        [("Theorem 2. Bounds hold.",)],
        author="Named Author",
        header="Running title: New",
    )
    failed = stitch_preserved_appendix_pdf(path, bad, out, 2)
    assert not failed.passed
    assert all(
        any(term in issue for issue in failed.issues)
        for term in ("/Author", "running header", "theorem 1")
    )


def test_rebuild_requires_exact_three_way_mapping_and_no_unpaired_additions(tmp_path):
    source = _pdf(tmp_path / "source.pdf", MAIN + APPENDIX)
    inv = build_pdf_page_inventory(source)
    control = build_full_rebuild_plan(inv, {"main.tex": TEX}, source)
    assert control.g1_passed, control.issues
    assert {v.status for v in control.verifications} == {"EXACT_VERIFIED"}
    assert {"equation", "lemma", "table", "proof"} <= {v.kind for v in control.verifications}
    for changed in (
        TEX.replace("x = 1", "x = 2"),
        TEX + r"\[z=42\]",
        TEX.replace(r"\begin{proof}Done.\end{proof}", ""),
    ):
        plan = build_full_rebuild_plan(inv, {"main.tex": changed}, source)
        assert not plan.passed and plan.unresolved_count
    extra = _pdf(tmp_path / "extra.pdf", MAIN + APPENDIX + [("x = 55",)])
    assert build_full_rebuild_plan(inv, {"main.tex": TEX}, extra).delivery_coverage < 1
    shifted = _pdf(tmp_path / "shifted.pdf", MAIN + APPENDIX, header="Running title: Revised")
    review = build_full_rebuild_plan(inv, {"main.tex": TEX}, shifted)
    assert not review.passed and any(v.status == "HUMAN_CHECK_NEEDED" for v in review.verifications)


def _gate(gate_id, digest, measurements=None, status="PASS"):
    return GateEvidence(
        gate_id=gate_id,
        status=status,
        artifact_sha256=digest,
        measurements=measurements or {"checked": 1},
        provenance="regression fixture",
    )


def _manifest(path, files, conservation=None):
    """External editorial/compile checks are fixture attestations. Measure G7-G9 on the PDF."""
    data = path.read_bytes()
    digest = _sha(data)
    gates = {key: _gate(key, digest) for key in ("G0", "G2", "G3", "G4", "G10")}
    if conservation is None:
        conservation = _check(build_pdf_page_inventory(path), path)
    gates["G1"] = GateEvidence.from_conservation_report(conservation, artifact_sha256=digest)
    gates["G5"] = _gate("G5", digest, {"figure_count": 0, "visual_reports": []})
    gates["G6"] = _gate("G6", digest, {"compiler_status": "compiled"})
    report = measure_compiled_page_budget(path, POLICY)
    gates["G7"] = GateEvidence.from_page_budget_report(report, artifact_sha256=digest)
    gates["G8"] = required_sections_evidence(data, POLICY)
    gates["G9"] = anonymity_evidence(data, supplements={}, author_names=["Named Author"])
    gates["G11"] = asset_integrity_evidence(digest, expected_sha256={}, assets={})
    return EvidenceManifest(
        target_artifact_sha256=digest,
        source_snapshot_sha256=source_snapshot_sha256(files),
        gates=gates,
        venue_policy=POLICY,
    )


def _evaluate(manifest, pdf_bytes=None):
    return ReleaseEvaluator().evaluate(manifest, final_pdf_bytes=pdf_bytes)


@pytest.fixture
def ready(tmp_path):
    path = _pdf(tmp_path / "main.pdf", MAIN + [IMPACT, ("References", "[1] Source.")])
    files = {
        "main.tex": TEX.split(r"\appendix")[0]
        + r"\section*{Impact Statement}"
        + " ".join(IMPACT[1:])
    }
    manifest = _manifest(path, files)
    control = _evaluate(manifest, path.read_bytes())
    assert control.delivery_identity == "SUBMISSION_READY", control
    return path.read_bytes(), files, manifest


def test_late_main_table_counts_on_page_nine_and_boolean_budget_is_rejected(tmp_path):
    # 7. Same table, moved over the physical limit into the reference section.
    main = [(f"Main content on page {n}.",) for n in range(1, 9)]
    table = "Table 1: Results from the main experiments."
    for spilled in (False, True):
        pages = [
            *main[:-1],
            main[-1] if spilled else (*main[-1], table),
            (*IMPACT, "References", "[1] Source.", *([table] if spilled else [])),
        ]
        path = _pdf(tmp_path / "float.pdf", pages)
        manifest = _manifest(path, {"main.tex": TEX})
        result = _evaluate(manifest, path.read_bytes())
        report = manifest.gates["G7"].measurements["page_budget_report"]
        assert report["last_counted_physical_page"] == (9 if spilled else 8)
        assert result.gate_statuses["G7"] == ("FAIL" if spilled else "PASS")
        if spilled:
            assert any(r["region_kind"] == "MAIN_TABLE" for r in report["overflow_regions"])
        manifest.gates["G7"] = _gate("G7", manifest.target_artifact_sha256, {"fits": True})
        assert "G7" in _evaluate(manifest, path.read_bytes()).blocking_gates


@pytest.mark.parametrize("body", [(), ("Impact Statement",)])
def test_absent_or_heading_only_impact_statement(tmp_path, body):
    # 8, 9. Bibliographic words must not count towards the mandatory body.
    for section, expected in ((IMPACT, "PASS"), (body, "FAIL")):
        path = _pdf(tmp_path / "statement.pdf", [*MAIN, (*section, "References", *IMPACT[1:])])
        manifest = _manifest(path, {"main.tex": TEX})
        assert _evaluate(manifest, path.read_bytes()).gate_statuses["G8"] == expected


@pytest.mark.parametrize("leak", ["text", "metadata"])
def test_supplement_author_exposure(tmp_path, ready, leak):
    # 11. Hold the primary PDF fixed while replacing only the supplement.
    data, _, manifest = ready
    for corrupt in (False, True):
        name = "Named Author" if corrupt else ""
        supplement = _pdf(
            tmp_path / "supplement.pdf",
            [("Results", name if leak == "text" else "")],
            author=name if leak == "metadata" else "",
        )
        manifest.gates["G9"] = anonymity_evidence(
            data,
            supplements={"supplement.pdf": supplement.read_bytes()},
            author_names=["Named Author"],
        )
        assert _evaluate(manifest, data).gate_statuses["G9"] == ("FAIL" if corrupt else "PASS")


def test_same_name_figure_drift_and_empty_visual_reports(ready):
    # 12. A successful report for the old asset cannot validate its replacement.
    data, _, manifest = ready
    digest = _sha(data)
    expected = {"plot.png": _sha(b"old data")}
    manifest.figure_count = 1
    manifest.gates["G5"] = _gate("G5", digest, {"figure_count": 1, "visual_reports": []})
    assert "G5" in _evaluate(manifest, data).blocking_gates
    manifest.gates["G5"] = _gate(
        "G5",
        digest,
        {
            "figure_count": 1,
            "visual_reports": [{"status": "PASS", "asset_sha256": expected["plot.png"]}],
        },
    )
    for content in (b"old data", b"swapped data"):
        manifest.gates["G11"] = asset_integrity_evidence(
            digest, expected_sha256=expected, assets={"plot.png": content}
        )
        result = _evaluate(manifest, data)
        if content == b"old data":
            assert result.delivery_identity == "SUBMISSION_READY"
        else:
            assert result.gate_statuses["G5"] == "STALE" and result.gate_statuses["G11"] == "FAIL"


def test_replay_after_one_byte_edit_and_certificate_claim_tampering(tmp_path, ready):
    # 13. Keep the PDF readable while changing precisely one byte.
    data, files, manifest = ready
    cert = issue_release_certificate(manifest, _evaluate(manifest, data))
    snapshot = source_snapshot_sha256(files)
    assert verify_certificate_against_artifact(cert, data, snapshot)
    changed = data[:-1] + (b" " if data[-1:] != b" " else b"\n")
    assert not verify_certificate_against_artifact(cert, changed, snapshot)
    assert not verify_certificate_against_artifact(cert, data, _sha(b"previous source"))
    replay = _evaluate(manifest, changed)
    assert "G11" in replay.stale_gates and "G11" in replay.blocking_gates
    assert replay.gate_statuses["G11"] == "FAIL"
    assert replay.gate_statuses["G6"] == "FAIL"
    forged = cert.model_dump(mode="json")
    forged["optimization_verified"] = True
    assert not verify_certificate_against_artifact(forged, data, snapshot)
    with pytest.raises(ValueError):
        deliver_release_bundle(tmp_path / "replay", cert, changed, files)
    assert not (tmp_path / "replay").exists()
    with pytest.raises(ValueError):
        deliver_release_bundle(tmp_path / "swapped", cert, data, {"main.tex": "new contents"})
    for name in ("../outside.tex", "C:/file.tex", "a/../b.tex", "NUL.tex"):
        with pytest.raises(ValueError):
            source_snapshot_sha256({name: "content"})


def test_independent_optimization_and_nonwaivable_gates(ready):
    data, _, manifest = ready
    digest = _sha(data)
    result = _evaluate(manifest, data)
    assert result.delivery_identity == "SUBMISSION_READY" and not result.optimization_verified
    manifest.gates["G12"] = _gate("G12", digest, {"calibrated_improvement": 0.02})
    assert _evaluate(manifest, data).optimization_verified
    for key in ("G0", "G1", "G2", "G5", "G6", "G7", "G11", "G9"):
        original = manifest.gates[key]
        manifest.gates[key] = _gate(key, digest, status="NOT_APPLICABLE")
        assert key in _evaluate(manifest, data).blocking_gates
        manifest.gates[key] = original
    manifest.venue_policy = POLICY.model_copy(update={"double_blind_required": False})
    manifest.gates["G9"] = _gate("G9", digest, status="NOT_APPLICABLE")
    assert _evaluate(manifest, data).delivery_identity == "SUBMISSION_READY"
    manifest.gates["G6"] = _gate("G6", digest, {"compiler_status": "failed"})
    assert _evaluate(manifest, data).gate_statuses["G6"] == "FAIL"
    assert _evaluate(manifest).gate_statuses["G6"] == "FAIL"


def test_stale_evidence_is_immutable_and_draft_notice_is_exact(tmp_path, ready):
    data, files, manifest = ready
    original = manifest.gates["G7"]
    with pytest.raises(TypeError):
        original.measurements["page_budget_report"]["status"] = "FAIL"
    with pytest.raises(ValueError):
        GateEvidence.model_validate({**original.model_dump(mode="json"), "status": "FAIL"})
    manifest.gates["G1"] = _gate("G1", _sha(b"old artifact"))
    manifest.invalidate_stale(_sha(data))
    assert manifest.gates["G1"].status == "STALE"
    assert manifest.gates["G7"].evidence_digest == original.evidence_digest
    decision = _evaluate(manifest, data)
    assert decision.delivery_identity == "EDITORIAL_DRAFT"
    assert decision.blocking_gates == decision.stale_gates == ("G1",)
    cert = issue_release_certificate(manifest, decision)
    output = deliver_release_bundle(tmp_path / "draft", cert, data, files)
    notice = (output / "DRAFT_OR_UNVERIFIED_NOTICE.txt").read_text(encoding="utf-8")
    assert notice.splitlines()[1:] == ["Blocking gates: G1", "Stale gates: G1"]


def test_verified_source_requires_all_six_snapshot_bound_checks(tmp_path):
    files = {"main.tex": r"\input{parts/result}", "parts/result.tex": TEX}
    digest = source_snapshot_sha256(files)
    gates = {key: _gate(key, digest) for key in ("G0", "G1", "G2", "G3", "G4", "G11")}
    manifest = EvidenceManifest(
        target_artifact_sha256=digest, source_snapshot_sha256=digest, gates=gates
    )
    decision = _evaluate(manifest)
    assert decision.delivery_identity == "VERIFIED_SOURCE"
    certificate = issue_release_certificate(manifest, decision)
    out = deliver_release_bundle(tmp_path / "source-release", certificate, None, files)
    assert (out / "DRAFT_OR_UNVERIFIED_NOTICE.txt").is_file() and not (out / "final.pdf").exists()
    assert (out / "source/parts/result.tex").read_text() == TEX
    for key in gates:
        del manifest.gates[key]
        assert _evaluate(manifest).delivery_identity == "EDITORIAL_DRAFT"
        manifest.gates[key] = gates[key]


@pytest.mark.parametrize("mode", ["A", "B-Preserve", "B-FullRebuild"])
def test_45_page_clean_release_is_replayable_in_each_mode(tmp_path, mode):
    main = [
        *MAIN,
        *((f"Main content on page {i}.",) for i in range(2, 9)),
        (*IMPACT, "References", "[1] Example."),
    ]
    appendix = [("Appendix A", "Proof. Done."), *((f"Proof. Step {i}.",) for i in range(2, 37))]
    source = _pdf(tmp_path / "source.pdf", main + appendix, toc=[[1, "Appendix A", 10]])
    inv = build_pdf_page_inventory(source)
    assert len(inv.pages) == inv.page_count == 45
    assert all(p.source_pdf_sha256 == _sha(source.read_bytes()) for p in inv.pages)
    body = (
        TEX.split(r"\appendix")[0]
        + "\n".join(p[0] for p in main[1:8])
        + r"\section*{Impact Statement}"
        + " ".join(IMPACT[1:])
        + r"\section*{References}[1] Example."
    )
    proofs = r"\section{Appendix A}\begin{proof}Done.\end{proof}" + "".join(
        rf"\begin{{proof}}Step {i}.\end{{proof}}" for i in range(2, 37)
    )
    files = {"main.tex": body + r"\appendix\input{proofs}", "proofs.tex": proofs}
    delivered = tmp_path / "delivered.pdf"
    if mode == "B-Preserve":
        compiled = _pdf(tmp_path / "compiled-main.pdf", main)
        stitch = stitch_preserved_appendix_pdf(source, compiled, delivered, 10)
        assert stitch.lossless and stitch.page_mapping[-1] == (45, 45)
        files = {"main.tex": body, "original.pdf": source.read_bytes()}
    else:
        _pdf(delivered, main + appendix)
        if mode == "A":
            graph = build_include_graph(files, "main.tex")
            assert graph.ok and graph.occurrences == ("main.tex", "proofs.tex")
            atoms = enumerate_source_atoms(graph.nodes)
            assert sum(atom.kind == "proof" for atom in atoms) == 36
            assert _check(inv, delivered, atoms, enumerate_source_atoms(files), mode).passed
        else:
            plan = build_full_rebuild_plan(inv, files, delivered)
            assert plan.passed and plan.unresolved_count == 0, plan.issues
            assert plan.source_coverage == plan.delivery_coverage == plan.tex_coverage == 1
    report = _check(inv, delivered, mode=mode)
    assert report.passed, report.issues
    manifest = _manifest(delivered, files, report)
    data = delivered.read_bytes()
    evaluation = _evaluate(manifest, data)
    assert evaluation.delivery_identity == "SUBMISSION_READY", evaluation
    assert not evaluation.optimization_verified
    certificate = issue_release_certificate(manifest, evaluation)
    out = deliver_release_bundle(tmp_path / "bundle", certificate, data, files)
    stored = json.loads((out / "RELEASE_CERTIFICATE.json").read_bytes())
    assert _sha((out / "RELEASE_MANIFEST.json").read_bytes()) == stored["manifest_sha256"]
    assert verify_certificate_against_artifact(
        stored, (out / "final.pdf").read_bytes(), source_snapshot_sha256(files)
    )
    assert not (out / "DRAFT_OR_UNVERIFIED_NOTICE.txt").exists()


def test_g2_joint_loss_even_without_dangling_references(ready):
    data, _, manifest = ready
    theorem = {"type": "theorem", "text": r"\label{bound}Finite bound."}
    original = build_manuscript_graph_from_nodes(
        [
            {"type": "limitation", "text": r"\label{limit}Finite sets only."},
            theorem,
            {"type": "proof", "text": r"Under \ref{limit}, apply the bound."},
        ]
    )
    revised = build_manuscript_graph_from_nodes(
        [theorem, {"type": "proof", "text": "Apply the bound."}]
    )
    assert not revised.unresolved_refs and revised.check_proof_dag_acyclic()
    for graph, expected in ((original, "PASS"), (revised, "FAIL")):
        manifest.gates["G2"] = proof_dependency_evidence(
            _sha(data), source=original, delivery=graph
        )
        assert _evaluate(manifest, data).gate_statuses["G2"] == expected


def test_missing_wrapped_proof_body_and_false_coverage_claim(tmp_path, ready):
    data, _, manifest = ready
    original = _pdf(
        tmp_path / "before.pdf", [*MAIN, ("Proof. Consider both cases.", "Case two is finite.")]
    )
    changed = _pdf(tmp_path / "after.pdf", [*MAIN, ("Proof. Consider both cases.",)])
    source = build_pdf_page_inventory(original)
    assert _check(source, original, mode="A").passed
    report = _check(source, changed, mode="A")
    assert report.scientific_coverage < 1
    evidence = GateEvidence.from_conservation_report(
        report, artifact_sha256=_sha(changed.read_bytes())
    )
    assert evidence.status == "FAIL"
    manifest.gates["G1"] = _gate("G1", _sha(data), dict(evidence.measurements))
    assert _evaluate(manifest, data).gate_statuses["G1"] == "FAIL"
    assert _evaluate(manifest, b"malformed artifact").gate_statuses["G6"] == "FAIL"


def test_zero_figure_count_cannot_override_a_measured_appendix_caption(tmp_path):
    path = _pdf(
        tmp_path / "figure.pdf",
        MAIN + [IMPACT, ("References",), ("Appendix A", "Figure A1: Flow.")],
    )
    manifest = _manifest(path, {"main.tex": TEX})
    assert _evaluate(manifest, path.read_bytes()).gate_statuses["G5"] == "FAIL"
    manifest.gates["G5"] = _gate(
        "G5",
        _sha(path.read_bytes()),
        {
            "figure_count": 1,
            "visual_reports": [{"status": "PASS"}],
        },
    )
    assert _evaluate(manifest, path.read_bytes()).gate_statuses["G5"] == "PASS"


def test_tampered_inventory_cannot_be_its_own_rebuild_control(tmp_path):
    original = _pdf(tmp_path / "source.pdf", MAIN + APPENDIX)
    inventory = build_pdf_page_inventory(original)
    shortened = replace(inventory, pages=inventory.pages[:-1])
    truncated = _pdf(tmp_path / "short.pdf", MAIN + APPENDIX[:-1])
    tex = TEX.replace(r"\begin{proof}Last step.\end{proof}", "")
    plan = build_full_rebuild_plan(shortened, {"main.tex": tex}, truncated)
    assert not plan.passed and any("inventory incomplete" in issue for issue in plan.issues)


def test_source_snapshot_refresh_does_not_renew_an_old_asset_check(tmp_path, ready):
    data, files, manifest = ready
    files = {**files, "plot.png": b"replacement"}
    manifest.source_snapshot_sha256 = source_snapshot_sha256(files)
    manifest.gates["G11"] = asset_integrity_evidence(
        _sha(data),
        expected_sha256={"plot.png": _sha(b"reviewed")},
        assets={"plot.png": b"reviewed"},
    )
    cert = issue_release_certificate(manifest, _evaluate(manifest, data))
    with pytest.raises(ValueError, match="Stale G11"):
        deliver_release_bundle(tmp_path / "bundle", cert, data, files)
    assert not (tmp_path / "bundle").exists()


def test_parser_nodes_retain_nested_math_and_persistent_appendix(tmp_path):
    from paperstudio.ingest.latex import ingest_latex

    path = tmp_path / "main.tex"
    path.write_text(
        r"\documentclass{article}\title{An example}\begin{document}"
        r"\begin{theorem}\label{t}A bound.\end{theorem}"
        r"\begin{proof}See \ref{f}.\[ x = 1 \]\end{proof}"
        r"\begin{figure}\caption{Data}\label{f}\end{figure}"
        r"\appendix\section{Proofs}\begin{lemma}Statement.\end{lemma}\end{document}",
        encoding="utf-8",
    )
    nodes = ingest_latex(path).nodes
    graph = build_manuscript_graph_from_nodes(nodes)
    assert not graph.unresolved_refs and graph.check_proof_dag_acyclic()
    assert any(node.zone == RegionKind.TITLE for node in graph.nodes.values())
    atoms = enumerate_source_atoms(nodes)
    assert [a.kind for a in atoms] == [
        "theorem",
        "proof",
        "equation",
        "figure",
        "appendix_section",
        "lemma",
    ]
    assert atoms[2].zone == RegionKind.MAIN_EQUATION and atoms[-1].zone == RegionKind.APPENDIX


@pytest.mark.parametrize("mutation", ["rotation", "hidden_text", "graphic"])
def test_equal_page_replacement_checks_geometry_text_and_render_independently(tmp_path, mutation):
    source = _pdf(tmp_path / "source.pdf", MAIN + APPENDIX)
    inv = build_pdf_page_inventory(source)
    with pdf.open(source) as doc:
        page = doc[-1]
        if mutation == "rotation":
            page.set_rotation(90)
        elif mutation == "hidden_text":
            page.insert_text((80, 200), "extra invisible text", render_mode=3)
        else:
            page.draw_rect((80, 190, 170, 240), fill=(0, 0, 0))
        changed = doc.tobytes()
    actual = build_pdf_page_inventory(changed)
    assert actual.page_count == inv.page_count
    if mutation == "hidden_text":
        assert actual.pages[-1].render_digest == inv.pages[-1].render_digest
    if mutation == "graphic":
        assert actual.pages[-1].content_digest == inv.pages[-1].content_digest
    assert _check(inv, source).passed and not _check(inv, changed).passed


def test_budget_digest_cannot_be_transplanted_or_replaced_by_a_flag(ready):
    data, _, manifest = ready
    budget = manifest.gates["G7"]
    with pytest.raises(TypeError):
        GateEvidence.from_page_budget_report(True, artifact_sha256=_sha(data))
    fields = budget.model_dump(mode="json", exclude={"evidence_digest"})
    fields["measurements"]["page_budget_report"]["total_pages"] += 1
    manifest.gates["G7"] = GateEvidence(**fields)
    assert _evaluate(manifest, data).gate_statuses["G7"] == "UNKNOWN"
    manifest.gates["G7"] = budget
    manifest.venue_policy = POLICY.model_copy(update={"main_page_limit": 99})
    assert "G7" in _evaluate(manifest, data).stale_gates


def test_mode_b_preserve_retains_and_rebases_internal_and_external_links(tmp_path):
    """Mode B-Preserve must retain internal & external hyperlinks without mutating streams."""
    source = _pdf(tmp_path / "src_links.pdf", [*MAIN, *APPENDIX])
    # Add internal (appendix->appendix, appendix->prefix) and external URI links to source
    with pdf.open(source) as doc:
        # Page 2 (index 1, first appendix page) -> Page 4 (index 3, last appendix page)
        doc[1].insert_link(
            {
                "kind": pdf.LINK_GOTO,
                "from": pdf.Rect(40, 80, 120, 96),
                "page": 3,
                "to": pdf.Point(45, 92),
            }
        )
        # Page 3 (index 2, appendix) -> Page 1 (index 0, main)
        doc[2].insert_link(
            {
                "kind": pdf.LINK_GOTO,
                "from": pdf.Rect(40, 80, 120, 96),
                "page": 0,
                "to": pdf.Point(45, 92),
            }
        )
        # Page 4 (index 3, appendix) -> External URI
        doc[3].insert_link(
            {
                "kind": pdf.LINK_URI,
                "from": pdf.Rect(40, 120, 180, 136),
                "uri": "https://example.org/reference",
            }
        )
        source.write_bytes(doc.tobytes())

    # Compiled main now has 2 pages (offset = +1 for preserved appendix pages!)
    compiled_main = _pdf(tmp_path / "main_two_pages.pdf", [*MAIN, ("Extra main page.",)])
    with pdf.open(compiled_main) as mdoc:
        mdoc[0].insert_link(
            {
                "kind": pdf.LINK_GOTO,
                "from": pdf.Rect(40, 120, 120, 136),
                "page": 1,
                "to": pdf.Point(45, 92),
            }
        )
        compiled_main.write_bytes(mdoc.tobytes())

    output = tmp_path / "stitched_with_links.pdf"
    report = stitch_preserved_appendix_pdf(source, compiled_main, output, appendix_start_page=2)
    assert report.passed and report.lossless
    assert report.preserved_link_count == 4

    with pdf.open(output) as out:
        assert len(out) == 5
        # Prefix -> Prefix (page 0 -> page 1)
        p0_links = out[0].get_links()
        assert len(p0_links) == 1 and p0_links[0]["kind"] == pdf.LINK_GOTO and p0_links[0]["page"] == 1
        # Rebased Appendix -> Appendix (old 1->3 becomes 2->4)
        p2_links = out[2].get_links()
        assert len(p2_links) == 1 and p2_links[0]["kind"] == pdf.LINK_GOTO and p2_links[0]["page"] == 4
        assert abs(p2_links[0]["to"].y - 92.0) < 1.0
        # Preserved Appendix -> Prefix (old 2->0 becomes 3->0)
        p3_links = out[3].get_links()
        assert len(p3_links) == 1 and p3_links[0]["kind"] == pdf.LINK_GOTO and p3_links[0]["page"] == 0
        # External URI preserved on last page (index 4)
        p4_links = out[4].get_links()
        assert len(p4_links) == 1 and p4_links[0]["kind"] == pdf.LINK_URI
        assert p4_links[0]["uri"] == "https://example.org/reference"


def test_required_sections_gate_blocks_unresolved_placeholder_even_above_min_words(tmp_path):
    """G8 must block unresolved placeholders like [AUTHOR-RESEARCH-DISCLOSURE-REQUIRED] even if >= 10 words."""
    icml27 = resolve_venue_policy("icml_2027_initial")
    doc_path = _pdf(
        tmp_path / "placeholder_disclosure.pdf",
        [
            (
                "Impact Statement",
                "This theoretical study bounds sample allocation costs and includes",
                "concrete guidance for preserving scenario identifiers during audits.",
                "AI Disclosure Statement",
                "This revision was edited with automated tooling for evaluation only.",
                "Authors must supply their own provenance history before submission.",
                "[AUTHOR-RESEARCH-DISCLOSURE-REQUIRED]",
                "References",
                "[1] Example reference.",
            )
        ],
    )
    ev = required_sections_evidence(doc_path.read_bytes(), icml27)
    assert ev.status == "FAIL"
    assert any("unresolved placeholder" in r for r in ev.failure_reasons)


def test_required_sections_gate_blocks_hyphen_wrapped_placeholder_across_narrow_columns(tmp_path):
    """G8 must still catch [AUTHOR-RESEARCH-\\nDISCLOSURE-REQUIRED] wrapped in narrow 2-col ICML lines."""
    icml27 = resolve_venue_policy("icml_2027_initial")
    doc_path = _pdf(
        tmp_path / "wrapped_placeholder.pdf",
        [
            (
                "Impact Statement",
                "This theoretical study bounds sample allocation costs and includes",
                "concrete guidance for preserving scenario identifiers during audits.",
                "AI Disclosure Statement",
                "This revision was edited with automated tooling for evaluation only.",
                "Authors must supply their own provenance history before submission.",
                "[AUTHOR-RESEARCH-",
                "DISCLOSURE-REQUIRED]",
                "References",
                "[1] Example reference.",
            )
        ],
    )
    ev = required_sections_evidence(doc_path.read_bytes(), icml27)
    assert ev.status == "FAIL"
    assert any("unresolved placeholder" in r for r in ev.failure_reasons)


def test_verify_visual_v11_supports_lossless_matplotlib_pdf_preservation(tmp_path):
    """Lossless preserved original vector PDF figures pass syntax/provenance/render with SHA binding."""
    from paperstudio.v9.visual_spec import BoundaryAssertion
    from paperstudio.visuals.engine import VisualDataLineage, VisualSpecV11, verify_visual_v11

    fig_pdf = _pdf(tmp_path / "fig1.pdf", [("Vector figure label",)])
    crop_png = tmp_path / "fig1_crop.png"
    with pdf.open(fig_pdf) as d:
        crop_png.write_bytes(d[0].get_pixmap(dpi=100).tobytes("png"))
    fig_sha = _sha(fig_pdf.read_bytes())
    crop_sha = _sha(crop_png.read_bytes())

    spec = VisualSpecV11(
        figure_id="fig:test_vector",
        claim_ids=["C1"],
        question_answered="Why does two-batch feedback beat one-batch coupling?",
        grammar_archetype="paradox_dual_curve_resnet",
        backend="matplotlib_pdf",
        caption="Lossless preserved original Matplotlib vector figure.",
        lineage=VisualDataLineage(
            evidence_type="ANALYTICAL",
            source_description="Losslessly extracted original vector figure for minimax excess squared risk B^{-3/2}.",
            source_file_sha256=fig_sha,
            asset_sha256=fig_sha,
            rendered_crop_sha256=crop_sha,
        ),
        boundary_assertions=[
            BoundaryAssertion(
                case_id="b1",
                description="Two-batch minimax rate B^{-3/2} at B=4 equals 0.125.",
                params={"B": 4},
                expression="abs(1.0 / (B ** 1.5) - 0.125) < 1e-12",
            )
        ],
    )
    rep = verify_visual_v11(
        spec,
        out_pdf_path=fig_pdf,
        rendered_crop_path=crop_png,
        vision_render_inspected=True,
        require_compiled_render=True,
        valid_claim_ids={"C1"},
    )
    assert rep.status == "PASS", rep.blocking_reasons
    assert rep.axes.syntax_verified and rep.axes.provenance_verified and rep.axes.compiled_render_verified

    # Removing hash binding MUST fail closed
    unbound = spec.model_copy(
        update={
            "lineage": spec.lineage.model_copy(update={"source_file_sha256": "", "asset_sha256": ""})
        }
    )
    rep_bad = verify_visual_v11(
        unbound,
        out_pdf_path=fig_pdf,
        rendered_crop_path=crop_png,
        vision_render_inspected=True,
        valid_claim_ids={"C1"},
    )
    assert rep_bad.status == "FAIL"


def test_service_pdf_compare_populates_bilateral_left_and_right_overlays(tmp_path):
    """In pdf_compare mode, PaperStudioService._locate_proposals must map BOTH left and right PDF rects."""
    from paperstudio.models import PatchOp, Proposal
    from paperstudio.service import PaperStudioService

    left_pdf = _pdf(
        tmp_path / "orig.pdf",
        [("We derive the minimax excess squared cost under each fixed target law.",)],
    )
    right_pdf = _pdf(
        tmp_path / "rev.pdf",
        [("We study matching assigned inputs to labels from an unknown target law.",)],
    )
    svc = PaperStudioService()
    proj = svc.open_project(left_pdf, project_dir=tmp_path / "cmp.paperproject", compare_path=right_pdf)
    st0 = svc.get_state(proj.id)
    node = st0.nodes[0]
    prop = Proposal(
        id="p-bilateral",
        category="curiosity_tension",
        issue_dimension="curiosity_tension",
        severity="high",
        title="Sharpen opening tension",
        why_hard_to_read="Fixed target law phrasing obscures minimax ambiguity.",
        how_revised="Clarify unknown target law immediately.",
        suggested_ops=[
            PatchOp(
                op="replace",
                anchor=node.anchor,
                new_text="We study matching assigned inputs to labels from an unknown target law.",
            )
        ],
        source_anchors=[node.anchor],
    )
    st1 = svc.add_proposals(proj.id, [prop])
    saved = st1.proposals[0]
    assert saved.source_anchors[0].pdf_page == 1
    assert len(saved.source_anchors[0].pdf_rects) >= 1
    assert saved.after_pdf_page == 1
    assert len(saved.after_pdf_rects) >= 1
