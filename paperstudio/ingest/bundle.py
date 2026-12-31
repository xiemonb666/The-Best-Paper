"""Read active TeX inputs from a sealed in-memory project, without compiling it."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path, PurePosixPath

from .tex_metrics import _Metrics


def _safe_path(name: str) -> bool:
    # The export validator also rejects Windows drives, devices and data streams
    # on POSIX. Import lazily because patch application uses ingest.SourceMap.
    from paperstudio.patch.export import validated_source_paths

    try:
        validated_source_paths([(name, name)])
    except ValueError:
        return False
    return True


class _BundleMetrics(_Metrics):
    """Apply portable lookup to the same active stream used by project metrics."""

    def __init__(self, files: dict[str, bytes], portable: bool):
        super().__init__(Path("."), files)
        self.portable = portable
        self.folded = defaultdict(list)
        for path in files:
            self.folded[path.casefold()].append(path)
        self.path_error: dict | None = None

    def _fail(self, status: str, reason: str, ref: str, **facts) -> None:
        # Continue past a missing input so a later unsafe path cannot be hidden.
        if self.path_error is None or status == "BLOCK":
            self.path_error = dict(status=status, reason=reason, at=ref, facts=facts)
        if status == "BLOCK":
            self.finished = True

    def _source(self, path: str) -> tuple[str, bytes]:
        data = self.files[path]
        # SourceWalker charges every visit. Exempt original input bytes, while
        # retaining its protection against repeated includes and macro expansion.
        if path not in self.occurrences:
            self.remaining += len(data)
        return path, data

    def _read(self, name: str, parent: str) -> tuple[str, bytes] | None:
        # PurePosixPath removes ./ but preserves every .. component.
        if not _safe_path(PurePosixPath(name).as_posix()):
            self._fail("BLOCK", "UNSAFE_PATH", name)
            return None
        candidates = list(self._candidates(name, parent))
        for path in candidates:
            if path in self.files:
                return self._source(path)
        for path in candidates:
            matches = self.folded.get(path.casefold())
            if not matches:
                continue
            if len(matches) != 1:
                self._fail("BLOCK", "AMBIGUOUS_PATH", name)
            elif self.portable:
                self._fail("HOLD", "CASE_MISMATCH", name, unique_candidate=matches[0])
            else:
                return self._source(matches[0])
            return None
        self._fail("HOLD", "MISSING_TARGET", name)
        return None


def open_tex_bundle(entry: str, files: dict[str, str], portable: bool = True) -> dict:
    """Measure active main and appendix prose and displays in a relative file map.

    An exact spelling wins. With portable=False a unique case-folded fallback
    is also allowed. Every occurrence contributes to counts, but the inventory
    lists each visited file once. Incomplete parses never return partial counts.
    """
    sources = {}
    for path, text in files.items():
        if not _safe_path(path):
            return dict(status="BLOCK", reason="UNSAFE_PATH", at=path, facts={})
        try:
            sources[path] = text.encode("utf-8")
        except UnicodeEncodeError:
            return dict(status="HOLD", reason="UNREADABLE_INPUT", at=path, facts={})

    walker = _BundleMetrics(sources, portable)
    report = walker.analyze(entry)
    if walker.path_error:
        return walker.path_error
    if report["uncertainties"]:
        issue = report["uncertainties"][0]
        return dict(status="HOLD", reason=issue["code"].upper(), at=issue["file"], facts={})
    main = report["regions"]["main_body"]
    appendix = report["regions"]["appendix"]
    return dict(status="PASS", reason="PARSED", at=entry, facts={
        "main_words": main["prose_words"],
        "main_displays": main["display_environments"],
        "appendix_words": appendix["prose_words"],
        "appendix_displays": appendix["display_environments"],
        "used_files": sorted(walker.occurrences),
    })
