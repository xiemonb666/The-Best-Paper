"""Reversible source patching and annotated manuscript previews."""

from .engine import PatchError, PatchResult, apply_patches, apply_reverse
from .preview import render_merged_preview

__all__ = ["PatchError", "PatchResult", "apply_patches", "apply_reverse", "render_merged_preview"]
