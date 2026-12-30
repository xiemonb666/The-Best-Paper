"""Locate bundled Skill and Writing Standard assets cleanly in both source checkouts and installed wheels."""

from __future__ import annotations

from pathlib import Path

_PKG_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _PKG_DIR.parent
_BUNDLED_DIR = _PKG_DIR / "resources"


def get_skill_dir() -> Path:
    """Return the `paper-studio` skill directory (source checkout preferred, wheel resources fallback)."""
    for cand in (_REPO_ROOT / "skill" / "paper-studio", _BUNDLED_DIR / "skill" / "paper-studio"):
        if (cand / "SKILL.md").is_file():
            return cand
    return _BUNDLED_DIR / "skill" / "paper-studio"


def get_handbook_path(filename: str) -> Path | None:
    """Return path to `BEST_PAPER_WRITING_STANDARD.md` or `.zh-CN.md` in checkout or installed wheel."""
    safe = Path(filename).name
    for cand in (_REPO_ROOT / safe, _BUNDLED_DIR / safe):
        if cand.is_file():
            return cand
    return None
