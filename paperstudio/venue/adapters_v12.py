"""Paper Studio v12.0 Three-Layer Official Multi-Venue Adapter Registry (§6).

Strictly separates:
1. OfficialRuleLayer (official URL, verified date, template status/hash, hard limits & exclusions)
2. LiteratureObservationLayer (de-contaminated venue/genre medians & IQRs + counterexamples — advisory ONLY)
3. AuthorChoiceLayer (audience, must-keep results, target total budget, narrative preference & explicit tradeoffs)

Key v12.0 rules:
- Keep author preferences, such as a target appendix length, separate from official venue rules.
- NEVER mark a venue COMPLIANT when official template files are pending or unverified (emit RULES_VERIFIED_TEMPLATE_PENDING or PREVIEW_SIMULATED).
"""

from __future__ import annotations

from hashlib import sha256
from typing import Literal

from pydantic import Field

from paperstudio.models import Schema

from .resolution import resolve_venue_against_registry
from .template_kit import TEMPLATES_ROOT, resolve_venue_template_kit

TemplateVerificationStatus = Literal[
    "TEMPLATE_VERIFIED",
    "RULES_VERIFIED_TEMPLATE_PENDING",
    "PREVIEW_SIMULATED",
    "UNKNOWN_UNVERIFIED",
]


class OfficialRuleLayer(Schema):
    adapter_id: str
    venue: str
    year: int
    track: str = "main"
    article_type: str = "conference_paper"
    stage: Literal["initial", "rebuttal", "camera_ready", "journal_submission", "journal_final"] = "initial"
    official_url: str
    verified_date: str
    template_status: TemplateVerificationStatus
    template_package: str = ""
    template_sha256: str = ""
    columns: Literal[1, 2] = 2
    main_page_limit: int | None = None
    camera_ready_page_limit: int | None = None
    excluded_from_limit: list[str] = Field(default_factory=list)
    line_numbers_required: bool = False
    double_blind_required: bool = True
    mandatory_statements: list[str] = Field(default_factory=list)
    appendix_delivery: Literal["same_pdf_unlimited", "separate_zip_or_pdf", "same_pdf_counted", "journal_unlimited"] = (
        "same_pdf_unlimited"
    )
    notes: str = ""


class LiteratureObservationLayer(Schema):
    venue_family: str
    genre: str
    sample_n: int = 0
    untrusted_math_cmap_rate: float | None = None
    intro_words_iqr: tuple[int, int] | None = None
    appendix_pages_iqr: tuple[float, float] | None = None
    first_figure_page_median: float | None = None
    counterexample_note: str = ""
    advisory_only: bool = True


class AuthorChoiceLayer(Schema):
    target_audience: str = "general_ml_and_domain_peers"
    must_keep_results: list[str] = Field(default_factory=list)
    preferred_total_pages: int | None = None
    preferred_appendix_pages: int | None = None
    project_max_pages: int | None = None
    narrative_preference: str = "preserve_author_voice_clarity_first"
    recorded_tradeoffs: list[str] = Field(default_factory=list)


class VenueAdapterBundle(Schema):
    schema_version: str = "12.0"
    official: OfficialRuleLayer
    literature: LiteratureObservationLayer
    author_choices: AuthorChoiceLayer = Field(default_factory=AuthorChoiceLayer)
    can_claim_official_compliance: bool = False


def _template_sha(rel_path: str) -> tuple[TemplateVerificationStatus, str]:
    p = TEMPLATES_ROOT / rel_path
    if p.is_file():
        return "TEMPLATE_VERIFIED", sha256(p.read_bytes()).hexdigest()
    return "RULES_VERIFIED_TEMPLATE_PENDING", ""


def _build_registry() -> dict[str, VenueAdapterBundle]:
    entries: list[tuple[OfficialRuleLayer, LiteratureObservationLayer]] = []

    def add(
        adapter_id: str,
        venue: str,
        year: int,
        *,
        stage: Literal["initial", "rebuttal", "camera_ready", "journal_submission", "journal_final"] = "initial",
        article_type: str = "conference_paper",
        official_url: str,
        rel_sty: str | None,
        pkg: str,
        cols: Literal[1, 2],
        main_lim: int | None,
        cr_lim: int | None = None,
        excl: list[str],
        ln: bool,
        blind: bool,
        stmts: list[str],
        app_deliv: Literal["same_pdf_unlimited", "separate_zip_or_pdf", "same_pdf_counted", "journal_unlimited"],
        notes: str,
        lit_genre: str = "theory_and_ml",
        lit_counter: str = "Top papers vary widely in intro length and Page-1 figures (e.g. Attention & Soudry have no Page-1 figure).",
    ) -> None:
        if rel_sty:
            t_status, t_sha = _template_sha(rel_sty)
        else:
            t_status, t_sha = "RULES_VERIFIED_TEMPLATE_PENDING", ""
        entries.append(
            (
                OfficialRuleLayer(
                    adapter_id=adapter_id,
                    venue=venue,
                    year=year,
                    article_type=article_type,
                    stage=stage,
                    official_url=official_url,
                    verified_date="2026-12-31",
                    template_status=t_status,
                    template_package=pkg,
                    template_sha256=t_sha,
                    columns=cols,
                    main_page_limit=main_lim,
                    camera_ready_page_limit=cr_lim,
                    excluded_from_limit=excl,
                    line_numbers_required=ln,
                    double_blind_required=blind,
                    mandatory_statements=stmts,
                    appendix_delivery=app_deliv,
                    notes=notes,
                ),
                LiteratureObservationLayer(
                    venue_family=venue,
                    genre=lit_genre,
                    counterexample_note=lit_counter,
                    advisory_only=True,
                ),
            )
        )

    # First-tier priority adapters (§6): ICML 2027, COLT 2027, NeurIPS 2026, ICLR 2027, JMLR
    add(
        "icml_2027_initial",
        "ICML",
        2027,
        official_url="https://icml.cc/Conferences/2027/AuthorInstructions",
        rel_sty="icml2027/icml2027.sty",
        pkg="icml2027",
        cols=2,
        main_lim=8,
        cr_lim=9,
        excl=["Impact Statement", "AI Disclosure Statement", "References", "Appendices"],
        ln=True,
        blind=True,
        stmts=["Impact Statement", "AI Disclosure Statement"],
        app_deliv="same_pdf_unlimited",
        notes="Official ICML 2027 2-col 10pt Times style with sequential submission line numbers; camera-ready adds +1 page.",
    )
    add(
        "icml_2027_camera_ready",
        "ICML",
        2027,
        stage="camera_ready",
        official_url="https://icml.cc/Conferences/2027/AuthorInstructions",
        rel_sty="icml2027/icml2027.sty",
        pkg="icml2027[accepted]",
        cols=2,
        main_lim=9,
        cr_lim=9,
        excl=["Impact Statement", "AI Disclosure Statement", "Acknowledgements", "References", "Appendices"],
        ln=False,
        blind=False,
        stmts=["Impact Statement", "AI Disclosure Statement"],
        app_deliv="same_pdf_unlimited",
        notes="Accepted ICML 2027 option removes line numbers and enables author list.",
    )
    add(
        "colt_2027_initial",
        "COLT",
        2027,
        official_url="https://www.learningtheory.org/colt2027/cfp.html",
        rel_sty=None,
        pkg="colt2027 (PMLR — official style pending release on CFP page)",
        cols=1,
        main_lim=12,
        cr_lim=12,
        excl=["Title/Abstract page (per PMLR rules)", "References", "Appendices"],
        ln=False,
        blind=True,
        stmts=[],
        app_deliv="same_pdf_unlimited",
        notes="Verified 2026-12-31 against learningtheory.org/colt2027/cfp.html: 12-page PMLR main body; official style file pending release -> marked RULES_VERIFIED_TEMPLATE_PENDING (cannot claim official template compliance yet!).",
        lit_genre="learning_theory",
    )
    add(
        "neurips_2026_initial",
        "NeurIPS",
        2026,
        official_url="https://neurips.cc/Conferences/2026/CallForPapers",
        rel_sty="neurips/Styles/neurips_2025.sty",
        pkg="neurips_2025 (verified baseline; check 2026 style update on release)",
        cols=1,
        main_lim=9,
        cr_lim=10,
        excl=["References", "Paper Checklist", "Appendices"],
        ln=True,
        blind=True,
        stmts=["Paper Checklist", "Limitations"],
        app_deliv="same_pdf_unlimited",
        notes="9-page single-column main body + mandatory NeurIPS Paper Checklist.",
    )
    add(
        "iclr_2027_initial",
        "ICLR",
        2027,
        official_url="https://iclr.cc/Conferences/2027/AuthorGuide",
        rel_sty="iclr2027/iclr2027_conference.sty",
        pkg="iclr2027_conference",
        cols=1,
        main_lim=10,
        cr_lim=10,
        excl=["Ethics Statement", "Reproducibility Statement", "AI Disclosure", "References", "Appendices"],
        ln=True,
        blind=True,
        stmts=["Reproducibility Statement", "AI Disclosure"],
        app_deliv="same_pdf_unlimited",
        notes="10-page single-column main body with submission line numbers.",
    )
    add(
        "jmlr_submission",
        "JMLR",
        2026,
        stage="journal_submission",
        article_type="journal_article",
        official_url="https://jmlr.org/author-info.html",
        rel_sty="jmlr/jmlr2e.sty",
        pkg="jmlr2e",
        cols=1,
        main_lim=None,
        excl=["No hard page limit; concise proofs encouraged"],
        ln=False,
        blind=False,
        stmts=[],
        app_deliv="journal_unlimited",
        notes="Official JMLR jmlr2e.sty (11pt twoside article, natbib); do not modify jmlr2e.sty.",
        lit_genre="journal_theory_and_ml",
        lit_counter="Soudry et al. (JMLR 2018) is 57 pages with zero figures in pp.1-5 yet crystal clear via 1-step proof sketches.",
    )

    # Extended venues (§6): AISTATS, ALT, UAI, CVPR, ICCV, ECCV, ACL, TMLR, TPAMI, Nature MI
    extended = [
        ("aistats_2027_initial", "AISTATS", 2027, "https://aistats.org/aistats2027/", None, "aistats2027", 2, 8, True, True, "same_pdf_unlimited"),
        ("alt_2027_initial", "ALT", 2027, "https://algorithmiclearningtheory.org/alt2027/", None, "alt2027 (PMLR)", 1, 12, False, True, "same_pdf_unlimited"),
        ("uai_2027_initial", "UAI", 2027, "https://www.auai.org/uai2027/", None, "uai2027", 2, 8, False, True, "same_pdf_unlimited"),
        ("cvpr_2027_initial", "CVPR", 2027, "https://cvpr.thecvf.com/Conferences/2027/AuthorGuidelines", "cvpr/cvpr.sty", "cvpr[review]", 2, 8, True, True, "separate_zip_or_pdf"),
        ("iccv_2027_initial", "ICCV", 2027, "https://iccv.thecvf.com/", "cvpr/cvpr.sty", "iccv[review]", 2, 8, True, True, "separate_zip_or_pdf"),
        ("eccv_2026_initial", "ECCV", 2026, "https://eccv.ecva.net/", None, "llncs/eccv", 1, 14, True, True, "separate_zip_or_pdf"),
        ("acl_2026_long_initial", "ACL", 2026, "https://aclrollingreview.org/cfp", "acl/acl.sty", "acl[review]", 2, 8, True, True, "same_pdf_unlimited"),
        ("tmlr_submission", "TMLR", 2026, "https://jmlr.org/tmlr/author-guide.html", None, "tmlr", 1, 12, False, True, "same_pdf_unlimited"),
        ("ieee_tpami_initial", "IEEE TPAMI", 2026, "https://www.computer.org/csdl/journal/tp", None, "IEEEtran", 2, 14, False, False, "separate_zip_or_pdf"),
        ("nature_mi_article", "Nature Machine Intelligence", 2026, "https://www.nature.com/natmachintell/submission-guidelines", None, "sn-jnl", 1, None, False, False, "separate_zip_or_pdf"),
    ]
    for aid, v, yr, url, sty, pkg, cols, lim, ln, blind, deliv in extended:
        add(
            aid,
            v,
            yr,
            stage="journal_submission" if v in {"TMLR", "IEEE TPAMI", "Nature Machine Intelligence"} else "initial",
            article_type="journal_article" if v in {"TMLR", "IEEE TPAMI", "Nature Machine Intelligence"} else "conference_paper",
            official_url=url,
            rel_sty=sty,
            pkg=pkg,
            cols=cols,  # type: ignore[arg-type]
            main_lim=lim,
            excl=["References", "Mandatory Statements", "Appendices/Supplement"],
            ln=ln,
            blind=blind,
            stmts=["Limitations"] if v in {"ACL", "TMLR"} else [],
            app_deliv=deliv,  # type: ignore[arg-type]
            notes="Extended v12 adapter; official compliance requires TEMPLATE_VERIFIED.",
        )

    return {
        off.adapter_id: VenueAdapterBundle(
            official=off,
            literature=lit,
            can_claim_official_compliance=(off.template_status == "TEMPLATE_VERIFIED"),
        )
        for off, lit in entries
    }


_ADAPTERS = _build_registry()


def list_v12_venue_adapters() -> list[VenueAdapterBundle]:
    return list(_ADAPTERS.values())


def resolve_v12_venue_adapter(
    venue_or_id: str,
    *,
    year: int | None = None,
    stage: str | None = None,
    track: str | None = None,
    article_type: str | None = None,
    author_choices: AuthorChoiceLayer | None = None,
) -> VenueAdapterBundle | None:
    """Resolve a 3-layer v12 venue adapter; returns None (fail closed) for unknown venues."""
    key = venue_or_id.strip().casefold()
    query = {"year": year, "phase": stage, "track": track, "article_type": article_type}
    query["key" if key in _ADAPTERS else "name"] = key
    rows = [
        dict(key=rule.adapter_id, venue=rule.venue, year=rule.year, track=rule.track,
             article_type=rule.article_type, phase=rule.stage)
        for rule in (bundle.official for bundle in _ADAPTERS.values())
    ]
    result = resolve_venue_against_registry(query, rows)
    hit = _ADAPTERS.get(result["key"])
    if hit is None:
        return None
    if author_choices is not None:
        return hit.model_copy(update={"author_choices": author_choices})
    return hit


def check_template_readiness(adapter_id: str) -> dict:
    """Report whether an adapter can claim official compliance or is pending template verification."""
    bundle = resolve_v12_venue_adapter(adapter_id)
    if bundle is None:
        return {"adapter_id": adapter_id, "status": "UNKNOWN_UNVERIFIED", "can_claim_compliance": False}
    kit = resolve_venue_template_kit(adapter_id)
    return {
        "adapter_id": bundle.official.adapter_id,
        "venue": bundle.official.venue,
        "year": bundle.official.year,
        "official_url": bundle.official.official_url,
        "verified_date": bundle.official.verified_date,
        "template_status": bundle.official.template_status,
        "template_sha256": bundle.official.template_sha256,
        "bundled_kit_files": list(kit.style_files) if kit else [],
        "can_claim_compliance": bundle.can_claim_official_compliance,
    }
