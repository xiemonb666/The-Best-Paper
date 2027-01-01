"""Markdown formatting must not hide contradictions or change numeric signs."""

import pytest

from paperstudio.research.arithmetic import check_arithmetic
from paperstudio.research.science_track import check_claim_against_evidence


@pytest.mark.parametrize("marker", ["- ", "* ", "+ ", "1. ", "  12.\t", "\t+\t"])
def test_list_equation_matches_plain_prose(marker: str) -> None:
    equation = "17/18 - 17/18 = 17/342"
    plain, = check_arithmetic(equation)
    assert plain["code"] == "ARITHMETIC_CONTRADICTION"
    assert plain["expected"] == "0"
    assert check_arithmetic(marker + equation) == [plain]


@pytest.mark.parametrize("equation", [
    "-17/18 - 17/18 = -17/9",
    "+17/18 - 17/18 = 0",
    "1.25 + 0.5 = 1.75",
])
def test_attached_signs_and_decimals_survive_list_normalization(equation: str) -> None:
    plain, = check_arithmetic(equation)
    assert plain["code"] == "ARITHMETIC_CONSISTENT"
    assert plain["expression"] == equation
    assert check_arithmetic("- " + equation) == [plain]


def test_adjacent_items_keep_independent_calculations() -> None:
    text = (
        "Results\r\n"
        "- 2 + 3 = 6\r\n"
        "* -3 + 1 = -2\r\n"
        "+ 2x speedup means 50% less time\r\n"
        "1. 3x speedup means 20% less time"
    )
    assert [(row["code"], row["expected"]) for row in check_arithmetic(text)] == [
        ("ARITHMETIC_CONTRADICTION", "5"),
        ("ARITHMETIC_CONSISTENT", "-2"),
        ("ARITHMETIC_CONSISTENT", "50.00%"),
        ("ARITHMETIC_CONTRADICTION", "66.67%"),
    ]


def test_list_preserves_whole_expression_guard_and_blocks_bad_substitution() -> None:
    assert not check_arithmetic("* 2 * 3 + 4 = 7")
    result = check_claim_against_evidence("c", "- A=5, B=3, A-B=1", "e")
    assert (result["status"], result["reason"]) == ("BLOCK", "ARITHMETIC_CONTRADICTION")
