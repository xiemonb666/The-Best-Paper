"""Versioned 2025-2027 conference and journal submission policy registry (v11.0)."""

from __future__ import annotations

from functools import lru_cache
import json
import re
from pathlib import Path
from typing import Any, NamedTuple

from paperstudio.ingest import latex
from paperstudio.ingest._tex_scope import ScopeResult, project_tex
from paperstudio.ingest.markdown import iter_markdown_blocks, markdown_without_comments
from paperstudio.ingest.tex_metrics import count_tex_prose_words

from .resolution import _canonical, _split_name, resolve_venue_against_registry
from .policy import (
    AppendixBudgetGuidance,
    ComplianceFinding,
    MandatorySectionSpec,
    SubmissionPhase,
    VenueComplianceReport,
    VenuePolicy,
)


def _impact_statement_spec() -> MandatorySectionSpec:
    return MandatorySectionSpec(
        name="Impact Statement",
        section_patterns=[
            r"(?:^|\n)\s*(?:\\(?:sub)*section\*?\s*\{|#{1,3}\s*|\d+\.?\s*)?(?:Impact\s+Statement|Broader\s+Impact)\b",
        ],
        required=True,
        exempt_from_main_limit=True,
        must_appear_before="REFERENCES",
        min_words=15,
        rule_strength="HARD",
        notes="ICML requires a dedicated Impact Statement placed before References (exempt from 8p/9p main limit).",
    )


def _ai_disclosure_spec(name: str, notes: str) -> MandatorySectionSpec:
    return MandatorySectionSpec(
        name=name,
        section_patterns=[
            r"(?:^|\n)\s*(?:\\(?:sub)*section\*?\s*\{|#{1,3}\s*|\d+\.?\s*)?(?:AI\s+(?:Disclosure|Use|Usage)\s+Statement|LLM\s+Usage\s+Statement|Use\s+of\s+Large\s+Language\s+Models)\b",
        ],
        required=True,
        exempt_from_main_limit=True,
        min_words=10,
        rule_strength="HARD",
        notes=notes,
    )


def _neurips_checklist_spec() -> MandatorySectionSpec:
    return MandatorySectionSpec(
        name="NeurIPS Paper Checklist",
        section_patterns=[
            r"(?:^|\n)\s*(?:\\(?:sub)*section\*?\s*\{|#{1,3}\s*)?NeurIPS\s+Paper\s+Checklist\b",
        ],
        required=True,
        exempt_from_main_limit=True,
        min_words=40,
        rule_strength="HARD",
        notes="NeurIPS main track requires the official Paper Checklist (exempt from main page limit).",
    )


def _acl_limitations_spec() -> MandatorySectionSpec:
    return MandatorySectionSpec(
        name="Limitations",
        section_patterns=[
            r"(?:^|\n)\s*(?:\\(?:sub)*section\*?\s*\{|#{1,3}\s*|\d+\.?\s*)?Limitations\b",
        ],
        required=True,
        exempt_from_main_limit=True,
        must_appear_after="CONCLUSION",
        must_appear_before="REFERENCES",
        min_words=25,
        rule_strength="HARD",
        notes="ACL/EMNLP require a dedicated Limitations section after Conclusion and before References; cannot smuggle new experiments/figures.",
    )


VENUE_POLICIES: dict[str, VenuePolicy] = {
    "icml_2026_initial": VenuePolicy(
        policy_id="icml_2026_initial",
        venue="ICML",
        year=2026,
        track="main",
        article_type="full",
        submission_phase="initial",
        layout="two_column",
        template_id="icml2026",
        requires_line_numbers=True,
        style_package_patterns=[r"\\usepackage(?:\[[^\]]*\])?\{icml202[67]\}"],
        main_page_limit=8,
        maximum_pdf_bytes=50 * 1024 * 1024,
        required_sections=[_impact_statement_spec()],
        section_order_constraints=["MAIN < MANDATORY_STATEMENT(Impact Statement) < REFERENCES <= APPENDIX"],
        supplement_delivery="combined_pdf",
        reviewers_obligated_to_read_appendix=False,
        double_blind_required=True,
        anonymity_rules=["anonymous_authors", "no_identifying_urls", "no_pdf_author_metadata", "third_person_self_citations"],
        official_sources=[
            "https://icml.cc/Conferences/2026/CallForPapers",
            "https://icml.cc/Conferences/2026/AuthorInstructions",
        ],
        rule_strength="HARD",
        notes="ICML 2026 initial submission: strict 8-page main body, mandatory exempt Impact Statement before References, unlimited References & Appendix in one combined PDF (<=50 MB).",
    ),
    "icml_2026_camera_ready": VenuePolicy(
        policy_id="icml_2026_camera_ready",
        venue="ICML",
        year=2026,
        track="main",
        article_type="full",
        submission_phase="camera_ready",
        layout="two_column",
        template_id="icml2026",
        main_page_limit=9,
        maximum_pdf_bytes=20 * 1024 * 1024,
        required_sections=[_impact_statement_spec()],
        section_order_constraints=["MAIN < MANDATORY_STATEMENT(Impact Statement) < REFERENCES <= APPENDIX"],
        supplement_delivery="combined_pdf",
        reviewers_obligated_to_read_appendix=False,
        double_blind_required=False,
        official_sources=["https://icml.cc/Conferences/2026/AuthorInstructions"],
        rule_strength="HARD",
    ),
    "icml_2027_initial": VenuePolicy(
        policy_id="icml_2027_initial",
        venue="ICML",
        year=2027,
        track="main",
        article_type="full",
        submission_phase="initial",
        layout="two_column",
        template_id="icml2027",
        requires_line_numbers=True,
        style_package_patterns=[r"\\usepackage(?:\[[^\]]*\])?\{icml2027\}"],
        main_page_limit=8,
        maximum_pdf_bytes=50 * 1024 * 1024,
        required_sections=[
            _impact_statement_spec(),
            _ai_disclosure_spec(
                "AI Disclosure Statement",
                "ICML 2027 requires a dedicated exempt AI Disclosure Statement.",
            ),
        ],
        section_order_constraints=["MAIN < MANDATORY_STATEMENT < REFERENCES <= APPENDIX"],
        supplement_delivery="combined_pdf",
        reviewers_obligated_to_read_appendix=False,
        double_blind_required=True,
        anonymity_rules=["anonymous_authors", "no_identifying_urls", "no_pdf_author_metadata"],
        ai_disclosure_required=True,
        ai_disclosure_notes="Mandatory exempt AI Disclosure Statement required by ICML 2027 Author Instructions.",
        official_sources=["https://icml.cc/Conferences/2027/AuthorInstructions"],
        rule_strength="HARD",
    ),
    "icml_2027_camera_ready": VenuePolicy(
        policy_id="icml_2027_camera_ready",
        venue="ICML",
        year=2027,
        track="main",
        article_type="full",
        submission_phase="camera_ready",
        layout="two_column",
        template_id="icml2027",
        main_page_limit=9,
        maximum_pdf_bytes=20 * 1024 * 1024,
        required_sections=[
            _impact_statement_spec(),
            _ai_disclosure_spec("AI Disclosure Statement", "ICML 2027 mandatory exempt AI Disclosure Statement."),
        ],
        supplement_delivery="combined_pdf",
        double_blind_required=False,
        ai_disclosure_required=True,
        official_sources=["https://icml.cc/Conferences/2027/AuthorInstructions"],
        rule_strength="HARD",
    ),
    "colt_2027_initial": VenuePolicy(
        policy_id="colt_2027_initial",
        venue="COLT",
        year=2027,
        track="main",
        article_type="full",
        submission_phase="initial",
        layout="single_column",
        template_id="pmlr_colt_pending",
        requires_line_numbers=False,
        style_package_patterns=[],
        main_page_limit=12,
        optional_sections=[
            MandatorySectionSpec(
                name="AI usage",
                section_patterns=[
                    r"(?:^|\n)\s*(?:\\(?:sub)*section\*?\s*\{|#{1,3}\s*|\d+\.?\s*)?(?:AI\s+(?:usage|use|disclosure)(?:\s+statement)?|LLM\s+(?:usage|use)(?:\s+statement)?|Ethics(?:\s+and\s+AI)?\s+Statement)\b",
                ],
                required=False,
                exempt_from_main_limit=True,
                min_words=10,
                rule_strength="CONDITIONAL",
                notes="COLT 2027 CFP requires disclosing ANY LLM/AI usage (including writing support), specifying models and prompting approach; recommended unnumbered section \\section*{AI usage} (exempt from 12p main limit).",
            )
        ],
        exempt_regions=["MANDATORY_STATEMENT", "REFERENCES", "APPENDIX"],
        supplement_delivery="combined_pdf",
        reviewers_obligated_to_read_appendix=False,
        double_blind_required=True,
        anonymity_rules=["anonymous_authors", "no_identifying_urls", "no_pdf_author_metadata", "third_person_self_citations"],
        ai_disclosure_required=False,
        ai_disclosure_notes="Conditional: must disclose ANY LLM/AI usage (including writing support), specifying model(s) and prompting approach per COLT 2027 CFP; recommended unnumbered \\section*{AI usage} (exempt from 12-page main limit).",
        official_sources=["https://learningtheory.org/colt2027/cfp.html"],
        rule_strength="HARD",
        notes="COLT 2027 (PMLR single-column; exact 2027 style package pending publication, do not hard-block on unannounced package name): strict 12-page main body; References, conditional Ethics/AI statements, and Appendices exempt in a single combined PDF; all substantiating proofs must be inside the single PDF; double-anonymous review.",
    ),
    "neurips_2026_initial": VenuePolicy(
        policy_id="neurips_2026_initial",
        venue="NeurIPS",
        year=2026,
        track="main",
        article_type="full",
        submission_phase="initial",
        layout="single_column",
        template_id="neurips_2026",
        requires_line_numbers=True,
        style_package_patterns=[r"\\usepackage(?:\[[^\]]*\])?\{neurips_202[56]\}"],
        main_page_limit=9,
        required_sections=[_neurips_checklist_spec()],
        supplement_delivery="combined_pdf",
        reviewers_obligated_to_read_appendix=False,
        double_blind_required=True,
        anonymity_rules=["anonymous_authors", "no_identifying_urls", "no_pdf_author_metadata"],
        official_sources=["https://neurips.cc/Conferences/2026/MainTrackHandbook"],
        rule_strength="HARD",
        notes="NeurIPS 2026 main track: 9p initial (10p camera-ready); figures/tables count; References, technical appendix, and required Paper Checklist exempt in combined PDF.",
    ),
    "neurips_2026_camera_ready": VenuePolicy(
        policy_id="neurips_2026_camera_ready",
        venue="NeurIPS",
        year=2026,
        track="main",
        article_type="full",
        submission_phase="camera_ready",
        layout="single_column",
        template_id="neurips_2026",
        main_page_limit=10,
        required_sections=[_neurips_checklist_spec()],
        supplement_delivery="combined_pdf",
        double_blind_required=False,
        official_sources=["https://neurips.cc/Conferences/2026/MainTrackHandbook"],
        rule_strength="HARD",
    ),
    "iclr_2026_initial": VenuePolicy(
        policy_id="iclr_2026_initial",
        venue="ICLR",
        year=2026,
        track="main",
        article_type="full",
        submission_phase="initial",
        layout="single_column",
        template_id="iclr2026_conference",
        requires_line_numbers=True,
        style_package_patterns=[r"\\usepackage(?:\[[^\]]*\])?\{iclr202[67]_conference\}"],
        main_page_limit=9,
        optional_sections=[
            MandatorySectionSpec(
                name="Ethics Statement",
                section_patterns=[r"(?:^|\n)\s*(?:\\(?:sub)*section\*?\s*\{|#{1,3}\s*)?Ethics\s+Statement\b"],
                required=False,
                exempt_from_main_limit=True,
                max_pages=1.0,
                rule_strength="RECOMMENDED",
            ),
            MandatorySectionSpec(
                name="Reproducibility Statement",
                section_patterns=[r"(?:^|\n)\s*(?:\\(?:sub)*section\*?\s*\{|#{1,3}\s*)?Reproducibility\s+Statement\b"],
                required=False,
                exempt_from_main_limit=True,
                rule_strength="RECOMMENDED",
            ),
        ],
        supplement_delivery="combined_pdf",
        reviewers_obligated_to_read_appendix=False,
        double_blind_required=True,
        anonymity_rules=["anonymous_authors", "no_identifying_urls", "no_pdf_author_metadata"],
        ai_disclosure_required=False,
        ai_disclosure_notes="Disclose substantial LLM use if applicable per ICLR 2026 Author Guide.",
        official_sources=["https://iclr.cc/Conferences/2026/AuthorGuide"],
        rule_strength="HARD",
    ),
    "iclr_2026_camera_ready": VenuePolicy(
        policy_id="iclr_2026_camera_ready",
        venue="ICLR",
        year=2026,
        track="main",
        article_type="full",
        submission_phase="camera_ready",
        layout="single_column",
        template_id="iclr2026_conference",
        main_page_limit=10,
        supplement_delivery="combined_pdf",
        double_blind_required=False,
        official_sources=["https://iclr.cc/Conferences/2026/AuthorGuide"],
        rule_strength="HARD",
    ),
    "iclr_2027_initial": VenuePolicy(
        policy_id="iclr_2027_initial",
        venue="ICLR",
        year=2027,
        track="main",
        article_type="full",
        submission_phase="initial",
        layout="single_column",
        template_id="iclr2027_conference",
        requires_line_numbers=True,
        style_package_patterns=[r"\\usepackage(?:\[[^\]]*\])?\{iclr2027_conference\}"],
        main_page_limit=9,
        required_sections=[
            _ai_disclosure_spec("AI Use Statement", "ICLR 2027 requires an explicit AI Use Statement."),
        ],
        optional_sections=[
            MandatorySectionSpec(
                name="Ethics Statement",
                section_patterns=[r"(?:^|\n)\s*(?:\\(?:sub)*section\*?\s*\{|#{1,3}\s*)?Ethics\s+Statement\b"],
                required=False,
                exempt_from_main_limit=True,
                max_pages=1.0,
                rule_strength="RECOMMENDED",
            ),
            MandatorySectionSpec(
                name="Reproducibility Statement",
                section_patterns=[r"(?:^|\n)\s*(?:\\(?:sub)*section\*?\s*\{|#{1,3}\s*)?Reproducibility\s+Statement\b"],
                required=False,
                exempt_from_main_limit=True,
                rule_strength="RECOMMENDED",
            ),
        ],
        supplement_delivery="combined_pdf",
        reviewers_obligated_to_read_appendix=False,
        double_blind_required=True,
        ai_disclosure_required=True,
        official_sources=["https://iclr.cc/Conferences/2027/AuthorGuidelines"],
        rule_strength="HARD",
    ),
    "cvpr_2026_initial": VenuePolicy(
        policy_id="cvpr_2026_initial",
        venue="CVPR",
        year=2026,
        track="main",
        article_type="full",
        submission_phase="initial",
        layout="two_column",
        template_id="cvpr2026",
        requires_line_numbers=True,
        style_package_patterns=[r"\\usepackage(?:\[[^\]]*\])?\{cvpr\}"],
        main_page_limit=8,
        exempt_regions=["REFERENCES"],
        supplement_delivery="separate_zip_or_pdf",
        reviewers_obligated_to_read_appendix=False,
        double_blind_required=True,
        anonymity_rules=["anonymous_authors", "no_identifying_urls", "no_pdf_author_metadata"],
        official_sources=[
            "https://cvpr.thecvf.com/Conferences/2026/AuthorGuidelines",
            "https://cvpr.thecvf.com/Conferences/2026/ComputeReportingClarification",
        ],
        rule_strength="HARD",
        notes="CVPR 2026: 8p main body; extra pages may contain ONLY cited references; supplementary material must be submitted separately.",
    ),
    "cvpr_2027_initial": VenuePolicy(
        policy_id="cvpr_2027_initial",
        venue="CVPR",
        year=2027,
        track="main",
        article_type="full",
        submission_phase="initial",
        layout="two_column",
        template_id="cvpr2027",
        requires_line_numbers=True,
        style_package_patterns=[r"\\usepackage(?:\[[^\]]*\])?\{cvpr\}"],
        main_page_limit=8,
        exempt_regions=["MANDATORY_STATEMENT", "REFERENCES"],
        required_sections=[
            _ai_disclosure_spec(
                "LLM Usage Statement",
                "CVPR 2027 requires an explicit LLM Usage Statement even when no LLM was used (exempt alongside References).",
            ),
        ],
        supplement_delivery="separate_zip_or_pdf",
        reviewers_obligated_to_read_appendix=False,
        double_blind_required=True,
        ai_disclosure_required=True,
        official_sources=["https://cvpr.thecvf.com/Conferences/2027/AuthorGuidelines"],
        rule_strength="HARD",
    ),
    "iccv_2025_initial": VenuePolicy(
        policy_id="iccv_2025_initial",
        venue="ICCV",
        year=2025,
        track="main",
        article_type="full",
        submission_phase="initial",
        layout="two_column",
        template_id="iccv2025",
        requires_line_numbers=True,
        style_package_patterns=[r"\\usepackage(?:\[[^\]]*\])?\{(?:iccv|cvpr)\}"],
        main_page_limit=8,
        exempt_regions=["REFERENCES"],
        supplement_delivery="separate_zip_or_pdf",
        reviewers_obligated_to_read_appendix=False,
        double_blind_required=True,
        official_sources=["https://iccv.thecvf.com/Conferences/2025/SubmissionCheckList"],
        rule_strength="HARD",
        notes="ICCV 2025: 8p main body; appendix/supplement must be submitted separately and NOT appended to the main PDF.",
    ),
    "acl_2026_long_initial": VenuePolicy(
        policy_id="acl_2026_long_initial",
        venue="ACL",
        year=2026,
        track="main",
        article_type="long",
        submission_phase="initial",
        layout="two_column",
        template_id="acl_latex",
        requires_line_numbers=True,
        style_package_patterns=[r"\\usepackage(?:\[[^\]]*\])?\{(?:acl|emnlp)\}"],
        main_page_limit=8,
        required_sections=[_acl_limitations_spec()],
        section_order_constraints=["CONCLUSION < MANDATORY_STATEMENT(Limitations) < REFERENCES <= APPENDIX"],
        supplement_delivery="combined_pdf",
        double_blind_required=True,
        external_form_requirements=["ARR Responsible NLP Research Checklist (submission form only; do not inject into PDF)"],
        official_sources=[
            "https://2026.aclweb.org/calls/main_conference_papers/",
            "https://acl-org.github.io/ACLPUB/formatting.html",
            "https://aclrollingreview.org/responsibleNLPresearch/",
        ],
        rule_strength="HARD",
    ),
    "acl_2026_short_initial": VenuePolicy(
        policy_id="acl_2026_short_initial",
        venue="ACL",
        year=2026,
        track="main",
        article_type="short",
        submission_phase="initial",
        layout="two_column",
        template_id="acl_latex",
        requires_line_numbers=True,
        style_package_patterns=[r"\\usepackage(?:\[[^\]]*\])?\{(?:acl|emnlp)\}"],
        main_page_limit=4,
        required_sections=[_acl_limitations_spec()],
        section_order_constraints=["CONCLUSION < MANDATORY_STATEMENT(Limitations) < REFERENCES <= APPENDIX"],
        supplement_delivery="combined_pdf",
        double_blind_required=True,
        external_form_requirements=["ARR Responsible NLP Research Checklist (submission form only)"],
        official_sources=["https://2026.aclweb.org/calls/main_conference_papers/"],
        rule_strength="HARD",
    ),
    "emnlp_2026_long_initial": VenuePolicy(
        policy_id="emnlp_2026_long_initial",
        venue="EMNLP",
        year=2026,
        track="main",
        article_type="long",
        submission_phase="initial",
        layout="two_column",
        template_id="acl_latex",
        requires_line_numbers=True,
        style_package_patterns=[r"\\usepackage(?:\[[^\]]*\])?\{(?:acl|emnlp)\}"],
        main_page_limit=8,
        required_sections=[_acl_limitations_spec()],
        section_order_constraints=["CONCLUSION < MANDATORY_STATEMENT(Limitations) < REFERENCES <= APPENDIX"],
        supplement_delivery="combined_pdf",
        double_blind_required=True,
        external_form_requirements=["ARR Responsible NLP Research Checklist (submission form only)"],
        official_sources=["https://2026.emnlp.org/calls/main_conference_papers/"],
        rule_strength="HARD",
    ),
    "nature_article": VenuePolicy(
        policy_id="nature_article",
        venue="Nature",
        year=2026,
        track="journal",
        article_type="article",
        submission_phase="initial",
        layout="journal_custom",
        main_word_limit=4300,
        display_item_limit=6,
        extended_data_limit=10,
        exempt_regions=["METHODS", "REFERENCES", "EXTENDED_DATA", "SUPPLEMENT", "REPORTING_FORM"],
        supplement_delivery="journal_online_supp",
        double_blind_required=False,
        figure_integrity_rules=[
            "ai_generated_images_restricted_per_nature_portfolio_ai_policy",
            "source_data_required_for_charts",
        ],
        official_sources=[
            "https://www.nature.com/nature/for-authors/formatting-guide",
            "https://www.nature.com/nature-portfolio/editorial-policies/ai",
        ],
        rule_strength="EDITOR_DISCRETION",
        notes="Typical 6 print pages (~2,500w + 4 display items) to 8 print pages (~4,300w + 5-6 display items); Methods typically <=3,000w; Extended Data <=10 items.",
    ),
    "science_research_article": VenuePolicy(
        policy_id="science_research_article",
        venue="Science",
        year=2026,
        track="journal",
        article_type="research_article",
        submission_phase="initial",
        layout="journal_custom",
        main_word_limit=3000,
        display_item_limit=5,
        exempt_regions=["REFERENCES", "SUPPLEMENT", "METHODS"],
        supplement_delivery="journal_online_supp",
        double_blind_required=False,
        figure_integrity_rules=["ai_generated_media_requires_explicit_editorial_permission"],
        official_sources=[
            "https://www.science.org/content/page/science-information-authors",
            "https://spj.science.org/content/page/stm-editorial-policies",
        ],
        rule_strength="CONDITIONAL",
        notes="Standard Research Article <=3,000w + 3-5 display items + ~50 refs; rare online extended article allows 6,000w + 6 display items with editorial approval.",
    ),
    "nature_mi_article": VenuePolicy(
        policy_id="nature_mi_article",
        venue="Nature Machine Intelligence",
        year=2026,
        track="journal",
        article_type="article",
        submission_phase="initial",
        layout="journal_custom",
        main_word_limit=3500,
        abstract_word_limit=150,
        display_item_limit=6,
        extended_data_limit=10,
        exempt_regions=["ABSTRACT", "METHODS", "REFERENCES", "MAIN_CAPTION", "EXTENDED_DATA", "SUPPLEMENT"],
        supplement_delivery="journal_online_supp",
        double_blind_required=False,
        figure_integrity_rules=["nature_portfolio_ai_policy"],
        official_sources=[
            "https://www.nature.com/natmachintell/content",
            "https://www.nature.com/natmachintell/submission-guidelines/aip-and-formatting",
        ],
        rule_strength="HARD",
    ),
    "nature_comms_article": VenuePolicy(
        policy_id="nature_comms_article",
        venue="Nature Communications",
        year=2026,
        track="journal",
        article_type="article",
        submission_phase="initial",
        layout="journal_custom",
        main_word_limit=6000,
        abstract_word_limit=150,
        display_item_limit=10,
        exempt_regions=["ABSTRACT", "METHODS", "REFERENCES", "SUPPLEMENT"],
        supplement_delivery="journal_online_supp",
        double_blind_required=False,
        official_sources=[
            "https://www.nature.com/documents/ncomms-formatting-instructions.pdf#page=6",
            "https://www.nature.com/documents/ncomms-submission-guide.pdf",
        ],
        rule_strength="CONDITIONAL",
        conflict_status="2021 formatting instructions specify 6,000 words while legacy quick-reference sheet states 5,000 words; treat 5,000 as conservative planning target without hard-rejecting initial drafts under 6,000.",
    ),
    "jmlr_article": VenuePolicy(
        policy_id="jmlr_article",
        venue="JMLR",
        year=2026,
        track="journal",
        article_type="article",
        submission_phase="initial",
        layout="single_column",
        total_page_soft_warning=35,
        abstract_word_limit=200,
        counted_regions=[
            "TITLE", "ABSTRACT", "MAIN_PROSE", "MAIN_EQUATION", "MAIN_FIGURE",
            "MAIN_TABLE", "MAIN_CAPTION", "MAIN_FOOTNOTE", "REFERENCES", "APPENDIX",
        ],
        exempt_regions=[],
        supplement_delivery="combined_pdf",
        double_blind_required=False,
        official_sources=["https://jmlr.org/author-info.html"],
        rule_strength="EDITOR_DISCRETION",
        notes="JMLR page count includes appendices; >35p carries reviewer assignment risk, >50p requires justification in cover letter; abstract <=200w.",
    ),
    "annals_of_statistics": VenuePolicy(
        policy_id="annals_of_statistics",
        venue="Annals of Statistics",
        year=2026,
        track="journal",
        article_type="article",
        submission_phase="initial",
        layout="single_column",
        total_page_soft_warning=25,
        supplement_delivery="journal_online_supp",
        double_blind_required=False,
        official_sources=[
            "https://imstat.org/journals-and-publications/annals-of-statistics/annals-of-statistics-manuscript-preparation/",
        ],
        rule_strength="RECOMMENDED",
        notes="Typical target <=25 pages in official IMS LaTeX layout; heavy technical derivations and extended simulations belong in online supplement.",
    ),
    "ieee_tit_initial": VenuePolicy(
        policy_id="ieee_tit_initial",
        venue="IEEE Transactions on Information Theory",
        year=2026,
        track="journal",
        article_type="regular",
        submission_phase="initial",
        layout="single_column",
        total_page_hard_limit=50,
        counted_regions=[
            "TITLE", "ABSTRACT", "MAIN_PROSE", "MAIN_EQUATION", "MAIN_FIGURE",
            "MAIN_TABLE", "MAIN_CAPTION", "MAIN_FOOTNOTE", "REFERENCES", "APPENDIX",
        ],
        exempt_regions=[],
        supplement_delivery="combined_pdf",
        double_blind_required=False,
        official_sources=["https://www.itsoc.org/it-trans/author-info"],
        rule_strength="HARD",
        notes="Effective 2025-05-01: initial single-column submission strictly <=50 pages (exceptions require prior Editor-in-Chief approval).",
    ),
    "ieee_tit_final": VenuePolicy(
        policy_id="ieee_tit_final",
        venue="IEEE Transactions on Information Theory",
        year=2026,
        track="journal",
        article_type="regular",
        submission_phase="camera_ready",
        layout="two_column",
        total_page_hard_limit=25,
        counted_regions=[
            "TITLE", "ABSTRACT", "MAIN_PROSE", "MAIN_EQUATION", "MAIN_FIGURE",
            "MAIN_TABLE", "MAIN_CAPTION", "MAIN_FOOTNOTE", "REFERENCES", "APPENDIX",
        ],
        exempt_regions=[],
        supplement_delivery="combined_pdf",
        double_blind_required=False,
        official_sources=["https://www.itsoc.org/it-trans/author-info"],
        rule_strength="HARD",
        notes="Effective 2025-05-01: final two-column camera-ready strictly <=25 pages.",
    ),
}

# An abbreviation denotes a venue only. It cannot imply a year, type or phase.
_ALIASES = {
    "nips": "NeurIPS",
    "nature mi": "Nature Machine Intelligence",
    "natmachintell": "Nature Machine Intelligence",
    "nature comms": "Nature Communications",
    "ncomms": "Nature Communications",
    "aos": "Annals of Statistics",
    "ieee tit": "IEEE Transactions on Information Theory",
}


def list_venue_policies() -> list[VenuePolicy]:
    return [VENUE_POLICIES[k] for k in sorted(VENUE_POLICIES)]


def resolve_venue_policy(
    venue: str,
    *,
    year: int | None = None,
    phase: SubmissionPhase | None = None,
    article_type: str | None = None,
    track: str | None = None,
) -> VenuePolicy | None:
    """Return the unique policy matching a venue name or ID and all supplied qualifiers."""
    rows = [
        dict(key=key, venue=p.venue, year=p.year, track=p.track,
             article_type=p.article_type, phase=p.submission_phase)
        for key, p in VENUE_POLICIES.items()
    ]
    query = {"year": year, "phase": phase, "article_type": article_type, "track": track}
    key = venue.casefold().strip()
    if key in VENUE_POLICIES:
        query["key"] = key
    else:
        name = _canonical(venue)
        alias, suffix = _split_name(name, set(_ALIASES))
        query["name"] = f"{_ALIASES[alias]} {suffix}" if alias else name
    result = resolve_venue_against_registry(query, rows)
    return VENUE_POLICIES.get(result["key"])


class _Section(NamedTuple):
    heading: str
    body: str
    start: int
    level: int
    has_float: bool = False


class _SectionMatch(NamedTuple):
    words: int
    body: str
    start: int
    has_float: bool


_DIVISION = re.compile(
    r"\\\\|\\(?:(?P<heading>(?:sub)*section|chapter|part)(?![a-zA-Z@])\s*\*?|"
    r"(?P<metadata>author|thanks|title|icmltitle|caption|subcaption|footnote|footnotetext|"
    r"label|phantom|typeout|bibliographystyle)(?![a-zA-Z@])\*?|"
    r"(?:bibliography|printbibliography|appendix)(?![a-zA-Z@])|"
    r"begin\s*\{(?:thebibliography|appendices)\}|end\s*\{document\})"
)
_FLOAT = re.compile(r"\\begin\s*\{(?:figure|table)\*?\}", re.I)
_PLAIN_BOUNDARY = re.compile(
    r"^[ \t]*(?:\d+\.?[ \t]+)?(?:References|Bibliography|Appendix|Appendices|Acknowledgements?)[ \t]*:?[ \t]*\r?$",
    re.I | re.M,
)
_FENCED_EXAMPLE = re.compile(r"(?ms)^[ \t]*(\x60{3,}|~{3,})[^\n]*\n.*?(?:^[ \t]*\1[ \t]*\r?$|\Z)")
_HEADING_STYLE = re.compile(
    r"\\(?:text(?:bf|it|sc|sf|rm|tt|sl|up|normal)|emph|protect|bfseries|itshape|scshape)(?![a-zA-Z@])"
)


def _heading_text(title: str) -> str:
    title = _HEADING_STYLE.sub("", title).replace(r"\ ", " ").replace("~", " ")
    return " ".join(title.replace("{", "").replace("}", "").split())


def _tex_sections(text: str) -> list[_Section]:
    """Index active headings and references, including inline macro expansions."""
    document = latex._DOCUMENT.search(text)
    cursor = document.end() if document else 0
    sections = []
    previous = None
    while match := _DIVISION.search(text, cursor):
        cursor = match.end()
        if match[0] == r"\\":
            continue
        if match["metadata"]:
            # A section command stored in a label, caption or note is no heading.
            if arg := latex._argument(text, cursor):
                cursor = arg[1]
            continue
        heading = match[0]
        level = 0  # Bibliography, appendix and document boundaries close all sections.
        if match["heading"]:
            if not (arg := latex._argument(text, cursor)):
                continue
            title, cursor = arg
            level = {"part": 1, "chapter": 2}.get(match["heading"], 3 + match["heading"].count("sub"))
            # Optional short titles and the long title itself are not prose.
            star = "*" if heading.endswith("*") else ""
            heading = "\\" + match["heading"] + star + "{" + _heading_text(title) + "}"
        if previous is not None:
            name, start, body_start, depth = previous
            sections.append(_Section(name, text[body_start:match.start()], start, depth))
        previous = heading, match.start(), cursor, level
    if previous is not None:
        name, start, body_start, depth = previous
        sections.append(_Section(name, text[body_start:], start, depth))
    return sections


def _markdown_sections(text: str) -> tuple[str, list[_Section] | None]:
    """Use the same ATX/Setext levels, opaque blocks and display items as ingestion."""
    sections = []
    heading = None
    prose = []
    has_float = False

    def finish() -> None:
        if heading is not None:
            name, start, level = heading
            sections.append(_Section(name, "\n".join(prose), start, level, has_float))

    for block in iter_markdown_blocks(text):
        if block.kind == "heading":
            finish()
            heading = ("#" * block.level + " " + block.title, block.start, block.level)
            prose, has_float = [], False
        elif block.kind in {"table", "figure"}:
            has_float = True
        elif block.kind in {"paragraph", "list"}:
            start = block.start
            # Some manuscripts switch to unmarked back matter after Markdown sections.
            if heading is not None:
                for marker in _PLAIN_BOUNDARY.finditer(text, start, block.end):
                    prose.append(text[start:marker.start()])
                    finish()
                    heading = (marker[0].strip(), marker.start(), 0)
                    prose, has_float = [], False
                    start = marker.end()
            prose.append(text[start:block.end])
    if heading is None:
        # Preserve the plain-text/PDF heading fallback, excluding code and metadata.
        return "\n".join(prose), None
    finish()
    return text, sections


def _subtree_has_float(sections: list[_Section], index: int) -> bool:
    """Content restrictions extend to every child, stopping at a sibling or ancestor."""
    for i in range(index, len(sections)):
        section = sections[i]
        if i > index and section.level <= sections[index].level:
            break
        if section.has_float or _FLOAT.search(section.body):
            return True
    return False


def _extract_section_body(
    text: str, pattern: str, sections: list[_Section] | None,
) -> _SectionMatch | None:
    """A statement must have its own prose, even when restrictions cover its subtree."""
    if sections is not None:
        for i, section in enumerate(sections):
            if re.search(pattern, section.heading, re.I):
                body = section.body.strip()
                words = count_tex_prose_words(body) if section.heading.startswith("\\") else _plain_words(body)
                return _SectionMatch(words, body, section.start, _subtree_has_float(sections, i))
        return None

    m = re.search(pattern, text, re.I)
    if not m:
        return None
    start = m.end()
    tail = text[start:]
    next_heading = re.search(
        r"\n\s*(?:\\(?:sub)*section\*?\s*\{|\\bibliography\b|\\appendix\b|"
        r"\\begin\s*\{thebibliography\}|\\end\s*\{document\}|#{1,3}\s+\S|"
        r"(?:\d+\.?\s+)?(?:References|Bibliography|Appendix|Appendices|Acknowledgements?)\b)",
        tail,
        re.I,
    )
    body = (tail[: next_heading.start()] if next_heading else tail).strip()
    return _SectionMatch(_plain_words(body), body, m.start(), bool(_FLOAT.search(body)))


def _plain_words(body: str) -> int:
    # Strip LaTeX commands & comments for honest word counting
    no_comments = re.sub(r"(?<!\\)%[^\n]*", " ", body)
    plain = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?(?:\{[^{}]*\})?", " ", no_comments)
    plain = re.sub(r"[{}~]", " ", plain)
    words = re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*", plain)
    return len(words)


@lru_cache(maxsize=1)
def _load_appendix_budget_stats() -> dict[str, Any]:
    path = Path(__file__).resolve().parents[1] / "corpus" / "data" / "appendix_budget_stats_v11.json"
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _venue_to_family(venue: str) -> str:
    v = (venue or "").lower()
    if "icml" in v:
        return "ICML"
    if "neurips" in v or "nips" in v:
        return "NeurIPS"
    if "iclr" in v:
        return "ICLR"
    if "cvpr" in v or "iccv" in v or "eccv" in v:
        return "CVPR_ICCV"
    if "acl" in v or "emnlp" in v or "naacl" in v:
        return "ACL_EMNLP"
    if "nature" in v or "science" in v:
        return "Nature_Science"
    if any(k in v for k in ("jmlr", "annals", "ieee", "tit", "theory")):
        return "Theory_Journal"
    return "Other_AI"


def resolve_appendix_budget_ceiling(
    venue: str,
    track: str = "theory",
    *,
    min_cell_n: int = 5,
) -> AppendixBudgetGuidance:
    """Resolve empirical venue-stratified appendix ceiling via fallback chain: venue×track -> venue -> track -> overall."""
    vf = _venue_to_family(venue)
    stats = _load_appendix_budget_stats()
    if not stats:
        return AppendixBudgetGuidance(
            venue_family=vf,
            track=track,
            matched_bucket="unavailable",
            fallback_level="unavailable",
            low_sample_exploratory=True,
        )

    candidates: list[tuple[str, str, dict[str, Any] | None]] = [
        ("venue_and_track", f"{vf}__{track}", stats.get("by_venue_and_track", {}).get(f"{vf}__{track}")),
        ("venue_family", vf, stats.get("by_venue_family", {}).get(vf)),
        ("track", track, stats.get("by_track", {}).get(track)),
        ("overall_classics", "overall_classics", stats.get("overall_classics")),
    ]
    chosen = None
    for level, bucket_name, bucket in candidates:
        if isinstance(bucket, dict) and int(bucket.get("with_appendix_n", 0)) >= min_cell_n:
            chosen = (level, bucket_name, bucket)
            break
    if chosen is None:
        for level, bucket_name, bucket in candidates:
            if isinstance(bucket, dict) and int(bucket.get("with_appendix_n", 0)) > 0:
                chosen = (level, bucket_name, bucket)
                break
    if chosen is None:
        return AppendixBudgetGuidance(
            venue_family=vf,
            track=track,
            matched_bucket="unavailable",
            fallback_level="unavailable",
            low_sample_exploratory=True,
        )
    level, bucket_name, bucket = chosen
    return AppendixBudgetGuidance(
        venue_family=vf,
        track=track,
        matched_bucket=bucket_name,
        fallback_level=level,  # type: ignore[arg-type]
        total_papers_n=int(bucket.get("total_papers_n", 0)),
        with_appendix_n=int(bucket.get("with_appendix_n", 0)),
        appendix_prevalence=float(bucket.get("appendix_prevalence", 0.0)),
        recommended_soft_target_pages=bucket.get("recommended_soft_target_pages"),
        recommended_soft_ceiling_p75=bucket.get("recommended_soft_ceiling_p75"),
        recommended_upper_warning_p90=bucket.get("recommended_upper_warning_p90"),
        low_sample_exploratory=bool(bucket.get("low_sample_exploratory", True)),
    )


def _section_source(source: str | ScopeResult) -> tuple[str, list[_Section] | None]:
    if isinstance(source, str):
        # Hidden TeX commands and fences must not change the detected document format.
        markdown = markdown_without_comments(source)
        if "\\" not in markdown:
            return _markdown_sections(markdown)
        # Fenced examples cannot define macros or open conditionals in the paper.
        text = _FENCED_EXAMPLE.sub("\n", markdown)
        if "\\" not in text:
            return _markdown_sections(markdown)
        text = project_tex(text)
        if not (latex._DOCUMENT.search(text) or _DIVISION.search(text)):
            return _markdown_sections(text)
        if markdown != source:
            # TeX uses percent comments. A literal HTML opener in a TeX comment
            # or verbatim example cannot hide subsequent active TeX commands.
            text = project_tex(_FENCED_EXAMPLE.sub("\n", source))
    else:
        # Project audits already resolved the entrypoint and all active inputs.
        text = source.projection
    return text, _tex_sections(text)


def audit_venue_compliance(
    policy: VenuePolicy | None,
    manuscript_text: str | ScopeResult,
    *,
    pdf_path: Path | None = None,
    has_appendix_in_main_pdf: bool = False,
    appendix_pages: int | None = None,
    paper_track: str = "theory",
    abstract_words: int | None = None,
    main_body_words: int | None = None,
    display_items_count: int | None = None,
    total_pdf_pages: int | None = None,
) -> VenueComplianceReport:
    """Audit mandatory venue statements, ordering, PDF size, delivery format, and journal limits."""
    if policy is None:
        return VenueComplianceReport(
            policy_id="unknown",
            venue="unknown",
            year=0,
            submission_phase="initial",
            status="UNKNOWN",
            findings=[
                ComplianceFinding(
                    code="VENUE_POLICY_UNVERIFIED",
                    severity="BLOCK",
                    rule_strength="UNRESOLVED",
                    message="Target venue/year/phase has no verified VenuePolicy record; fail-closed.",
                    remediation="Select a verified policy from VenuePolicy registry or supply an explicit policy spec.",
                )
            ],
            rule_strength="UNRESOLVED",
        )

    findings: list[ComplianceFinding] = []
    checked_sections: dict[str, str] = {}
    visible_text, sections = _section_source(manuscript_text)

    def heading_position(pattern: str) -> int:
        if sections is not None:
            return next((s.start for s in sections if re.search(pattern, s.heading, re.I)), -1)
        match = re.search(pattern, visible_text, re.I)
        return match.start() if match else -1

    ref_pos = heading_position(
        r"(?:^|\n)\s*(?:\\bibliography\b|\\begin\s*\{thebibliography\}|\\printbibliography\b|"
        r"(?:\\section\*?\s*\{|#{1,3}\s*|\d+\.?\s*)?(?:References|Bibliography)\b)",
    )

    concl_pos = heading_position(
        r"(?:^|\n)\s*(?:\\section\*?\s*\{|#{1,3}\s*|\d+\.?\s*)?Conclusion(?:s)?\b",
    )

    for spec in policy.required_sections:
        match = None
        for pat in spec.section_patterns:
            if match := _extract_section_body(visible_text, pat, sections):
                break
        if match is None:
            checked_sections[spec.name] = "MISSING"
            findings.append(
                ComplianceFinding(
                    code=f"MISSING_MANDATORY_{re.sub(r'[^A-Z0-9]+', '_', spec.name.upper())}",
                    severity="BLOCK" if spec.rule_strength == "HARD" else "WARN",
                    rule_strength=spec.rule_strength,
                    message=f"Required venue section '{spec.name}' is missing for {policy.policy_id}.",
                    remediation=spec.notes or f"Add a substantive '{spec.name}' section.",
                )
            )
            continue

        wc, body, pos, has_float = match
        forbidden_float = spec.name.casefold() == "limitations" and has_float
        if forbidden_float:
            findings.append(
                ComplianceFinding(
                    code="LIMITATIONS_CONTAINS_FLOATS",
                    severity="BLOCK",
                    rule_strength="HARD",
                    message="ACL/EMNLP Limitations section must not smuggle new figures or tables.",
                    remediation="Move figures/tables back into the counted main body or Appendix.",
                )
            )
        if wc < spec.min_words:
            checked_sections[spec.name] = f"EMPTY_OR_STUB ({wc}w < {spec.min_words}w)"
            findings.append(
                ComplianceFinding(
                    code=f"STUB_MANDATORY_{re.sub(r'[^A-Z0-9]+', '_', spec.name.upper())}",
                    severity="BLOCK",
                    rule_strength=spec.rule_strength,
                    message=f"Required section '{spec.name}' exists as a heading/stub only ({wc} words < minimum {spec.min_words} words).",
                    evidence=body[:160],
                    remediation=f"Provide substantive content (>= {spec.min_words} words) for '{spec.name}'.",
                )
            )
            continue

        # Check ordering constraints
        order_ok = True
        if spec.must_appear_before == "REFERENCES" and ref_pos >= 0 and pos > ref_pos:
            order_ok = False
            findings.append(
                ComplianceFinding(
                    code="MANDATORY_SECTION_AFTER_REFERENCES",
                    severity="BLOCK",
                    rule_strength=spec.rule_strength,
                    message=f"'{spec.name}' appears after References, violating {policy.policy_id} ordering rules.",
                    remediation=f"Place '{spec.name}' before References.",
                )
            )
        if spec.must_appear_after == "CONCLUSION" and concl_pos >= 0 and pos < concl_pos:
            order_ok = False
            findings.append(
                ComplianceFinding(
                    code="MANDATORY_SECTION_BEFORE_CONCLUSION",
                    severity="WARN",
                    rule_strength=spec.rule_strength,
                    message=f"'{spec.name}' appears before Conclusion.",
                    remediation=f"Place '{spec.name}' after Conclusion and before References.",
                )
            )
        checked_sections[spec.name] = "PASS" if order_ok else "ORDER_VIOLATION"
        if forbidden_float:
            checked_sections[spec.name] = "CONTAINS_FLOATS"

    # Separate supplement enforcement (CVPR / ICCV)
    if policy.supplement_delivery == "separate_zip_or_pdf" and has_appendix_in_main_pdf:
        findings.append(
            ComplianceFinding(
                code="APPENDIX_IN_MAIN_PDF_FORBIDDEN",
                severity="BLOCK",
                rule_strength="HARD",
                message=f"{policy.policy_id} requires supplementary/appendix material to be submitted separately, not appended to the main PDF.",
                remediation="Split appendix into a separate supplementary PDF/archive before submission.",
            )
        )

    # PDF file size cap
    if pdf_path is not None and pdf_path.is_file() and policy.maximum_pdf_bytes is not None:
        size_b = pdf_path.stat().st_size
        if size_b > policy.maximum_pdf_bytes:
            findings.append(
                ComplianceFinding(
                    code="PDF_FILE_SIZE_EXCEEDED",
                    severity="BLOCK",
                    rule_strength="HARD",
                    message=f"PDF size {size_b / (1024*1024):.2f} MB exceeds {policy.maximum_pdf_bytes / (1024*1024):.0f} MB limit for {policy.policy_id}.",
                    remediation="Optimize embedded raster assets or switch to vector graphics.",
                )
            )

    # Word / display / total-page checks for journals
    if policy.abstract_word_limit is not None and abstract_words is not None and abstract_words > policy.abstract_word_limit:
        findings.append(
            ComplianceFinding(
                code="ABSTRACT_WORD_LIMIT_EXCEEDED",
                severity="BLOCK" if policy.rule_strength == "HARD" else "WARN",
                rule_strength=policy.rule_strength,
                message=f"Abstract ({abstract_words}w) exceeds {policy.abstract_word_limit}w limit for {policy.policy_id}.",
            )
        )
    if policy.main_word_limit is not None and main_body_words is not None and main_body_words > policy.main_word_limit:
        findings.append(
            ComplianceFinding(
                code="MAIN_WORD_LIMIT_EXCEEDED",
                severity="BLOCK" if policy.rule_strength == "HARD" else "WARN",
                rule_strength=policy.rule_strength,
                message=f"Main body ({main_body_words}w) exceeds {policy.main_word_limit}w limit for {policy.policy_id}.",
            )
        )
    if policy.display_item_limit is not None and display_items_count is not None and display_items_count > policy.display_item_limit:
        findings.append(
            ComplianceFinding(
                code="DISPLAY_ITEM_LIMIT_EXCEEDED",
                severity="BLOCK" if policy.rule_strength == "HARD" else "WARN",
                rule_strength=policy.rule_strength,
                message=f"Main display items ({display_items_count}) exceed {policy.display_item_limit} limit for {policy.policy_id}.",
            )
        )
    if policy.total_page_hard_limit is not None and total_pdf_pages is not None and total_pdf_pages > policy.total_page_hard_limit:
        findings.append(
            ComplianceFinding(
                code="TOTAL_PAGE_HARD_LIMIT_EXCEEDED",
                severity="BLOCK",
                rule_strength="HARD",
                message=f"Total pages ({total_pdf_pages}) exceed {policy.total_page_hard_limit}p hard limit for {policy.policy_id}.",
            )
        )
    elif policy.total_page_soft_warning is not None and total_pdf_pages is not None and total_pdf_pages > policy.total_page_soft_warning:
        findings.append(
            ComplianceFinding(
                code="TOTAL_PAGE_SOFT_LIMIT_EXCEEDED",
                severity="WARN",
                rule_strength=policy.rule_strength,
                message=f"Total pages ({total_pdf_pages}) exceed {policy.total_page_soft_warning}p guidance for {policy.policy_id}.",
            )
        )

    appendix_guidance = resolve_appendix_budget_ceiling(policy.venue, track=paper_track)
    if (
        appendix_pages is not None
        and appendix_pages > 0
        and appendix_guidance.recommended_upper_warning_p90 is not None
        and appendix_pages > appendix_guidance.recommended_upper_warning_p90
    ):
        findings.append(
            ComplianceFinding(
                code="APPENDIX_EXCEEDS_EMPIRICAL_VENUE_P90",
                severity="WARN",
                rule_strength="RECOMMENDED",
                message=(
                    f"Appendix length ({appendix_pages}p) exceeds empirical p90 "
                    f"({appendix_guidance.recommended_upper_warning_p90}p, bucket={appendix_guidance.matched_bucket}, "
                    f"n={appendix_guidance.with_appendix_n}) for {policy.venue}. "
                    "Consider deduplicating repetitive tables/derivations without deleting required proofs."
                ),
            )
        )

    status: Any = "FAIL" if any(f.severity == "BLOCK" for f in findings) else "PASS"
    return VenueComplianceReport(
        policy_id=policy.policy_id,
        venue=policy.venue,
        year=policy.year,
        submission_phase=policy.submission_phase,
        status=status,
        findings=findings,
        checked_mandatory_sections=checked_sections,
        appendix_budget_guidance=appendix_guidance,
        official_sources=list(policy.official_sources),
        rule_strength=policy.rule_strength,
        conflict_status=policy.conflict_status,
    )
