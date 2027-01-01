"""Small-sample tools for one pre-specified outcome in a single evaluation cell.

The balanced design uses three parallel arms and six assigned readers per arm.
A cell fixes paper, provenance, stratum, wave, phase and scoring scale. Supply
the full assignment roster, including missing responses. Each reader contributes
one outcome, never one independent observation per question. These helpers do
not certify provenance or establish product superiority.
"""

from __future__ import annotations

import math
import secrets
import statistics
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Any


def _finite(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("Expected a finite number.")
    return float(value)


def _reader_key(reader_id: str) -> str:
    if not isinstance(reader_id, str):
        raise ValueError("reader_id must be a string.")
    key = unicodedata.normalize("NFKC", reader_id).strip().casefold()
    if not key or not key.isprintable():
        raise ValueError("reader_id must be non-blank and printable.")
    return key


def _checked_roster(reader_ids: Sequence[str]) -> None:
    if isinstance(reader_ids, str) or len(reader_ids) != 18:
        raise ValueError("The balanced 3x6 design requires exactly 18 assigned readers.")
    if len({_reader_key(reader) for reader in reader_ids}) != 18:
        raise ValueError("Duplicate reader_id in the 3x6 assignment roster.")


def build_balanced_3x6_schedule(reader_ids: Sequence[str]) -> dict[str, list[str]]:
    """Randomize 18 readers without replacement. Freeze this assignment before observing outcomes."""
    _checked_roster(reader_ids)
    shuffled = list(reader_ids)
    secrets.SystemRandom().shuffle(shuffled)
    return {arm: shuffled[i * 6 : (i + 1) * 6] for i, arm in enumerate("ABC")}


def _beta_fraction(a: float, b: float, x: float) -> float:
    """Modified Lentz recurrence for the incomplete beta continued fraction."""
    def safe(v: float) -> float:
        return math.copysign(max(abs(v), 1e-300), v)

    c = 1.0
    d = 1.0 / safe(1.0 - (a + b) * x / (a + 1.0))
    result = d
    for j in range(1, 1001):
        m = a + 2 * j
        for coefficient in (
            j * (b - j) * x / ((m - 1) * m),
            -(a + j) * (a + b + j) * x / (m * (m + 1)),
        ):
            d = 1.0 / safe(1.0 + coefficient * d)
            c = safe(1.0 + coefficient / c)
            delta = d * c
            result *= delta
        if abs(delta - 1.0) < 2e-15:
            return result
    raise ArithmeticError("Incomplete beta continued fraction did not converge.")


def _t_two_sided(t: float, df: float) -> float:
    """P(|T_df| >= |t|) = I_{df / (df + t²)}(df/2, 1/2)."""
    a, b = df / 2, 0.5
    square = t * t
    x = df / (df + square)
    if x == 0.0 or square == 0.0:
        return x
    # Calculating 1-x by subtraction would lose small departures from the null.
    complement = square / (df + square)
    front = math.exp(
        math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
        + a * math.log(x) + b * math.log(complement)
    )
    if x < (a + 1) / (a + b + 2):
        p = front * _beta_fraction(a, b, x) / a
    else:
        p = 1 - front * _beta_fraction(b, a, complement) / b
    return min(1.0, max(0.0, p))


def _critical_value(alpha: float, df: float) -> float:
    low, high = 0.0, 1.0
    while _t_two_sided(high, df) > alpha:
        high *= 2
    for _ in range(60):
        mid = (low + high) / 2
        if _t_two_sided(mid, df) > alpha:
            low = mid
        else:
            high = mid
    return high


def welch_test(
    sample: Sequence[float], reference: Sequence[float], *, alpha: float = 0.05,
) -> dict[str, Any]:
    """Two-sided independent-sample Welch test of mean(sample) − mean(reference).

    The Satterthwaite approximation assumes independent readers and approximately
    normal sample means. The interval is marginal and unadjusted for multiplicity.
    Insufficient replication and zero standard errors yield no p-value or interval.
    """
    if not 0 < _finite(alpha) < 1:
        raise ValueError("alpha must lie strictly between 0 and 1.")
    x, y = [list(map(_finite, group)) for group in (sample, reference)]
    nx, ny = len(x), len(y)
    diff = statistics.fmean(x) - statistics.fmean(y) if x and y else None
    result = {
        "n_sample": nx, "n_reference": ny, "difference": diff, "alpha": alpha,
        "standard_error": None, "t": None, "df": None, "p_value": None, "ci": None,
    }
    if nx < 2 or ny < 2:
        return {**result, "status": "insufficient_replication"}
    vx, vy = statistics.variance(x) / nx, statistics.variance(y) / ny
    se = math.sqrt(vx + vy)
    if se == 0:
        return {**result, "standard_error": 0.0, "status": "zero_standard_error"}
    wx, wy = vx / (vx + vy), vy / (vx + vy)
    df = 1.0 / (wx * wx / (nx - 1) + wy * wy / (ny - 1))
    t = diff / se
    margin = _critical_value(alpha, df) * se
    return {
        **result, "status": "ok", "standard_error": se, "t": t, "df": df,
        "p_value": _t_two_sided(t, df), "ci": (diff - margin, diff + margin),
    }


def holm_adjust(p_values: Mapping[str, float | None]) -> dict[str, float | None]:
    """Holm step-down adjusted p-values. Untestable hypotheses still count in the family."""
    adjusted: dict[str, float | None] = dict.fromkeys(p_values)
    tested = [(key, _finite(p)) for key, p in p_values.items() if p is not None]
    running_max = 0.0
    for rank, (key, p) in enumerate(sorted(tested, key=lambda pair: pair[1])):
        if not 0 <= p <= 1:
            raise ValueError("p-values must lie in [0, 1].")
        running_max = max(running_max, min(1.0, (len(p_values) - rank) * p))
        adjusted[key] = running_max
    return adjusted


def _observed(values: Sequence[float | None], lower: float, upper: float) -> list[float]:
    if not values or _finite(lower) >= _finite(upper):
        raise ValueError("A nonempty roster and increasing finite outcome bounds are required.")
    observed = [_finite(value) for value in values if value is not None]
    if any(not lower <= value <= upper for value in observed):
        raise ValueError("An outcome lies outside the declared scale.")
    return observed


def manski_bounds(
    outcomes: Sequence[float | None], *, lower: float = 0.0, upper: float = 1.0,
) -> tuple[float, float]:
    """Sharp finite-roster mean bounds allowing arbitrary missingness, without sampling-error coverage."""
    observed = _observed(outcomes, lower, upper)
    n = len(outcomes)
    total, missing = math.fsum(observed), n - len(observed)
    return (total + missing * lower) / n, (total + missing * upper) / n


def balanced_3x6(
    arms: Mapping[str, Mapping[str, float | None]], *,
    lower: float = 0.0, upper: float = 1.0, alpha: float = 0.05,
) -> dict[str, Any]:
    """Compare C−A and C−B within one balanced 18-reader cell.

    Each arm maps assigned reader IDs to outcomes, with None for missing observations.
    Welch tests use complete cases and require ignorable missingness for an arm-mean
    interpretation. Holm covers the two planned contrasts for this outcome only.
    For a larger preregistered family, call holm_adjust once on all raw p-values.
    Manski contrast bounds allow arbitrary missingness within the assigned roster.
    """
    if set(arms) != {"A", "B", "C"} or any(len(group) != 6 for group in arms.values()):
        raise ValueError("Expected three arms A, B, C with six assignments each.")
    _checked_roster([reader for group in arms.values() for reader in group])
    groups: dict[str, dict[str, Any]] = {}
    observed: dict[str, list[float]] = {}
    for label in "ABC":
        values = list(arms[label].values())
        outcomes = observed[label] = _observed(values, lower, upper)
        groups[label] = {
            "assigned_n": 6, "observed_n": len(outcomes), "missing_n": 6 - len(outcomes),
            "observed_mean": statistics.fmean(outcomes) if outcomes else None,
            "manski_bounds": manski_bounds(values, lower=lower, upper=upper),
        }
    contrasts = {}
    c_low, c_high = groups["C"]["manski_bounds"]
    for ref in "AB":
        r_low, r_high = groups[ref]["manski_bounds"]
        contrasts[f"C-{ref}"] = {
            **welch_test(observed["C"], observed[ref], alpha=alpha),
            "manski_bounds": (c_low - r_high, c_high - r_low),
        }
    adjusted = holm_adjust({key: row["p_value"] for key, row in contrasts.items()})
    for key, p in adjusted.items():
        contrasts[key].update(holm_p_value=p, holm_reject=p <= alpha if p is not None else None)
    return {"arms": groups, "contrasts": contrasts, "complete": all(len(x) == 6 for x in observed.values())}


def trial_d_ipw(
    outcomes: Sequence[float | None], inclusion_probabilities: Sequence[float], *,
    lower: float = 0.0, upper: float = 1.0,
) -> dict[str, Any]:
    """Trial D inverse-probability estimates for one target mean on a full sampling frame.

    Supply one row per eligible unit, with None for unobserved outcomes. The positive
    probabilities are known marginal probabilities of observing this outcome, including
    selection, assignment and response as appropriate. For sequential sampling use the
    product of conditional probabilities. Correct probabilities and exchangeability
    conditional on design covariates are required. Run separately per target arm.

    Horvitz–Thompson uses the full roster denominator and may exceed the outcome
    range. Hájek normalizes by the observed weight sum. Kish effective sample size
    describes weight dispersion only. No selection model or variance is inferred.
    """
    if len(outcomes) != len(inclusion_probabilities):
        raise ValueError("Every eligible unit requires one inclusion probability.")
    observed = _observed(outcomes, lower, upper)
    weights = []
    for value, p in zip(outcomes, inclusion_probabilities, strict=True):
        if not 0 < _finite(p) <= 1 or not math.isfinite(1.0 / p):
            raise ValueError("Inclusion probabilities must be in (0, 1] with finite inverse weights.")
        if value is None and p == 1:
            raise ValueError("An unobserved unit cannot have certain inclusion.")
        if value is not None:
            weights.append(1.0 / p)
    try:
        total = math.fsum(weights)
        weighted = math.fsum(w * y for w, y in zip(weights, observed, strict=True))
    except OverflowError as exc:
        raise ValueError("The inverse-weighted totals exceed the finite numeric range.") from exc
    if not math.isfinite(weighted):
        raise ValueError("The inverse-weighted totals exceed the finite numeric range.")
    return {
        "eligible_n": len(outcomes), "observed_n": len(observed), "weight_sum": total,
        "horvitz_thompson": weighted / len(outcomes) if weights else None,
        "hajek": weighted / total if weights else None,
        "effective_sample_size": 1.0 / math.fsum((w / total) ** 2 for w in weights) if weights else 0.0,
    }
