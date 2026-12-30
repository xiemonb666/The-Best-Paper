"""Re-audit the v11 panel and its parallel Soudry journal edition.

Run python scripts/decontaminate_corpus_v12.py --soudry PATH [--cache DIR].
"""

from __future__ import annotations

import argparse
import json
import logging
import random
import re
import statistics
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from hashlib import sha256
from pathlib import Path
from typing import Any

import pymupdf as fitz
import pypdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from paperstudio.forensics import (  # noqa: E402
    SourceManifest,
    audit_pdf_forensics,
    build_source_manifest,
    deduplicate_corpus_pedigrees,
)
from paperstudio.venue.page_budget import measure_compiled_page_budget  # noqa: E402

DATA = ROOT / "paperstudio/corpus/data"
AUDIT = DATA / "corpus_v12_forensic_audit.json"
STATS = DATA / "corpus_v12_deconfounded_stats.json"
Row = dict[str, Any]

INPUTS = {
    "corpus_v11_clean_metrics.json": "6989bc87f6729a894acc06d635aeff5822efadd18474b3ab80f34ae77e344dca",
    "work_editions.json": "dbe92257f5ce4ccde0548d0b5eaf696d29d0fe0e950440bd989e4dfe4a31d64d",
    "control_manifest.json": "5d6475bdd820d9bdb495d35e3d41126125eddef6efe3a929ee92bfc3dea242de",
    "Soudry_JMLR2018_18-188.pdf": "aeed386c47903f48a8d290749768ae64c5e3d3a7050d72de87478700b13ddc0d",
}


def _checked(path: Path, expected: str) -> bytes:
    raw = path.read_bytes()
    if path.suffix == ".json":
        raw = raw.replace(b"\r\n", b"\n")  # Git autocrlf on Windows
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch for {path}, expected {expected}")
    return raw


def _sources(cache: Path, soudry: Path) -> list[Row]:
    def read(path: Path) -> Any:
        return json.loads(_checked(path, INPUTS[path.name]))

    baseline = read(DATA / "corpus_v11_clean_metrics.json")["records"]
    editions = read(DATA / "work_editions.json")["works"]
    controls = read(cache / "control_group_v7/control_manifest.json")
    metadata = {e["pdf_sha256"]: e for w in editions.values() for e in w["editions"]}
    metadata.update({c["pdf_sha256"]: c for c in controls})
    indexed: dict[str, Path] = {}
    for path in sorted(cache.rglob("*.pdf")):
        indexed.setdefault(sha256(path.read_bytes()).hexdigest(), path)

    wanted = {r["pdf_sha256"] for r in baseline}
    if (
        len(wanted) != 179
        or len(baseline) != 179
        or len({r["work_id"] for r in baseline}) != 179
    ):
        raise ValueError("Expected 179 distinct v11 work IDs and PDF hashes")
    if missing := wanted - indexed.keys():
        raise FileNotFoundError(
            f"Missing frozen corpus SHA-256 values: {sorted(missing)}"
        )
    sources = []
    for row in baseline:
        digest = row["pdf_sha256"]
        meta = metadata[digest]
        sources.append(
            dict(
                old=row,
                path=indexed[digest],
                sha=digest,
                url=meta["source_url"],
                extra=False,
            )
        )
    journal_sha = INPUTS["Soudry_JMLR2018_18-188.pdf"]
    _checked(soudry, journal_sha)
    e13 = next(r for r in baseline if r["work_id"] == "E13")
    with fitz.open(soudry) as doc:
        if (
            e13["title_profile"]["title"].casefold()
            not in " ".join(doc[0].get_text().split()).casefold()
        ):
            raise ValueError(
                "The parallel journal edition does not match the title of E13"
            )
    sources.append(dict(old=e13, path=soudry, sha=journal_sha, url="", extra=True))
    return sources


def _forensics(source: Row) -> Row:
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    path, old, url = source["path"], source["old"], source["url"]
    _checked(path, source["sha"])
    arxiv = re.search(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5}(?:v\d+)?)", url)
    stage = "unknown"
    if arxiv or "biorxiv.org/" in url:
        stage = "preprint"
    elif (
        source["extra"]
        or old["edition_source"] in {"journal", "proceedings"}
        or "proceedings." in url
    ):
        stage = "camera_ready"
    manifest = build_source_manifest(
        path,
        official_source_url=url,
        venue=old["venue"],
        edition_stage=stage,
        arxiv_id=arxiv[1] if arxiv else "",
    )
    report = audit_pdf_forensics(path)
    if manifest.sha256 != source["sha"] or report.pdf_sha256 != source["sha"]:
        raise ValueError(f"Source changed during extraction: {path}")
    if (
        not report.physical_pages
        or manifest.physical_page_count != report.physical_pages
    ):
        raise ValueError(f"Inconsistent physical page count: {path}")
    manifest.file_path = path.name
    missing = [f for f in report.font_cmap_findings if not f.has_tounicode_cmap]
    type1 = [f for f in missing if f.font_type == "Type1"]
    return {
        "manifest": manifest.model_dump(),
        "forensic_ranges": {
            k: getattr(report, k + "_page_range")
            for k in ("main", "references", "appendix")
        },
        "engines": [e.model_dump() for e in report.engines],
        "parse_failures": [p.page for p in report.pages if p.state == "PARSE_FAILED"],
        "blank_pages": [p.page for p in report.pages if p.state == "BLANK"],
        "missing_tounicode": [
            f.model_dump() for f in missing if f.is_math_font or f.font_type == "Type1"
        ],
        "type1_missing_tounicode": bool(type1),
        "type1_math_missing_tounicode": any(f.is_math_font for f in type1),
        "type1_operator_missing_tounicode": any(f.is_operator_font for f in type1),
        "math_fonts_without_tounicode": report.math_fonts_without_tounicode,
        "operator_fonts_without_tounicode": report.operator_fonts_without_tounicode,
        "math_text_layer_trusted": report.math_text_layer_trusted,
        "silent_math_erasure_suspected": report.silent_math_erasure_suspected,
        "ghost_xobject_pages": report.ghost_xobject_pages,
        "untrusted_reasons": report.untrusted_reasons,
        "context_signals": {
            str(p.page): p.raw_type1_corruption_signals
            for p in report.pages
            if p.raw_type1_corruption_signals
        },
        "math_fonts": sorted(
            {
                f.font_name.split("+")[-1]
                for f in report.font_cmap_findings
                if f.is_math_font
            }
        ),
    }


def _parallel(fn, items: list[Row], jobs: int) -> list[Row]:
    ordered = [{} for _ in items]
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        futures = {pool.submit(fn, item): i for i, item in enumerate(items)}
        for n, future in enumerate(as_completed(futures), 1):
            ordered[futures[future]] = future.result()
            if n % 10 == 0 or n == len(items):
                print(f"{fn.__name__}: {n}/{len(items)}", flush=True)
    return ordered


# Require an actual encoding entry in the embedded Type 1 font. An ordinary R in
# prose, or a regex hit next to a differential, is not evidence of a misread.
_GLYPHS = {
    "R": "integraltext",
    "Z": "integraldisplay",
    "P": "summationtext",
    "X": "summationdisplay",
}
_WORDS = re.compile(r"[A-Za-z]+(?:[-'][A-Za-z]+)*")


def _encodings(doc, record: Row) -> dict:
    by_font = {}
    for f in record["missing_tounicode"]:
        if f["font_type"] != "Type1" or "CMEX" not in f["font_name"].upper():
            continue
        xref = f["xref"]
        if doc.xref_get_key(xref, "Encoding")[0] != "null":
            continue  # the PDF may override the font program's native encoding
        program = doc.extract_font(xref)[3] or b""
        for char, glyph in _GLYPHS.items():
            pattern = rf"\bdup\s+{ord(char)}\s+/{glyph}\s+put\b".encode()
            if re.search(pattern, program):
                for p in f["pages"]:
                    by_font[p, f["font_name"].split("+")[-1], char] = xref
    return by_font


def _measure(item: Row) -> Row:
    source, forensic = item["source"], item["forensic"]
    path, old = source["path"], source["old"]
    _checked(path, source["sha"])
    budget = measure_compiled_page_budget(path)
    if (
        budget.pdf_sha256 != source["sha"]
        or forensic["manifest"]["sha256"] != source["sha"]
    ):
        raise ValueError(f"Mixed source versions for {path}")
    pages = dict(
        main=budget.counted_pages,
        references=budget.reference_pages,
        appendix=budget.appendix_pages,
        mandatory=budget.mandatory_statement_pages,
    )
    ranges = {k: [v[0], v[-1]] if v else None for k, v in pages.items()}
    body = {
        (r.page, tuple(r.bbox_pt))
        for r in budget.regions
        if r.region_kind in {"ABSTRACT", "MAIN_PROSE"} and r.text_preview
    }
    math_fonts = set(forensic["math_fonts"])
    proofs: dict = defaultdict(Counter)
    words = n_math = n_chars = 0
    matched = set()
    with fitz.open(path) as doc:
        encodings = _encodings(doc, forensic)
        for pno, page in enumerate(doc, 1):
            fonts = defaultdict(set)
            for xref, _, _, name, *_ in page.get_fonts(full=True):
                fonts[name.split("+")[-1]].add(xref)
            # Preserve image block boundaries exactly as the page-budget engine does.
            blocks = page.get_text("dict")["blocks"]
            for block in blocks:
                if block["type"] != 0:
                    continue
                # Match whole blocks once. Coordinate clips can overlap or trim glyphs.
                key = (pno, tuple(round(v, 2) for v in block["bbox"]))
                is_body = key in body and key not in matched
                if is_body:
                    matched.add(key)
                prose = []
                for line in block.get("lines", []):
                    parts = []
                    for span in line["spans"]:
                        font, text = span["font"].split("+")[-1], span["text"]
                        if (
                            encodings
                            and "CMEX" in font.upper()
                            and len(fonts[font]) == 1
                        ):
                            for char in _GLYPHS:
                                ref = encodings.get((pno, font, char))
                                if ref and char in text:
                                    proofs[ref, char][pno] += text.count(char)
                        if is_body:
                            count = len("".join(text.split()))
                            n_chars += count
                            if font in math_fonts:
                                n_math += count
                                parts.append(" ")
                            else:
                                parts.append(text)
                    if is_body:
                        prose.append("".join(parts))
                if prose:
                    words += len(
                        _WORDS.findall(
                            re.sub(r"(?<=[a-z])-\n(?=[a-z])", "", "\n".join(prose))
                        )
                    )
    proven = [
        {
            "xref": xref,
            "ascii": c,
            "glyph": _GLYPHS[c],
            "count": sum(counts.values()),
            "page_counts": dict(sorted(counts.items())),
        }
        for (xref, c), counts in sorted(proofs.items())
    ]
    before = None if source["extra"] else old["visuals"]["main_words_measured"]
    parse_failure = bool(set(forensic["parse_failures"]) & set(pages["main"]))
    usable = bool(
        words
        and matched == body
        and not parse_failure
        and forensic["manifest"]["integrity_passed"]
    )
    trusted = bool(
        forensic["math_text_layer_trusted"]
        and not forensic["math_fonts_without_tounicode"]
        and not forensic["untrusted_reasons"]
        and not proven
        and not forensic["parse_failures"]
        and forensic["manifest"]["integrity_passed"]
    )
    year = old["year"]
    bucket = (
        "unknown"
        if year is None
        else "pre_2020"
        if year < 2020
        else "2020_2023"
        if year < 2024
        else "2024_2026"
    )
    return {
        **{
            k: old[k]
            for k in ("work_id", "corpus_role", "venue_family", "track", "year")
        },
        "year_bucket": bucket,
        "title": old["title_profile"]["title"],
        "panel_edition": not source["extra"],
        "pdf_sha256": source["sha"],
        **forensic,
        "page_ranges": ranges,
        "pages": pages,
        "mixed_boundary_pages": budget.mixed_boundary_pages,
        "v11_reference_pages": None if source["extra"] else old["reference_pages"],
        "v11_appendix_pages": None if source["extra"] else old["appendix_pages"],
        "proven_operator_misreads": proven,
        "math_cmap_trusted": trusted,
        "unmatched_body_blocks": len(body - matched),
        "usable_denominator": usable,
        "words_before": before,
        "words_after": words if usable else None,
        "word_delta": words - before if usable and before is not None else None,
        "main_math_font_share": round(n_math / n_chars, 6)
        if usable and n_chars
        else None,
    }


SEED, DRAWS = 120031, 2000
STRATA = ("venue_family", "track", "year_bucket")
SUSPENDED = [
    "v9.math_symbols_1k",
    "v11.visuals.main_words_measured",
    "v11.visuals.words_per_main_page",
    "v11.visuals.punctuation_functions_per_1k.colon_unpack",
    "v11.visuals.punctuation_functions_per_1k.semicolon_paired",
    "v11.visuals.punctuation_functions_per_1k.em_dash_clarifier",
    "v11.visuals.punctuation_functions_per_1k.parenthetical_qualifier",
    "v11.visuals.punctuation_functions_per_1k.interrogative_hook",
]


def _quantile(ordered: list[float], p: float) -> float:
    pos = (len(ordered) - 1) * p
    lo = int(pos)
    return ordered[lo] + (pos - lo) * (
        ordered[min(lo + 1, len(ordered) - 1)] - ordered[lo]
    )


def _distribution(values: list, rng: random.Random) -> Row:
    valid = sorted(x for x in values if x is not None)
    n = len(valid)
    result = {
        "n": n,
        "missing_n": len(values) - n,
        "missing_rate": round(1 - n / len(values), 6) if values else None,
    }
    for name, q in (("p25", 0.25), ("median", 0.50), ("p75", 0.75), ("p90", 0.90)):
        result[name] = round(_quantile(valid, q), 6) if valid else None
    result["iqr"] = [result["p25"], result["p75"]] if n else None
    result["median_bootstrap_ci95"] = None
    if n >= 2:
        medians = sorted(
            statistics.median(rng.choices(valid, k=n)) for _ in range(DRAWS)
        )
        result["median_bootstrap_ci95"] = [
            round(_quantile(medians, p), 6) for p in (0.025, 0.975)
        ]
    return result


def _summary(rows: list[Row], rng: random.Random) -> Row:
    n = len(rows)
    untrusted = sum(not r["math_cmap_trusted"] for r in rows)
    return {
        "n": n,
        "untrusted_n": untrusted,
        "untrusted_rate": round(untrusted / n, 6) if n else None,
        "missing_year_n": sum(r["year"] is None for r in rows),
        "missing_year_rate": round(sum(r["year"] is None for r in rows) / n, 6)
        if n
        else None,
        "theory_track_rate": round(sum(r["track"] == "theory" for r in rows) / n, 6)
        if n
        else None,
        "metrics": {
            **{
                k: _distribution([r[k] for r in rows], rng)
                for k in ("words_after", "word_delta", "main_math_font_share")
            },
            **{
                f"{zone}_pages": _distribution(
                    [len(r["pages"][zone]) for r in rows], rng
                )
                for zone in ("main", "references", "appendix")
            },
        },
    }


def _stats(panel: list[Row]) -> Row:
    rng = random.Random(SEED)
    groups = defaultdict(list)
    for r in panel:
        groups[tuple(r[key] for key in STRATA)].append(r)
    trusted = [r for r in panel if r["math_cmap_trusted"]]
    valid = [r for r in panel if r["main_math_font_share"] is not None]
    threshold = (
        _quantile(sorted(r["main_math_font_share"] for r in valid), 0.90)
        if valid
        else None
    )
    top = [r for r in valid if r["main_math_font_share"] >= threshold]
    by_stratum = []
    common = []
    weighted_trusted = []
    for key, group in sorted(groups.items()):
        kept = [r for r in group if r["math_cmap_trusted"]]
        observed = [
            r["main_math_font_share"]
            for r in group
            if r["main_math_font_share"] is not None
        ]
        complete = [
            r["main_math_font_share"]
            for r in kept
            if r["main_math_font_share"] is not None
        ]
        if complete:
            # Compare means under identical venue/track/period weights, excluding
            # strata for which extrapolation would be required.
            common.extend(observed)
            weighted_trusted.append(len(observed) * statistics.mean(complete))
        by_stratum.append(
            {
                **dict(zip(STRATA, key)),
                "full": _summary(group, rng),
                "trusted": _summary(kept, rng),
            }
        )
    return {
        "schema_version": "12.0",
        "unit": "One vote per work family, using the frozen panel edition for paired v11 comparisons.",
        "stratification": STRATA,
        "year_buckets": ["pre_2020", "2020_2023", "2024_2026", "unknown"],
        "uncertainty": {
            "method": "Percentile bootstrap of the median. Resample papers within the reported group, with replacement.",
            "draws": DRAWS,
            "seed": SEED,
            "quantiles": "linear interpolation at (n-1)*p",
            "caution": "Descriptive panel. CI null for n<2. Small cells and selected exemplars limit inference.",
        },
        "full": _summary(panel, rng),
        "trusted": _summary(trusted, rng),
        "sensitivity": {
            "question": "Does filtering on CMap quality preferentially remove mathematically dense papers?",
            "proxy": "Non-space character share of recognized math fonts in body blocks, independent of operator spelling. Font coverage and layout vary by publisher.",
            "alternative_proxy": "Compare theory_track_rate using the original labels, independent of PDF extraction.",
            "top_decile_cutoff_inclusive": round(threshold, 8)
            if threshold is not None
            else None,
            "proxy_available_n": len(valid),
            "top_decile_n": len(top),
            "top_decile_excluded_n": sum(not r["math_cmap_trusted"] for r in top),
            "top_decile_exclusion_rate": round(
                sum(not r["math_cmap_trusted"] for r in top) / len(top), 6
            )
            if top
            else None,
            "excluded": _summary([r for r in panel if not r["math_cmap_trusted"]], rng),
            "common_support": {
                "estimand": "Mean math-font share with the same full-panel stratum weights on strata represented in both groups.",
                "eligible_strata": len(weighted_trusted),
                "eligible_panel_papers": len(common),
                "panel_mean": round(statistics.mean(common), 6) if common else None,
                "standardized_trusted_mean": round(
                    sum(weighted_trusted) / len(common), 6
                )
                if common
                else None,
            },
            "strata_without_trusted_papers": sum(
                s["trusted"]["n"] == 0 for s in by_stratum
            ),
            "interpretation": "Differential retention is descriptive. Empty cells have no overlap and cannot support adjusted comparisons.",
        },
        "strata": by_stratum,
    }


def _audit(rows: list[Row]) -> Row:
    panel = [r for r in rows if r["panel_edition"]]
    (journal,) = [r for r in rows if not r["panel_edition"]]
    (e13,) = [r for r in panel if r["work_id"] == "E13"]
    # The journal PDF has no arXiv ID on its first page. The hash-checked
    # parallel edition and E13 carry the same title and refer to the same work.
    journal["detected_family_id"] = journal["manifest"]["work_family_id"]
    journal["manifest"]["work_family_id"] = e13["manifest"]["work_family_id"]
    pedigrees, duplicates = deduplicate_corpus_pedigrees(
        [SourceManifest.model_validate(r["manifest"]) for r in rows]
    )
    if (
        len(pedigrees) != 179
        or len({r["manifest"]["work_family_id"] for r in panel}) != 179
    ):
        raise ValueError(f"Unresolved work-family collision: {duplicates}")
    alpha = next(r for r in panel if r["work_id"] == "A02")
    for key, (first, last) in dict(
        main=(1, 10), references=(11, 14), appendix=(15, 31)
    ).items():
        if alpha["pages"][key] != list(range(first, last + 1)):
            raise ValueError(f"AlphaEdit {key} regression: {alpha['pages']}")
    paired = [r for r in panel if r["word_delta"] is not None]
    ops = Counter()
    for row in panel:
        for hit in row["proven_operator_misreads"]:
            ops[hit["ascii"]] += hit["count"]
    return {
        "schema_version": "12.0",
        "inputs_sha256": INPUTS,
        "hash_convention": "SHA-256 of PDF bytes and LF-normalized JSON bytes.",
        "versions": {"pymupdf": fitz.VersionBind, "pypdf": pypdf.__version__},
        "counts": {
            "panel_papers": len(panel),
            "audited_pdfs": len(rows),
            "work_families": len(pedigrees),
            "panel_pages": sum(r["manifest"]["physical_page_count"] for r in panel),
            "paired_word_counts_n": len(paired),
            "words_before": sum(r["words_before"] for r in paired),
            "words_after": sum(r["words_after"] for r in paired),
            "word_delta": sum(r["word_delta"] for r in paired),
            "proven_misread_papers": sum(
                bool(r["proven_operator_misreads"]) for r in panel
            ),
            "proven_misread_counts": dict(sorted(ops.items())),
            "ghost_xobject_pages": sum(len(r["ghost_xobject_pages"]) for r in panel),
            "ghost_xobject_papers": sum(bool(r["ghost_xobject_pages"]) for r in panel),
            "appendices_recovered_from_zero": sum(
                bool(r["pages"]["appendix"]) and not r["v11_appendix_pages"]
                for r in panel
            ),
            **{
                k: sum(bool(r[k]) for r in panel)
                for k in (
                    "type1_missing_tounicode",
                    "type1_math_missing_tounicode",
                    "type1_operator_missing_tounicode",
                    "math_cmap_trusted",
                    "silent_math_erasure_suspected",
                )
            },
        },
        "pedigrees": [p.model_dump() for p in pedigrees],
        "duplicate_groups": duplicates,
        "field_policy": {
            "suspended_fields": SUSPENDED,
            "verified_fields": [
                "manifest.sha256",
                "manifest.size_bytes",
                "manifest.physical_page_count",
                "missing_tounicode",
                "proven_operator_misreads",
            ],
            "estimated_fields": [
                "pages",
                "page_ranges",
                "words_after",
                "word_delta",
                "main_math_font_share",
            ],
            "source": "The frozen v11 work ID, title, venue, track and year are catalog labels, not independently verified publication metadata.",
            "panel": "179 distinct input hashes. Parallel JMLR edition paired to E13 by identity. Pedigree primary prefers publication, paired statistics always use the frozen panel PDF. CTRL16/CTRL53 retained and labeled control_excluded.",
            "ranges": "One-based page lists from compiled page regions, including overlaps. Ranges are envelopes only. Methods, acknowledgements and forms need not belong to any listed zone. The independent forensic_ranges and engine appendix counts are diagnostic.",
            "words": "v11 visual denominator vs English word tokens from unique main prose and abstract blocks, joining line-end hyphenations and dropping recognized math-font spans. This also changes zone coverage. Remaining inline math, figure text and split blocks may affect estimates.",
            "math_cmap_trusted": "Require integrity, no missing maps in recognized math fonts, no proven substitutions, parse failures or forensic warnings. Passing these checks cannot certify that every glyph decodes correctly.",
            "operator_evidence": "Observed PyMuPDF ASCII from a uniquely identified unmapped Type 1 CMEX font with a matching embedded glyph encoding and no PDF encoding override. Coverage is conservative. Context-only signals are separate.",
        },
        "records": panel,
        "parallel_edition": journal,
    }


def _write(path: Path, value: Row) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
        encoding="utf8",
        newline="\n",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cache", type=Path, default=ROOT.parent / "_exemplar_cache_scratch"
    )
    parser.add_argument(
        "--soudry", type=Path, required=True, help="Soudry_JMLR2018_18-188.pdf"
    )
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    sources = _sources(args.cache, args.soudry)
    forensic = _parallel(_forensics, sources, args.jobs)
    inputs = [
        dict(source=s, forensic=f) for s, f in zip(sources, forensic, strict=True)
    ]
    audit = _audit(_parallel(_measure, inputs, args.jobs))
    stats = _stats(audit["records"])
    _write(AUDIT, audit)
    stats["audit_sha256"] = sha256(AUDIT.read_bytes()).hexdigest()
    _write(STATS, stats)
    print(json.dumps(audit["counts"], indent=2))


if __name__ == "__main__":
    main()
