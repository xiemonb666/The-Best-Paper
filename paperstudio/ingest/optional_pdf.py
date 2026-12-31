"""Load only the PDF extras required by the requested operation."""

from types import ModuleType

PDF_INSTALL_HINT = "Install optional PDF support with: pip install 'paperstudio[pdf]'"


class OptionalPDFError(RuntimeError):
    """A required PDF backend is absent or its native library cannot load."""


def require_pymupdf() -> ModuleType:
    try:
        import pymupdf
    except (ImportError, OSError):
        try:
            import fitz as pymupdf  # PyMuPDF before 1.24
        except (ImportError, OSError) as exc:
            raise OptionalPDFError(PDF_INSTALL_HINT) from exc
        # The unrelated package named "fitz" is not a PDF renderer.
        if not callable(getattr(pymupdf, "open", None)):
            raise OptionalPDFError(PDF_INSTALL_HINT)
    return pymupdf


def require_cv2() -> ModuleType:
    try:
        import cv2
    except (ImportError, OSError) as exc:
        raise OptionalPDFError(PDF_INSTALL_HINT) from exc
    return cv2


def require_numpy() -> ModuleType:
    try:
        import numpy
    except (ImportError, OSError) as exc:
        raise OptionalPDFError(PDF_INSTALL_HINT) from exc
    return numpy
