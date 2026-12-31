"""Unit & regression tests for Paper Studio v12.0 Forensics, Embedded Layout, Reading Order & 3-Layer Venue Adapters."""

from __future__ import annotations

from pathlib import Path

import pymupdf as fitz

from paperstudio.forensics import (
    ModelVisibilityLedger,
    audit_pdf_forensics,
    build_cache_fingerprint,
    build_source_manifest,
    deduplicate_corpus_pedigrees,
    grade_pdf_equations,
    run_three_zone_needle_stress_test,
    strip_tounicode_cmaps_fixture,
)
from paperstudio.layout import audit_embedded_pdf_layout, audit_pdf_reading_order
from paperstudio.venue.adapters_v12 import (
    AuthorChoiceLayer,
    check_template_readiness,
    list_v12_venue_adapters,
    resolve_v12_venue_adapter,
)
from paperstudio.venue.template_kit import resolve_venue_template_kit, stage_venue_template_files


def _make_pdf(path: Path, pages_fn) -> Path:
    doc = fitz.open()
    pages_fn(doc)
    doc.save(str(path))
    doc.close()
    return path


def test_source_manifest_detects_blank_duplicate_html_error_and_dedups_pedigrees(tmp_path: Path) -> None:
    # 1. HTML error page masquerading as PDF
    bad = tmp_path / "error_404.pdf"
    bad.write_bytes(b"<html><body>404 Not Found - Cloudflare</body></html>")
    m_bad = build_source_manifest(bad)
    assert m_bad.download_status == "ERROR_PAGE"
    assert m_bad.integrity_passed is False

    # 2. Blank page + duplicate page render
    def build_dup(doc):
        p1 = doc.new_page(width=612, height=792)
        p1.insert_text((72, 100), "A Novel Coupling Theorem\narXiv:2612.12345v1", fontsize=14)
        p2 = doc.new_page(width=612, height=792)
        p2.insert_text((72, 100), "A Novel Coupling Theorem\narXiv:2612.12345v1", fontsize=14)
        doc.new_page(width=612, height=792)  # blank page 3

    dup_pdf = _make_pdf(tmp_path / "dup.pdf", build_dup)
    m_dup = build_source_manifest(dup_pdf, edition_stage="preprint")
    kinds = {a.kind for a in m_dup.anomalies}
    assert "DUPLICATE_PAGE_RENDER" in kinds
    assert "BLANK_PAGE" in kinds
    assert m_dup.integrity_passed is False

    # 3. Pedigree deduplication: preprint + camera_ready of same arXiv work_family_id vote once!
    p_pre = _make_pdf(
        tmp_path / "preprint.pdf",
        lambda d: d.new_page().insert_text((72, 100), "Same Paper Title\narXiv:2612.99999v1", fontsize=14),
    )
    p_cr = _make_pdf(
        tmp_path / "camera_ready.pdf",
        lambda d: (
            d.new_page().insert_text((72, 100), "Same Paper Title\narXiv:2612.99999v2", fontsize=14),
            d.new_page().insert_text((72, 100), "Extra camera-ready page.", fontsize=10),
        ),
    )
    m1 = build_source_manifest(p_pre, edition_stage="preprint")
    m2 = build_source_manifest(p_cr, edition_stage="camera_ready")
    pedigrees, dups = deduplicate_corpus_pedigrees([m1, m2])
    assert len(pedigrees) == 1
    assert pedigrees[0].edition_stage == "camera_ready"
    assert len(pedigrees[0].related_sha256s) == 1
    assert len(dups) == 1


def test_forensics_three_zone_needle_stress_test_localizes_exact_drop_stage(tmp_path: Path) -> None:
    src = _make_pdf(
        tmp_path / "six_page.pdf",
        lambda d: [d.new_page().insert_text((72, 100), f"Page {i} content.", fontsize=10) for i in range(1, 7)],
    )

    def full_parse(p: Path) -> dict[int, str]:
        with fitz.open(str(p)) as d:
            return {i + 1: d[i].get_text() for i in range(len(d))}

    # Clean pipeline -> all 3 zones survive
    rep_ok = run_three_zone_needle_stress_test(src, tmp_path / "ok", parse_fn=full_parse)
    assert rep_ok.all_zones_survived is True
    assert all(pr.first_drop_stage == "none" for pr in rep_ok.probes)

    # Simulated truncation dropping last page at model_input stage -> localized to model_input!
    rep_trunc = run_three_zone_needle_stress_test(
        src,
        tmp_path / "trunc",
        parse_fn=full_parse,
        model_input_fn=lambda idx_map: "\n".join(idx_map[k] for k in sorted(idx_map) if k < max(idx_map)),
    )
    assert rep_trunc.all_zones_survived is False
    last_probe = next(p for p in rep_trunc.probes if p.zone == "last_page")
    assert last_probe.present_in_parse is True
    assert last_probe.present_in_index is True
    assert last_probe.present_in_model_input is False
    assert last_probe.first_drop_stage == "model_input"

    # Composite cache key changes whenever parser or template version changes
    k1 = build_cache_fingerprint(source_sha256="abc", parser_version="11.0", template_id="icml2027")
    k2 = build_cache_fingerprint(source_sha256="abc", parser_version="12.0", template_id="icml2027")
    assert k1 != k2

    ledger = ModelVisibilityLedger(
        source_sha256="abc",
        cache_fingerprint=k2,
        total_input_pages=6,
        parsed_pages=[1, 2, 3, 4, 5, 6],
        indexed_pages=[1, 2, 3, 4, 5],
        dispatched_by_task={"audit": [1, 2, 3]},
    )
    assert ledger.missing_after_index() == [6]
    assert ledger.unseen_by_any_task() == [4, 5]


def test_embedded_layout_catches_fig2_legend_overflow_table_shrink_and_color_inversion_without_exterior_false_alarms(
    tmp_path: Path,
) -> None:
    def build_layout_cases(doc):
        # Page 1: Fig 1 (teal=class 0, rust=class 1) + shrunk 7.8pt Table 1
        p1 = doc.new_page(width=612, height=792)
        p1.insert_text((50, 120), "Regular body prose line with normal conference font size around ten points.", fontsize=10.0)
        # Fig 1 region above caption
        p1.draw_rect(fitz.Rect(330, 96, 338, 104), color=(0.0, 0.42, 0.47), fill=(0.0, 0.42, 0.47))
        p1.insert_text((342, 103), "class 0", fontsize=7.5)
        p1.draw_rect(fitz.Rect(420, 96, 428, 104), color=(0.68, 0.24, 0.07), fill=(0.68, 0.24, 0.07))
        p1.insert_text((432, 103), "class 1", fontsize=7.5)
        p1.insert_text((330, 140), "Figure 1. Synthetic threshold diagram under shifted calibration.", fontsize=9.5)
        # Shrunk 7.8pt Table 1 below caption
        p1.insert_text((330, 260), "Table 1. Synthetic configuration checklist.", fontsize=9.5)
        for row_i, rtxt in enumerate(["Workload    First check", "Queue routing    Fresh seeds", "Cache tier    Keep tags", "Counter    Fixed window"]):
            p1.insert_text((330, 282 + row_i * 14), rtxt, fontsize=7.8)

        # Page 2: Fig 2 with legend border overflow ("Adaptive tier (k=2)") AND legitimate exterior label ("plateau")!
        p2 = doc.new_page(width=612, height=792)
        # White-filled stroked legend box ending at x=486 so 'Adaptive tier (k=2)' crosses right border!
        p2.draw_rect(fitz.Rect(420, 120, 486, 165), color=(0.3, 0.3, 0.3), fill=(1.0, 1.0, 1.0), width=0.8)
        p2.insert_text((432, 134), "Static tier (k=1)", fontsize=7.1)
        p2.insert_text((432, 148), "Adaptive tier (k=2)", fontsize=7.1)  # intentionally crosses x=486!
        # Legitimate exterior label strictly outside the legend box (positive control!)
        p2.insert_text((512, 105), "plateau", fontsize=7.1)
        p2.insert_text((340, 200), "Figure 2. Equal-grid synthetic scaling curve.", fontsize=9.5)

        # Page 3 (Fig 6): Swapped color semantics (Y = 0 in rust, Y = 1 in teal!) + tiny 6.2pt legend
        p3 = doc.new_page(width=612, height=792)
        p3.draw_line((350, 90), (430, 130), color=(0.70, 0.24, 0.07), width=1.4)
        p3.insert_text((434, 132), "Y = 0", fontsize=6.2, color=(0.70, 0.24, 0.07))
        p3.draw_line((350, 130), (430, 90), color=(0.0, 0.42, 0.47), width=1.4)
        p3.insert_text((434, 94), "Y = 1", fontsize=6.2, color=(0.0, 0.42, 0.47))
        p3.insert_text((360, 146), "Both regimes active", fontsize=6.2)
        p3.insert_text((340, 180), "Figure 6. Synthetic binary regime diagram.", fontsize=9.5)

    pdf_path = _make_pdf(tmp_path / "layout_regression.pdf", build_layout_cases)
    rep = audit_embedded_pdf_layout(pdf_path, crop_out_dir=tmp_path / "crops")
    assert rep.passed is False
    # 1. Caught Fig. 2 legend overflow AND did NOT false-alarm on exterior "plateau"!
    assert any("Adaptive tier (k=2)" in o.text and o.overflow_side == "right" for o in rep.legend_overflows)
    assert not any("plateau" in o.text for o in rep.legend_overflows)
    assert any(o.crop_sha256 for o in rep.legend_overflows)
    # 2. Caught shrunk 7.8pt Table 1 AND shrunk 6.2pt Fig. 6 legend!
    assert any(f.region_kind == "table" and f.region_label == "Table 1" for f in rep.font_findings)
    assert any(f.region_kind == "figure_legend" and f.region_label == "Figure 6" for f in rep.font_findings)
    # 3. Caught Fig. 1 vs Fig. 6 binary label color polarity inversion!
    assert any(c.semantic_group == "binary_label_0" for c in rep.color_conflicts)


def test_reading_order_catches_float_split_sentence_split_theorem_and_line_jump(tmp_path: Path) -> None:
    def build_breaks(doc):
        # Page 1: prose ends mid-sentence before Table 1, continues after Table 1; Theorem 5.1 splits to Page 2
        p1 = doc.new_page(width=612, height=792)
        p1.insert_text((60, 100), "At fixed capacity the latency stays bounded in the", fontsize=10)
        p1.insert_text((60, 140), "Table 1. Summary of queue metrics across workloads.", fontsize=9)
        p1.insert_text((60, 160), "Static tier    0.04120", fontsize=9)
        p1.insert_text((60, 390), "denominator across every synthetic workload.", fontsize=10)
        p1.insert_text((320, 620), "Theorem 5.1 (Bounded queue). Fix d >= 1 and suppose", fontsize=10)

        # Page 2: continuation of Theorem 5.1 + sudden line numbers starting at 550!
        p2 = doc.new_page(width=612, height=792)
        for i in range(15):
            p2.insert_text((30, 80 + i * 20), str(550 + i), fontsize=7.5)
        p2.insert_text((60, 90), "that the arrival rate stays strictly below service capacity.", fontsize=10)

    pdf_path = _make_pdf(tmp_path / "reading_breaks.pdf", build_breaks)
    rep = audit_pdf_reading_order(pdf_path)
    assert rep.passed is False
    kinds = {b.kind for b in rep.reading_breaks}
    assert "FLOAT_SPLIT_SENTENCE" in kinds
    assert "CROSS_PAGE_SPLIT_THEOREM" in kinds
    assert len(rep.line_number_jumps) == 1
    assert rep.line_number_jumps[0].next_min_line == 550


def test_three_layer_venue_adapters_separate_verified_templates_from_pending_colt2027(tmp_path: Path) -> None:
    all_adapters = list_v12_venue_adapters()
    assert len(all_adapters) >= 15

    # ICML 2027 & JMLR have real bundled templates -> TEMPLATE_VERIFIED
    icml27 = resolve_v12_venue_adapter(
        "icml_2027_initial",
        author_choices=AuthorChoiceLayer(preferred_total_pages=46, project_max_pages=50),
    )
    assert icml27 is not None
    assert icml27.official.main_page_limit == 8
    assert icml27.official.template_status == "TEMPLATE_VERIFIED"
    assert icml27.can_claim_official_compliance is True
    assert icml27.author_choices.preferred_total_pages == 46

    jmlr = resolve_v12_venue_adapter("jmlr_submission")
    assert jmlr is not None and jmlr.official.template_status == "TEMPLATE_VERIFIED"
    kit = resolve_venue_template_kit("jmlr2e")
    assert kit is not None and "jmlr2e.sty" in kit.style_files
    staged = stage_venue_template_files("jmlr2e", tmp_path / "jmlr_stage")
    assert any(p.name == "jmlr2e.sty" for p in staged)

    # COLT 2027 CFP rules verified (12p PMLR), template pending -> MUST NOT claim official compliance!
    colt = check_template_readiness("colt_2027_initial")
    assert colt["template_status"] == "RULES_VERIFIED_TEMPLATE_PENDING"
    assert colt["can_claim_compliance"] is False

    # Unknown venue fails closed
    assert resolve_v12_venue_adapter("ImaginaryConf2099") is None


def test_forensics_equation_grader_and_null_tounicode_helper(tmp_path: Path) -> None:
    # Verify grade_pdf_equations detects numbered display equation and excludes lone symbol
    def build_eq(doc):
        p = doc.new_page(width=612, height=792)
        p.insert_text((100, 120), "R_p = 2 * integral(U - q_t) dt          (2.3)", fontsize=10)
        p.insert_text((100, 180), "∫", fontsize=10)  # lone integral sign -> must NOT count as equation!

    epdf = _make_pdf(tmp_path / "eq_sample.pdf", build_eq)
    egr = grade_pdf_equations(epdf, crop_out_dir=tmp_path / "eq_crops")
    assert egr.numbered_display_count == 1
    assert egr.records[0].equation_number == "2.3"
    assert egr.records[0].crop_sha256

    # strip_tounicode_cmaps_fixture leaves original untouched even on synthetic PDF
    out_strip = strip_tounicode_cmaps_fixture(epdf, tmp_path / "stripped.pdf", pages=(1,), mode="null_key")
    assert out_strip.is_file()
    frep = audit_pdf_forensics(out_strip, run_secondary_engines=True)
    assert frep.physical_pages == 1
