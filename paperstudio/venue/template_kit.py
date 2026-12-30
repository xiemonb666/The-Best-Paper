"""Official conference LaTeX style template registry and stager (v11.1)."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from .policy import VenuePolicy
from .registry import resolve_venue_policy

TEMPLATES_ROOT = Path(__file__).resolve().parent / "templates"


@dataclass(frozen=True)
class VenueTemplateKit:
    template_id: str
    venue_family: str
    source_dir: Path
    style_files: tuple[str, ...]
    package_name: str
    requires_line_numbers: bool
    submission_usage_hint: str


_KIT_SPECS: dict[str, tuple[str, str, str, bool, str]] = {
    "icml2027": (
        "ICML",
        "icml2027",
        "icml2027",
        True,
        r"\documentclass{article} + \usepackage{icml2027} (default blind submission mode adds official 000.. line numbers)",
    ),
    "icml2026": (
        "ICML",
        "icml2027",
        "icml2027",
        True,
        r"\documentclass{article} + \usepackage{icml2027} (compatible official ICML template with submission line numbers)",
    ),
    "iclr2027_conference": (
        "ICLR",
        "iclr2027",
        "iclr2027_conference",
        True,
        r"\documentclass{article} + \usepackage{iclr2027_conference} (default blind submission mode adds official line numbers)",
    ),
    "iclr2026_conference": (
        "ICLR",
        "iclr2027",
        "iclr2027_conference",
        True,
        r"\documentclass{article} + \usepackage{iclr2027_conference} (official ICLR conference style)",
    ),
    "neurips_2026": (
        "NeurIPS",
        "neurips/Styles",
        "neurips_2025",
        True,
        r"\documentclass{article} + \usepackage{neurips_2025} (default submission mode adds official line numbers)",
    ),
    "cvpr2026": (
        "CVPR",
        "cvpr",
        "cvpr",
        True,
        r"\documentclass[10pt,twocolumn,letterpaper]{article} + \usepackage[review]{cvpr}",
    ),
    "cvpr2027": (
        "CVPR",
        "cvpr",
        "cvpr",
        True,
        r"\documentclass[10pt,twocolumn,letterpaper]{article} + \usepackage[review]{cvpr}",
    ),
    "acl_latex": (
        "ACL",
        "acl",
        "acl",
        True,
        r"\documentclass[11pt]{article} + \usepackage[review]{acl}",
    ),
    "jmlr2e": (
        "JMLR",
        "jmlr",
        "jmlr2e",
        False,
        r"\documentclass[twoside,11pt]{article} + \usepackage{jmlr2e} (official JMLR style; do not modify jmlr2e.sty)",
    ),
    "jmlr": (
        "JMLR",
        "jmlr",
        "jmlr2e",
        False,
        r"\documentclass[twoside,11pt]{article} + \usepackage{jmlr2e} (official JMLR style)",
    ),
    "jmlr_submission": (
        "JMLR",
        "jmlr",
        "jmlr2e",
        False,
        r"\documentclass[twoside,11pt]{article} + \usepackage{jmlr2e} (official JMLR style)",
    ),
    "jmlr_article": (
        "JMLR",
        "jmlr",
        "jmlr2e",
        False,
        r"\documentclass[twoside,11pt]{article} + \usepackage{jmlr2e} (official JMLR style)",
    ),
}


def resolve_venue_template_kit(policy_or_id: VenuePolicy | str) -> VenueTemplateKit | None:
    """Resolve the bundled official LaTeX template kit for a VenuePolicy or template_id."""
    if isinstance(policy_or_id, VenuePolicy):
        tid = policy_or_id.template_id
        req_ln = policy_or_id.requires_line_numbers
    elif policy_or_id in _KIT_SPECS:
        tid = policy_or_id
        req_ln = _KIT_SPECS[tid][3]
    else:
        resolved = resolve_venue_policy(policy_or_id)
        if resolved is not None and resolved.template_id in _KIT_SPECS:
            tid = resolved.template_id
            req_ln = resolved.requires_line_numbers
        elif resolved is not None and resolved.venue.lower() in _KIT_SPECS:
            tid = resolved.venue.lower()
            req_ln = resolved.requires_line_numbers
        else:
            tid = policy_or_id
            req_ln = True
    spec = _KIT_SPECS.get(tid)
    if spec is None:
        return None
    venue_family, rel_dir, pkg_name, default_ln, hint = spec
    src_dir = TEMPLATES_ROOT / rel_dir
    if not src_dir.is_dir():
        return None
    files = tuple(
        sorted(
            p.name
            for p in src_dir.iterdir()
            if p.is_file() and p.suffix.lower() in {".sty", ".bst", ".cls"}
        )
    )
    if not files:
        return None
    return VenueTemplateKit(
        template_id=tid,
        venue_family=venue_family,
        source_dir=src_dir,
        style_files=files,
        package_name=pkg_name,
        requires_line_numbers=req_ln if isinstance(policy_or_id, VenuePolicy) else default_ln,
        submission_usage_hint=hint,
    )


def stage_venue_template_files(policy_or_id: VenuePolicy | str, dest_dir: str | Path) -> list[Path]:
    """Copy official venue .sty/.bst/.cls files into a LaTeX build directory."""
    kit = resolve_venue_template_kit(policy_or_id)
    if kit is None:
        return []
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    copied: list[Path] = []
    for fname in kit.style_files:
        src = kit.source_dir / fname
        dst = dest / fname
        shutil.copy2(src, dst)
        copied.append(dst)
    return copied
