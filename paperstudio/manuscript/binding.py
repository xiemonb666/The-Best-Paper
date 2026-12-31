"""The canonical identity of a measurement, independently of its storage path."""

from collections.abc import Iterable, Mapping
from hashlib import sha256
import json
from pathlib import Path

from paperstudio.models import ProjectState


def bind_digests(files: Iterable[tuple[str, str]]) -> dict[str, str]:
    from paperstudio.editorial.best_paper_audit import benchmark_binding

    # Maintain byte compatibility with the diagnosis and review packet protocol.
    manifest = json.dumps(sorted(files), ensure_ascii=False).encode("utf-8")
    return {**benchmark_binding(), "manuscript_sha256": sha256(manifest).hexdigest()}


def bind_tree(tree: Mapping[str, bytes]) -> dict[str, str]:
    return bind_digests((path, sha256(raw).hexdigest()) for path, raw in tree.items())


def bind_state(state: ProjectState) -> dict[str, str]:
    return bind_digests((f.path, f.sha256) for f in state.files)


def measure_tree(state: ProjectState, tree: dict[str, bytes]) -> dict:
    """Analyze only the selected tree. Never follow a missing input into the host."""
    from paperstudio.ingest.tex_metrics import analyze_tex_tree

    if state.project.format == "latex":
        result = analyze_tex_tree(Path("."), state.project.entrypoint, files=tree)
    else:
        result = {
            "regions": {key: dict.fromkeys(("prose_words", "sections", "display_environments",
                                            "equation_lines", "numbered_equations", "inline_math"))
                        for key in ("main_body", "references", "appendix")},
            "drilldown": [], "status": "REVIEW_REQUIRED", "tokenization": "No TeX source available.",
            "uncertainties": [{"kind": "missing_tex_source", "format": state.project.format}],
        }
    return {**result, "analysis_binding": bind_tree(tree), "page_binding": {
        "status": "REVIEW_REQUIRED", "reason": "no_verified_rendering", "pdf_sha256": None,
        "resolved": 0, "unresolved": len(result["drilldown"]), "page_count": None, "method": None,
    }}
