"""Versioned 2025-2027 conference & journal policy contracts (v11.0)."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from paperstudio.models import Schema

RuleStrength = Literal["HARD", "RECOMMENDED", "EDITOR_DISCRETION", "CONDITIONAL", "UNRESOLVED"]
SubmissionPhase = Literal["initial", "rebuttal", "camera_ready", "preprint"]
SupplementDelivery = Literal["combined_pdf", "separate_zip_or_pdf", "optional_combined", "journal_online_supp"]
LayoutStyle = Literal["single_column", "two_column", "journal_custom"]


class MandatorySectionSpec(Schema):
    name: str
    section_patterns: list[str]
    required: bool = True
    exempt_from_main_limit: bool = True
    must_appear_before: str | None = None
    must_appear_after: str | None = None
    min_words: int = 12
    max_pages: float | None = None
    rule_strength: RuleStrength = "HARD"
    notes: str = ""


class VenuePolicy(Schema):
    """Versioned, source-backed submission policy for a specific venue, year, track, and phase."""

    policy_id: str
    venue: str
    year: int
    track: str = "main"
    article_type: str = "full"
    submission_phase: SubmissionPhase = "initial"
    layout: LayoutStyle = "two_column"
    template_id: str = ""
    template_sha256: str = ""
    requires_line_numbers: bool = False
    style_package_patterns: list[str] = Field(default_factory=list)

    # Space limits (None means not constrained by that unit)
    main_page_limit: int | None = None
    total_page_soft_warning: int | None = None
    total_page_hard_limit: int | None = None
    main_word_limit: int | None = None
    abstract_word_limit: int | None = None
    display_item_limit: int | None = None
    extended_data_limit: int | None = None
    maximum_pdf_bytes: int | None = None

    # Region accounting rules
    counted_regions: list[str] = Field(
        default_factory=lambda: [
            "TITLE", "ABSTRACT", "MAIN_PROSE", "MAIN_EQUATION",
            "MAIN_FIGURE", "MAIN_TABLE", "MAIN_CAPTION", "MAIN_FOOTNOTE",
        ]
    )
    exempt_regions: list[str] = Field(
        default_factory=lambda: ["MANDATORY_STATEMENT", "REFERENCES", "APPENDIX", "ACKNOWLEDGEMENTS"]
    )
    required_sections: list[MandatorySectionSpec] = Field(default_factory=list)
    optional_sections: list[MandatorySectionSpec] = Field(default_factory=list)
    section_order_constraints: list[str] = Field(default_factory=list)

    supplement_delivery: SupplementDelivery = "combined_pdf"
    reviewers_obligated_to_read_appendix: bool = False
    double_blind_required: bool = True
    anonymity_rules: list[str] = Field(default_factory=list)
    ai_disclosure_required: bool = False
    ai_disclosure_notes: str = ""
    figure_integrity_rules: list[str] = Field(default_factory=list)
    external_form_requirements: list[str] = Field(default_factory=list)

    official_sources: list[str] = Field(default_factory=list)
    verified_at: str = "2026-12-30"
    rule_strength: RuleStrength = "HARD"
    conflict_status: str = "none"
    notes: str = ""


class ComplianceFinding(Schema):
    code: str
    severity: Literal["BLOCK", "WARN", "INFO"]
    rule_strength: RuleStrength
    message: str
    location: str = ""
    evidence: str = ""
    remediation: str = ""


class AppendixBudgetGuidance(Schema):
    """Empirical venue-stratified appendix ceiling derived from clean 179-paper corpus stats."""

    venue_family: str
    track: str
    matched_bucket: str
    fallback_level: Literal["venue_and_track", "venue_family", "track", "overall_classics", "unavailable"]
    total_papers_n: int = 0
    with_appendix_n: int = 0
    appendix_prevalence: float = 0.0
    recommended_soft_target_pages: float | None = None
    recommended_soft_ceiling_p75: float | None = None
    recommended_upper_warning_p90: float | None = None
    low_sample_exploratory: bool = True
    caveat: str = (
        "Empirical upper guidance computed from classic papers (never a hard desk-reject rule unless "
        "VenuePolicy sets total_page_hard_limit; never silently delete valid proofs to hit an appendix ceiling)."
    )


class VenueComplianceReport(Schema):
    policy_id: str
    venue: str
    year: int
    submission_phase: SubmissionPhase
    status: Literal["PASS", "FAIL", "UNKNOWN", "NOT_APPLICABLE"]
    findings: list[ComplianceFinding] = Field(default_factory=list)
    checked_mandatory_sections: dict[str, str] = Field(default_factory=dict)
    appendix_budget_guidance: AppendixBudgetGuidance | None = None
    official_sources: list[str] = Field(default_factory=list)
    rule_strength: RuleStrength = "HARD"
    conflict_status: str = "none"

    @property
    def blocking_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "BLOCK")
