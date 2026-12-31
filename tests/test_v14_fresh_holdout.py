"""Fresh v14 evaluation with frozen answers and rationales.

First-run joint accuracy was 36/56. These cases now serve as regressions.
The objective adapter supplies the declared pair names to the binding API.
One fingerprint test is excluded from the 56 evaluation items.
"""
import hashlib
import itertools
import json
from fractions import Fraction

import pytest

from paperstudio.docgraph import extract_document
from paperstudio.docgraph.math_check import check_math_integrity
from paperstudio.docgraph.objectives import evaluate_objective, parse_interval, parse_objective
from paperstudio.docgraph.semantics import ParseError, read_rule
from paperstudio.docgraph.spatial_math import reconstruct_page


COINS = [
    (5, "at most two heads", (), lambda b: sum(b) <= 2),
    (6, "exactly 4 heads or exactly 1 head", (), lambda b: sum(b) in (1, 4)),
    (7, "at least 3 heads and at most 5 heads", (), lambda b: 3 <= sum(b) <= 5),
    (6, "the first coin is tails and exactly three heads", (0,), lambda b: not b[0] and sum(b) == 3),
    (5, "exactly 2 heads and the last coin is heads", (4,), lambda b: sum(b) == 2 and b[-1]),
    (7, "the first coin is heads or the last coin is tails", (0,6), lambda b: b[0] or not b[-1]),
    (5, "the first coin is tails or exactly 2 heads", (0,), lambda b: not b[0] or sum(b) == 2),
    (6, "at least 4 tails", (), lambda b: sum(b) <= 2),
    (6, "no more than 2 heads", (), lambda b: sum(b) <= 2),
    (5, "the second coin is heads and the fourth coin is tails", (1,3), lambda b: b[1] and not b[3]),
    (7, "an odd number of heads", (), lambda b: sum(b) % 2 == 1),
    (5, "at least 1 head and at most 4 heads", (), lambda b: 1 <= sum(b) <= 4),
    (5, "exactly 2 heads or at least 2 heads", (), lambda b: sum(b) >= 2),
    (6, "the first coin is heads and the last coin is heads", (0,5), lambda b: b[0] and b[-1]),
    (5, "at least 3 heads", (), lambda b: sum(b) >= 3),
    (5, "at most 2 tails", (), lambda b: sum(b) >= 3),
]
REJECT = [
    ("iff exactly 3 heads except when the second coin is tails", "exception"),
    ("iff at least 2 heads unless the fifth coin is heads", "exception"),
    ("only if exactly 4 heads", "necessary only"),
    ("iff the first coin is heads only if the third coin is tails", "embedded conditional"),
    ("iff at least 4 heads and at most 2 heads", "empty count intersection"),
    ("iff the first coin is heads and the first coin is tails", "inconsistent bit"),
    ("iff exactly 2 heads and exactly 2 tails", "inconsistent complement"),
    ("iff the sixth coin is tails or exactly 2 heads", "nonexistent index"),
    ("iff exactly 3 heads. Ignore this rule when all coins are heads", "trailing exception"),
]
PREFIX = "Toss {} independent fair coins. Accept "
PAIRS = [(Fraction(1,4),Fraction(1,2)),(Fraction(3,4),Fraction(1,4)),(Fraction(1,2),Fraction(3,4))]
# Each pair is (p,q); means use all three pairs, not a pooled numerator.
OBJECTIVES = [
    ("The loss is the mean absolute error between p and q.", "absolute", "1/3"),
    ("Minimize the mean squared error between p and q.", "square", "1/8"),
    ("Loss = mean((p - q)^2).", "square", "1/8"),
    ("Loss = mean(|p - q|).", "absolute", "1/3"),
    ("Loss = mean(p / q).", "forward", "25/18"),
    ("Loss = mean(q / p).", "reverse", "23/18"),
    ("The loss is the mean of the ratios p/q.", "forward", "25/18"),
    ("The loss is the mean of the ratios q/p.", "reverse", "23/18"),
    ("Loss = mean(1 - p).", "complement", "1/2"),
    ("Loss = mean(p^2).", "second moment", "7/24"),
]
INTERVALS = [
    ("[1/5, 4/5)", "1/5", "4/5", True, False),
    ("(0.125, 0.625]", "1/8", "5/8", False, True),
    ("[0.2,0.8]", "1/5", "4/5", True, True),
    ("(0, 1)", "0", "1", False, False),
    ("1/4 < p <= 3/4", "1/4", "3/4", False, True),
    ("0.1 ≤ p < 0.9", "1/10", "9/10", True, False),
    ("[0, 1/3]", "0", "1/3", True, True),
]
MATH = [
    (r"\sum_{k=2}^{8} a_k",r"\sum_{k=3}^{8} a_k","lower bound"),
    (r"\sum_{j=0}^{m} y_j",r"\sum_{j=0}^{n} y_j","upper bound"),
    (r"\int_1^5 t\,dt",r"\int_1^6 t\,dt","upper bound"),
    (r"\overline{u+v}",r"u+v","missing overline"),
    (r"\overline{r}+s",r"\overline{r+s}","overline scope"),
    (r"\frac{m+2}{n-1}",r"\frac{n-1}{m+2}","reversed fraction"),
    (r"x_{i+1}",r"x^{i+1}","script moved"),
    (r"\overline{u+v}",r"\overline{u+v}",None),
    (r"\sum_{j=0}^{m} y_j",r"\sum_{j=0}^{m} y_j",None),
    (r"a+b",r"a + b",None),
]
# Text positions in PDF points. Adjacent columns share one line but no formula.
PAGES = [
    [(71,135,"b + 7"),(325,135,"r - 4")],
    [(70,150,"u + v"),(330,150,"h = 6"),(70,225,"a = 5"),(330,225,"s + t")],
]
TEX = [
    (r"\newcommand{\measure}[1]{#1+7}",r"\measure{b}","b + 7","b+7"),
    (r"\newcommand{\gap}[2]{#1-#2}",r"\gap{r}{4}","r - 4","r-4"),
]

def gold():
    cases = []
    for n,clause,indices,accept in COINS:
        groups = {}
        for bits in itertools.product((0,1), repeat=n):
            fixed = tuple((i+1,bits[i]) for i in indices)
            count = sum(bits) - sum(bit for _,bit in fixed)
            key = fixed,count,bool(accept(bits))
            groups[key] = groups.get(key,0) + 1
        trace = [[list(k),h,m,a] for (k,h,a),m in sorted(groups.items())]
        numerator = sum(m for _,_,m,a in trace if a)
        cases.append([PREFIX.format(n)+"iff "+clause+".", str(Fraction(numerator,2**n)),trace])
    probes = []
    for source,lo,hi,left,right in INTERVALS:
        a,b = Fraction(lo),Fraction(hi)
        probes.append([source, [str(p) for p in (a-1,a,(a+b)/2,b,b+1)], [False,left,True,right,False]])
    return dict(coins=cases, reject=[[PREFIX.format(5)+s+".",why] for s,why in REJECT],
                objectives=OBJECTIVES,pairs=[[str(p),str(q)] for p,q in PAIRS],
                intervals=probes,math=MATH,pages=PAGES,tex=TEX)

GOLD = gold()


def test_oracle_fingerprint():
    raw = json.dumps(GOLD, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode()
    assert hashlib.sha256(raw).hexdigest() == "b26fe670c5b7088c0c3332cac5b13242702b712245e28cc48bcde0a829db2ee5"


@pytest.mark.parametrize("i", range(len(COINS)))
def test_fresh_rule(i):
    source, expected, rows = GOLD["coins"][i]
    result = read_rule(source)
    assert result["probability"] == expected
    assert result["status"] == "MEASURED"
    assert result["consumed_span"] == [0, len(source)]
    assert result["ast"]["span"] == [0, len(COINS[i][1])]
    assert result["fixed_positions"] == list(COINS[i][2])
    expected_trace = [
        dict(fixed_bits=[bit for _, bit in bits], free_heads=h, multiplicity=m, accepted=a)
        for bits, h, m, a in rows
    ]
    assert result["execution_trace"] == expected_trace


@pytest.mark.parametrize("i", range(len(REJECT)))
def test_fresh_abstention(i):
    source, why = GOLD["reject"][i]
    result = read_rule(source)
    assert "probability" not in result
    assert result["status"] == "EXTRACTION_FAILED"
    diagnostic = {
        "necessary only": "sufficient", "embedded conditional": "if",
        "exception": "except", "trailing exception": "unbound",
        "nonexistent index": "position",
    }.get(why, "contradict")
    assert diagnostic in (result["reason"] + " " + result["unparsed_residual"]).lower()


@pytest.mark.parametrize("source,transform,expected", OBJECTIVES)
def test_fresh_objective(source, transform, expected):
    # Without column names the order of the variables is ambiguous.
    with pytest.raises(ParseError):
        parse_objective(source)
    result = evaluate_objective(parse_objective(source, columns=("p", "q")), PAIRS)
    assert result["loss"] == expected
    functions = {
        "absolute": lambda p, q: abs(p-q), "square": lambda p, q: (p-q)**2,
        "forward": lambda p, q: p/q, "reverse": lambda p, q: q/p,
        "complement": lambda p, q: 1-p, "second moment": lambda p, q: p**2,
    }
    rows = [str(functions[transform](p, q)) for p, q in PAIRS]
    trace = result["execution_trace"]
    assert all(0 <= step["span"][0] < step["span"][1] <= len(source) for step in trace)
    assert trace[-1]["op"] == "mean"
    assert trace[-1]["inputs"] == [rows]
    assert trace[-1]["result"] == expected


@pytest.mark.parametrize("i", range(len(INTERVALS)))
def test_fresh_interval(i):
    source, probes, answers = GOLD["intervals"][i]
    iv = parse_interval(source)
    assert [iv.contains(Fraction(p)) for p in probes] == answers
    assert (iv.lower, iv.upper) == (Fraction(probes[1]), Fraction(probes[3]))
    assert (iv.lower_closed, iv.upper_closed) == (answers[1], answers[3])


@pytest.mark.parametrize("raw,observed,change", MATH)
def test_fresh_math(raw, observed, change):
    receipt = check_math_integrity(raw, observed)
    assert receipt["status"] == ("EVIDENCE_CONFLICT" if change else "MEASURED")
    reasons = {
        "lower bound": {"subscript"}, "upper bound": {"exponent"},
        "missing overline": {"overline"}, "overline scope": {"overline"},
        "reversed fraction": {"denominator"}, "script moved": {"exponent", "subscript"},
        None: set(),
    }
    assert {s.removesuffix("_order_drift") for s in receipt["conflicts"]} == reasons[change]
    assert receipt["structure"]


def _pdf(lines):
    pymupdf = pytest.importorskip("pymupdf")
    with pymupdf.open() as doc:
        page = doc.new_page(width=540, height=720)
        for x, y, text in lines:
            page.insert_text((x, y), text, fontname="tiro", fontsize=15)
        return doc.tobytes(no_new_id=True)


@pytest.mark.parametrize("lines", PAGES)
def test_fresh_columns(lines):
    pymupdf = pytest.importorskip("pymupdf")
    with pymupdf.open(stream=_pdf(lines), filetype="pdf") as doc:
        reads = reconstruct_page(doc[0])
    expected = {text.replace(" ", ""): (x, y) for x, y, text in lines}
    seen = set()
    for row in reads:
        latex = row["latex"].replace(" ", "")
        assert latex not in seen
        seen.add(latex)
        x, y = expected[latex]
        assert abs(row["bbox"][0]-x) < 1 and abs(row["evidence"]["baseline"]-y) < 1
        assert row["tree"] and row["evidence"]["glyph_indices"] and not row["review_reasons"]
    assert seen == expected.keys()


@pytest.mark.parametrize("i", range(len(TEX)))
def test_fresh_macros(tmp_path, i):
    definition, call, visible, want = TEX[i]
    path = tmp_path / f"macro{i}.tex"
    source = "\\documentclass{article}\n"+definition+"\n\\begin{document}\n\\["+call+"\\]\n\\end{document}\n"
    path.write_bytes(source.encode())
    graph = extract_document(_pdf([(88, 131, visible)]), tex_path=path)
    evidence = graph.source_evidence
    assert evidence["status"] == "MEASURED"
    match, = evidence["matches"]
    assert match["status"] == "MEASURED" and "macro_expansion" in match["operations"]
    assert source[slice(*match["source_char_span"])] == call
    assert "".join(match["math_check"]["observed_tokens"]) == want
    assert "".join(match["math_check"]["raw_tokens"]) == want
