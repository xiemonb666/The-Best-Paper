"""Measure the hand-curated Paper Studio v4 PDFs, without saving their text.

Run from the repository root with
    python -B -m paperstudio.corpus.compute_stats [--cache PATH] [--check]
The default cache is a sibling of the repository. The ordered block selections
below are annotations for these particular PDF versions, not a general parser.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import sys
import unicodedata
from collections import Counter
from pathlib import Path

import pymupdf

if __package__:
    from .store import ExemplarRecord
else:  # Allow direct invocation from outside the repository root.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from paperstudio.corpus.store import ExemplarRecord

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).resolve().parent / "data"

ORIGINAL = "82a5e160ed8fca782a65333c1bec3800d9065febe9c73c3e51c6ceb9efb27681"
E13_DIGEST = "539924301e767fb324f7c84c925c78f90a3876f31f968744987e0c9a37106e04"
BATCH_MANIFEST = "84c2982ca01380404aed5ed0adb5e338d35d1cccef59062a3a2941df7a51166a"

# Each token is physical_page:zero_based_block[,block...], in reading order.
# PyMuPDF's native stream order often interleaves authors, plots and footnotes.
# Inspect these spans again when changing a PDF version or PyMuPDF release.
SPANS = {
    "E01": ("1:4", "1:23,25"),  # omit display (1), keep its explanatory clause
    "E02": ("1:9", "1:11"),
    "E03": ("1:8,9,10", "1:12"),
    "E04": ("1:7", "1:9"),
    "E05": ("1:8", "1:10"),
    "E06": ("1:3", "1:15"),
    "E07": ("1:5", "1:7 2:1"),
    "E08": ("1:5", "1:7,8"),
    "E09": ("1:4", "1:6,8"),  # skip affiliation between columns
    "E10": ("1:4", "1:6"),
    "E11": ("1:5", "1:7"),
    "E12": ("1:3", "1:5"),
    "E13": ("1:7", "1:9"),
    "E14": ("1:5", "1:7"),
    "E15": ("1:7", "1:9"),
    "E16": ("1:3", "1:5,34"),  # skip figure and footnotes
    "E18": ("1:7,8,10,16,17", "2:1,2,8"),  # restore display-final periods below
    "E20": ("1:5,6", "2:1"),
    "E22": ("1:5", "2:1"),
    "E23": ("1:11", "2:3"),
    "E27": ("1:6", "1:8"),
    "E28": ("1:8", "1:10 2:0"),
    "E30": ("1:7", "1:10"),
    "E31": ("1:4", "1:6"),
    "E34": ("1:5", "1:7"),
    "E36": ("1:5", "1:7"),
    "E38": ("1:6", "2:14"),
    "E39": ("1:3", "1:5"),
    "E40": ("1:5", "1:7"),  # next paragraph starts 'Here,' below display (1)
    "E41": ("1:5", "1:7"),
    "E42": ("1:5", "1:8 2:1"),
    "E44": ("1:5", "1:7"),
    "E47": ("1:5", "1:7"),  # a second indented paragraph shares the block
    "E48": ("1:5", "1:7"),
    "E50": ("1:5", "1:8 2:0"),
}
TWO_COLUMNS = set("E09 E12 E16 E36 E39 E44 E47".split())
GROUPS = {
    "Information Theory & Probability": "E18 E20",
    "Statistics & Causal": "E22 E23",
    "ML Theory & Optimization": "E13 E27 E28 E31",
    "Architectures & Systems": "E01 E03 E04 E05 E06 E11 E16 E30 E36 E40 E44 E47",
    "Generative/Diffusion/Flow": "E02 E14 E15 E34",
    "LLMs & Multimodal & RL & AI4Sci": "E07 E08 E09 E10 E12 E38 E39 E41 E42 E48 E50",
}
# Anchor regressions: compare detected locations with independently inspected
# caption/equation/formal statement pages. None is an explicit non-detection.
# Columns: figure, table, equation, first named formal result or definition.
EXPECTED = {
    "E01": (1, 3, 1, 4), "E02": (2, 6, 3, None), "E03": (2, 7, 18, 5),
    "E04": (3, 10, 2, 4), "E05": (3, 5, 4, None), "E06": (1, 4, 3, None),
    "E07": (2, 9, 3, 5), "E08": (2, 3, 2, None), "E09": (2, 7, None, None),
    "E10": (3, 6, 2, None), "E11": (3, 11, 3, 8), "E12": (1, 4, 2, None),
    "E13": (8, 10, 2, 3), "E14": (2, None, 3, None), "E15": (1, 5, 2, None),
    "E16": (1, 5, 2, None), "E18": (3, None, 4, 5), "E20": (None, None, 4, 6),
    "E22": (2, 22, 3, 4), "E23": (4, 41, 2, 12), "E27": (3, 6, 1, 2),
    "E28": (8, None, 18, 5), "E30": (3, None, 2, 7), "E31": (5, None, 2, 2),
    "E34": (1, 8, 2, 3), "E36": (1, 5, None, None), "E38": (1, 20, None, None),
    "E39": (4, 8, 2, 3), "E40": (4, 5, 1, None), "E41": (2, 6, 4, None),
    "E42": (6, 13, 7, None), "E44": (4, 7, 2, None), "E47": (2, 3, 2, None),
    "E48": (3, 7, 2, None), "E50": (8, 9, 4, None),
}
MARKERS = {
    "figure": re.compile(r"^(?:Figure|Fig\.)\s*1\s*[:.|]", re.I),
    "table": re.compile(r"^Table\s*1\s*[:.|]", re.I),
    "numbered_equation": re.compile(r"(?<!\S)\((?:[1-9]\d?\.)?1[a-z]?\)$"),
    "formal_statement": re.compile(r"^(Theorem|Lemma|Proposition|Definition)\s+\d+(?:\.\d+)*[ab]?\b"),
}
FORMAL_KINDS = ("theorem", "lemma", "proposition", "definition")
HEADINGS = {
    "limitations": re.compile(r"^(?:scope and |practical benefits and )?limitations"
                              r"(?: (?:and|&) future (?:directions|work))?\.?$", re.I),
    "discussion": re.compile(r"^(?:summary and )?discussions?"
                             r"(?: (?:and|&) (?:conclusion|future work))?\.?$", re.I),
    "broader_impact": re.compile(r"^broader impacts?\.?$", re.I),
}
# Two genuine typographic run-ins. An incidental sentence about limitations or
# a topic-specific appendix like 'Discussion on related work' does not count.
RUN_IN = {("E07", "Limitations & Future Work."), ("E36", "Broader impacts.")}
WORD = re.compile(r"\d+(?:[.,]\d+)+(?:%)?|[^\W_]+(?:[’'‑–-][^\W_]+)*", re.UNICODE)
ABBREVIATIONS = re.compile(r"\b(?:e\.g|i\.e|i\.i\.d|et al|w\.r\.t|seq|vs|Fig|Eq|Sec|Dr|Mr|Prof)\.", re.I)


def digest(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def require(ok: bool, problem: str) -> None:
    if not ok:
        raise ValueError(problem)


def fold(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).split())


def matches_review_quote(text: str, quote: str, eid: str) -> bool:
    """Allow PDF math spacing, soft line breaks and two inspected glyph variants."""
    if eid == "E14":
        # In the rendered Eq. (4) lead-in, the tilde above z extracts as an e.
        text = text.replace("variable ez ∼", "variable z̃ ∼")

    def normalized(s: str) -> str:
        return fold(s).replace("∗", "*").replace(" ", "")

    joined = re.sub(r"(?<=\w)-\s*\n\s*(?=\w)", "", text)
    needle = normalized(quote)
    return bool(needle) and any(needle in normalized(s) for s in (text, joined))


def select(doc, spec: str, eid: str, abstract: bool) -> str:
    parts = []
    for token in spec.split():
        page, indices = token.split(":")
        blocks = doc[int(page) - 1].get_text("blocks", sort=False)
        for ix in indices.split(","):
            part = blocks[int(ix)][4].strip()
            if eid == "E18" and ((abstract and ix == "10") or (not abstract and ix == "2")):
                part = part.rstrip(",") + "."
            parts.append(part)
    text = unicodedata.normalize("NFKC", "\n".join(parts))
    text = re.sub(r"(?<=\w)-\s*\n\s*(?=\w)", "", text)
    text = fold(text)
    # Missing spaces after ligatures or math in the PDF text layer.
    text = text.replace("offmodel", "off model").replace("offregularization", "off regularization")
    text = text.replace("Ωof", "Ω of")
    if abstract:
        text = re.sub(r"^(Summary|Abstract\.)\s+", "", text).split("Keywords:")[0].strip()
    if eid in {"E05", "E06", "E16"}:
        text = re.sub(r"\.\s*1$", ".", text)
    if eid == "E47" and not abstract:
        text, sep, _ = text.partition(" In the last few years,")
        require(bool(sep), "E47 paragraph boundary moved")
    return text


def sentences(text: str) -> list[str]:
    # Hide internal punctuation while retaining literal endpoints. URL tokens
    # count once. A trailing fragment at an equation or URL is a sentence unit.
    text = re.sub(r"https?://\S+", lambda m: "URL." if m[0].endswith(".") else "URL", text)
    text = ABBREVIATIONS.sub(lambda m: m[0].replace(".", "·"), text)
    text = text.replace("Hogwild!", "Hogwild").replace(". . .", "…")
    return [s for s in re.split(r'(?<=[.?!])[”"]?\s+', text) if WORD.search(s)]


def measure(text: str, span: str, intro: bool) -> dict:
    lengths = [len(WORD.findall(s)) for s in sentences(text)]
    require(bool(lengths), f"Empty selection {span}")
    result = {"blocks": span, "text_sha256": digest(text.encode()), "words": sum(lengths),
              "sentences": len(lengths), "sentence_words": lengths}
    if intro:
        changes = [abs(x - y) for x, y in zip(lengths, lengths[1:])]
        result.update(
            min_words=min(lengths), max_words=max(lengths),
            cv=round(statistics.pstdev(lengths) / statistics.mean(lengths), 5) if changes else None,
            mean_absolute_adjacent_change=round(statistics.mean(changes), 5) if changes else None,
        )
    return result


def scan(doc, eid: str) -> tuple[dict, dict, dict]:
    pages = dict.fromkeys((*MARKERS, *FORMAL_KINDS))
    labels = dict.fromkeys(pages)
    headings = dict.fromkeys(HEADINGS)
    for p, page in enumerate(doc, 1):
        for raw in page.get_text().splitlines():
            line = fold(raw)
            if not line:
                continue
            for key, pattern in MARKERS.items():
                if key != "formal_statement" and pages[key] is not None:
                    continue
                if match := pattern.search(line):
                    targets = (key, match[1].lower()) if key == "formal_statement" else (key,)
                    for target in targets:
                        if pages[target] is None:
                            pages[target] = p
                            labels[target] = match[0]
            heading = re.sub(r"^\d+(?:\.\d+)*\.?\s+", "", line)
            for row, prefix in RUN_IN:
                if eid == row and line.startswith(prefix):
                    heading = prefix
            for key, pattern in HEADINGS.items():
                if headings[key] is None and pattern.fullmatch(heading):
                    headings[key] = {"page": p, "heading": heading}
    require(tuple(pages[k] for k in MARKERS) == EXPECTED[eid], f"{eid}: inspect changed marker(s) {pages}")
    return pages, labels, headings


def distribution(values: list, total: int) -> dict:
    """Linearly interpolated sample quantiles using index (n-1)*p, including n=1."""
    xs = sorted(v for v in values if v is not None)
    summary = {"n": len(xs), "missing": total - len(xs)}
    if not xs:
        return {**summary, "q1": None, "median": None, "q3": None, "iqr": None}
    q1, med, q3 = (statistics.quantiles(xs, method="inclusive") if len(xs) > 1 else xs * 3)
    return {**summary, "q1": round(q1, 5), "median": round(med, 5),
            "q3": round(q3, 5), "iqr": round(q3 - q1, 5)}


def summarize(rows: list[dict]) -> dict:
    n = len(rows)
    fields = {
        "abstract": ("words", "sentences"),
        "intro": ("words", "sentences", "cv", "min_words", "max_words", "mean_absolute_adjacent_change"),
        "first_page": (*MARKERS, *FORMAL_KINDS),
    }
    stats = {f"{section}_{key}": distribution([r[section][key] for r in rows], n)
             for section, keys in fields.items() for key in keys}
    return {"n": n, "ids": [r["id"] for r in rows], "metrics": stats,
            "section_counts": {key: sum(r["sections"][key] is not None for r in rows)
                               for key in HEADINGS}}


def as_record(item: dict) -> ExemplarRecord:
    """Mirror the v4 projection in store.py. Raw craft fields are nested objects."""
    intro, formula, fig = (item[k] for k in ("intro_arc", "formula_craft", "figure_craft"))
    fields = {k: item[k] for k in ExemplarRecord.model_fields if k in item}
    fields.update(
        verified_quote=intro["verified_quote"], quote_page=intro["quote_page"],
        opening_move=intro["opening_hook"], turning_point=intro["turning_point"],
        formula_craft=(f"{formula['key_location']}: {formula['pre_formula_question']} "
                       f"{formula['post_formula_insight']}").strip(),
        figure_craft=f"{fig['key_location']}: {fig['first_focal_point']}".strip(),
        details=item,
    )
    return ExemplarRecord.model_validate(fields, strict=True)


def load_sources(cache: Path) -> tuple[list, dict, dict, dict]:
    files = {name: (DATA / f"{name}.json").read_bytes() for name in (
        "exemplars_v4", "exemplars_codex_v4", "peer_review_e01_e16", "curation_rejections"
    )}
    input_hashes = {name: digest(b) for name, b in files.items()}
    old, new, reviews, rejected = (json.loads(blob) for blob in files.values())
    audit = {r["id"]: r for r in reviews}
    require(len(audit) == len(reviews) == len(old) and set(audit) == {r["id"] for r in old},
            "Audit coverage mismatch")
    batch = (cache / "manifest_batch2.json").read_bytes()
    require(digest(batch) == BATCH_MANIFEST, "Unexpected manifest_batch2.json SHA-256")
    manifest = {x["code"]: x for x in json.loads(batch) if x["ok"]}
    ids = [r["id"] for r in old + new]
    require(len(set(ids)) == len(ids) and set(ids) == set(SPANS) == set(EXPECTED),
            "Missing, duplicate or unannotated admitted ID")
    require(len(new + rejected) == len(manifest) and {r["code"] for r in new + rejected} == set(manifest),
            "Every cached batch PDF needs exactly one decision")
    for item in new + rejected:
        src = manifest[item["code"]]
        require((item["id"], item["pdf_sha256"], item["pdf_pages"], item["source_url"]) ==
                (item["code"][:3], src["sha256"], src["pages"], src["url"]),
                f"{item['id']}: identity or provenance mismatch")
    groups = {eid: group for group, members in GROUPS.items() for eid in members.split()}
    require(set(groups) == set(ids) and sum(len(g.split()) for g in GROUPS.values()) == len(ids),
            "Discipline groups must partition the admitted sample")
    return old + new, audit, groups, input_hashes


def compute(cache: Path) -> dict:
    items, audit, groups, input_hashes = load_sources(cache)
    rows = []
    live_mismatches = []
    for item in sorted(items, key=lambda x: x["id"]):
        record = as_record(item)
        eid = record.id
        require(Path(record.code).name == record.code and record.code.startswith(eid + "_"),
                f"Bad cache stem for {eid}")
        blob = (cache / f"{record.code}.pdf").read_bytes()
        actual = digest(blob)
        if eid in audit:
            review = audit[eid]
            require((review["code"], review["pdf_sha256"], review["pdf_pages"]) ==
                    (record.code, actual, record.pdf_pages), f"{eid}: audited PDF mismatch")
        expected = record.pdf_sha256
        if eid == "E13" and expected == "539924301e767fb324f7c84c925c78f966a9744987e0c9a37106e04":
            expected = E13_DIGEST  # malformed 55-character value in the original v4 snapshot
        require(expected == actual, f"{eid}: SHA-256 mismatch, PDF not opened")
        with pymupdf.open(stream=blob, filetype="pdf") as doc:
            require(len(doc) == record.pdf_pages, f"{eid}: page count mismatch")
            if eid in audit:
                require(review["audited_source_sha256"] == ORIGINAL, f"{eid}: changed audit target")
                for section, key, page_key in (("intro_arc", "verified_quote", "quote_page"),
                                               ("diction_and_rhythm", "key_phrase", "phrase_page")):
                    checked = review["quote_checks"][key]
                    pg = checked["page"]
                    require(1 <= pg <= len(doc) and matches_review_quote(
                        doc[pg - 1].get_text(), checked["text"], eid
                    ), f"{eid}: check reviewed {key} on physical p. {pg}")
                    field = f"{section}.{key}"
                    if not checked["match"]:
                        require(review["corrections"][field] == checked["text"],
                                f"{eid}: replacement differs from checked excerpt")
                    current = item[section]
                    current_page = current[page_key]
                    if not (1 <= current_page <= len(doc) and matches_review_quote(
                            doc[current_page - 1].get_text(), current[key], eid)):
                        live_mismatches.append({"id": eid, "field": field, "page": current_page,
                                                "checked_replacement": f"quote_checks.{key}.text"})
            else:
                diction = item["diction_and_rhythm"]
                for quote, pg in [(record.verified_quote, record.quote_page),
                                  (diction["key_phrase"], diction["phrase_page"])]:
                    require(bool(quote.strip()) and 1 <= pg <= len(doc) and
                            fold(quote) in fold(doc[pg - 1].get_text()),
                            f"{eid}: check contiguous quotation on physical p. {pg}")
            abstract, intro = SPANS[eid]
            abstract_text = select(doc, abstract, eid, True)
            intro_text = select(doc, intro, eid, False)
            pages, labels, sections = scan(doc, eid)
            rows.append({
                "id": eid, "code": record.code, "pdf_sha256": actual, "pdf_pages": len(doc),
                "group": groups[eid], "paper_types": record.paper_types,
                "layout": "two-column" if eid in TWO_COLUMNS else "single-column",
                "cohort": "initial" if eid in audit else "new",
                "original_audit_verdict": audit[eid]["verdict"] if eid in audit else None,
                "abstract": measure(abstract_text, abstract, False),
                "intro": measure(intro_text, intro, True),
                "first_page": pages, "first_label": labels, "sections": sections,
            })
    return {
        "scope": "Primary PDFs in the two curated v4 lists. Original card audit and PDF measurements are distinct.",
        "provenance": {
            "pymupdf": pymupdf.__version__, "manifest_batch2_sha256": BATCH_MANIFEST,
            "original_exemplars_v4_audited_sha256": ORIGINAL, "input_json_sha256": input_hashes,
            "strict_ExemplarRecord_projections": len(rows),
            "checked_excerpts": {"initial_review_texts": 2 * len(audit),
                                 "new_card_texts": 2 * (len(rows) - len(audit))},
            "original_audit": dict(Counter(r["verdict"] for r in audit.values())),
            "original_sha256_matches": sum(r["sha256_matches"] for r in audit.values()),
            "original_page_count_matches": sum(r["pages_match"] for r in audit.values()),
            "original_excerpt_matches": sum(c["match"] for r in audit.values()
                                            for c in r["quote_checks"].values()),
            "live_initial_card_quote_mismatches": live_mismatches,
        },
        "method": {
            "quotes": "New quotes must be contiguous after NFKC and whitespace folding. The initial "
                      "audit checks its own corrected excerpts, allowing PDF math spacing, line-wrap "
                      "hyphens, star variants and E14's visually verified tilde over z. Mismatches in "
                      "the live initial cards are listed separately. PDF measurements do not depend on "
                      "the commentary or on the review status assigned by the live catalog.",
            "pages": "One-based physical pages, including appendices. Native text stream, no OCR. "
                     "Ordered selections use page:zero-based-block[,block...] in get_text('blocks', sort=False). "
                     "Hashes cover the selected normalized UTF-8 prose before tokenization.",
            "spans": "Use the abstract or equivalent opening summary and first introduction paragraph. "
                     "E08/E20 have unheaded abstracts, E23 uses Summary. Join columns or pages across "
                     "continuous paragraphs (including E07/E09/E16/E28/E42/E50). E09/E16 column joins "
                     "are editorial judgments. Omit displays in E01/E18/E40, preserving E18 terminal punctuation. "
                     "E40 stops at the first display, E47 at the second indentation.",
            "words": "NFKC, fold whitespace, join hyphenated line wraps, drop headers, keywords and selected "
                     "footnote markers. Repair missing spaces in E03, E18 and E23. Count Unicode word runs "
                     "including numbers, inline symbols with letters "
                     "and citation tokens. Internal hyphens, apostrophes, decimal separators and URLs stay together.",
            "sentences": "Split after . ! ? followed by whitespace, protecting common abbreviations, URLs, "
                         "spaced ellipses and Hogwild! as a name. A final fragment counts once. "
                         "E11 retains a missing stop after the Bahdanau citation. "
                         "Sentence lengths sum to the reported word count.",
            "burstiness": "Intro CV = population SD of sentence word counts / mean. Also report min, max "
                          "and the mean absolute difference of adjacent sentence lengths in words. "
                          "CV and adjacent change are null for fewer than two sentences.",
            "markers": "First numbered Fig./Figure and Table captions with separators, parenthesized first "
                       "equation labels including section prefixes and (1a), and numbered Theorem, Lemma, "
                       "Proposition or Definition headings. Verified against page annotations. "
                       "Null means no qualifying text marker detected. Unnumbered displays are excluded.",
            "sections": "Explicit English headings, including combined titles, subsections and bold run-ins. "
                        "Exclude topic-specific appendix discussions, ordinary prose and bare Conclusions. "
                        "Missing headings say nothing about the quality or existence of caveats in prose.",
            "summaries": "One observation per PDF. Quartiles interpolate at (n−1)p, IQR = Q3−Q1. "
                         "Null values excluded metric by metric. Discipline is a primary assignment. "
                         "Paper-type groups overlap. Section counts use all n papers in the group.",
        },
        "caveats": [
            "Purposive selection for scientific and expository value, small groups and no matched comparison. "
            "These are descriptive examples, never writing quotas or estimates of publication success.",
            "arXiv revisions, journal layouts and conference templates differ in columns, pagination, "
            "abstract conventions and supplements. E03 and E28 first number an equation on appendix p. 18.",
            "PDF extraction can fuse words, break compounds, misread math or mix columns. Reference style, "
            "missing punctuation and boundary judgments affect counts, especially short paragraphs.",
            "The initial 16 PDFs remain measurable even when their original commentary needs correction. "
            "The new-only summary excludes all initial cards. No record is promoted by this script.",
        ],
        "overall": summarize(rows),
        "by_cohort": {key: summarize([r for r in rows if r["cohort"] == key]) for key in ("initial", "new")},
        "by_discipline": {group: summarize([r for r in rows if r["group"] == group]) for group in GROUPS},
        "by_paper_type": {key: summarize([r for r in rows if key in r["paper_types"]])
                          for key in sorted({t for r in rows for t in r["paper_types"]})},
        "records": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=ROOT.parent / "_exemplar_cache_scratch")
    parser.add_argument("--check", action="store_true", help="Recompute and compare without writing")
    args = parser.parse_args()
    result = compute(args.cache)
    payload = (json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode()
    path = DATA / "corpus_statistics.json"
    if args.check:
        require(path.read_bytes() == payload, f"Stale or non-reproducible statistics: {path}")
    else:
        path.write_bytes(payload)
    issues = result["provenance"]["live_initial_card_quote_mismatches"]
    if issues:
        fields = ", ".join(f"{x['id']}.{x['field']}" for x in issues)
        print(f"Warning: live initial card excerpts require review: {fields}", file=sys.stderr)
    print(f"{len(result['records'])} PDFs validated, {path.name} sha256={digest(payload)}")


if __name__ == "__main__":
    main()
