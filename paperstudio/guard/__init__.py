"""Offline scientific and whole-manuscript checks."""

from ._merged import validate_merged, validate_structure
from ._science import guard_change

__all__ = ["guard_change", "validate_merged", "validate_structure"]
