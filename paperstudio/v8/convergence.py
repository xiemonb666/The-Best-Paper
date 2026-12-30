"""Isolated manuscript exploration and dual-anchor promotion.

The caller supplies scientific feasibility checks and paired lower confidence
bounds (candidate minus anchor). Point estimates alone do not establish a bound.
All six axes are oriented so that higher is better.
"""

from collections.abc import Callable, Iterable, Mapping
from copy import deepcopy
from dataclasses import dataclass
from math import isfinite
from numbers import Real
from threading import RLock
from typing import Generic, TypeVar

AXES = ("U", "T", "B", "R", "V", "L")
T = TypeVar("T")
Vector = Mapping[str, float]


def _vector(values: Vector | float, *, threshold: bool = False) -> dict[str, float]:
    if threshold and isinstance(values, Real):
        values = dict.fromkeys(AXES, values)
    if not isinstance(values, Mapping) or set(values) != set(AXES):
        raise ValueError("Expected exactly six quality axes: U, T, B, R, V, L")
    result = {}
    for axis in AXES:
        value = values[axis]
        if (
            isinstance(value, bool)
            or not isinstance(value, Real)
            or not isfinite(value)
        ):
            raise ValueError(f"Expected a finite real bound on {axis}")
        if threshold and value < 0:
            raise ValueError(f"Negative threshold on {axis}")
        result[axis] = float(value)
    return result


@dataclass(frozen=True)
class PromotionDecision:
    accepted: bool
    reason: str
    failed_axes: tuple[str, ...] = ()


@dataclass(frozen=True)
class StopDecision:
    stop: bool
    reason: str


@dataclass(frozen=True)
class _Branch(Generic[T]):
    candidate: T
    complete: bool = False


class BranchCoordinator(Generic[T]):
    """Coordinate copyable candidate snapshots with one atomic publication point.

    A branch starts incomplete. Stage the entire edited snapshot at each step,
    marking only the last step complete. A successful promotion consumes that
    branch. Siblings remain independent and must beat the *new* incumbent.
    """

    def __init__(
        self,
        original: T,
        *,
        epsilon: Vector | float = 0.0,
        delta: Vector | float = 0.0,
        protected_axes: Iterable[str] = AXES,
        saturation_limit: int = 3,
    ) -> None:
        self._epsilon = _vector(epsilon, threshold=True)
        self._delta = _vector(delta, threshold=True)
        self._protected = frozenset(protected_axes)
        if not self._protected or not self._protected.issubset(AXES):
            raise ValueError("Select at least one valid protected quality axis")
        if type(saturation_limit) is not int or saturation_limit < 1:
            raise ValueError("saturation_limit must be a positive integer")
        self._limit = saturation_limit
        self._misses = 0
        self._original = deepcopy(original)
        self._best = self._original
        self._branches: dict[str, _Branch[T]] = {}
        self._lock = RLock()
        self._generation = 0

    @property
    def original(self) -> T:
        return deepcopy(self._original)

    @property
    def best(self) -> T:
        with self._lock:
            return deepcopy(self._best)

    def select_original(self) -> T:
        """Explicitly choose M0 as winner, even after successful edits."""
        with self._lock:
            self._best = self._original
            self._generation += 1
            self._misses = 0
            return self.original

    def fork(self, name: str, *, from_original: bool = False) -> T:
        with self._lock:
            if not isinstance(name, str) or not name.strip() or name in self._branches:
                raise ValueError("Expected a new nonempty branch name")
            snapshot = self._original if from_original else self._best
            self._branches[name] = _Branch(snapshot)
            return deepcopy(snapshot)

    def branch(self, name: str) -> T:
        with self._lock:
            return deepcopy(self._branches[name].candidate)

    def stage(self, name: str, candidate: T, *, complete: bool = False) -> None:
        with self._lock:
            if name not in self._branches:
                raise KeyError(name)
            if type(complete) is not bool:
                raise TypeError("complete must be a boolean")
            self._branches[name] = _Branch(deepcopy(candidate), complete)

    def rollback(self, name: str) -> None:
        with self._lock:
            del self._branches[name]

    def promote(
        self,
        name: str,
        *,
        feasible: Callable[[T, T], bool],
        lcb: Callable[[T, T], Vector],
        verified_defect_closure: bool = False,
    ) -> PromotionDecision:
        """Check both anchors, then publish only if the snapshots are still current.

        A verified closure replaces the strict improvement requirement only.
        Evaluators receive separate copies. Exceptions raised by the evaluators
        propagate before publication, so failed runs cannot authorize a change.
        """
        if type(verified_defect_closure) is not bool:
            raise TypeError("verified_defect_closure must be a boolean")
        with self._lock:
            branch = self._branches[name]
            if not branch.complete:
                return PromotionDecision(False, "incomplete")
            generation = self._generation
            anchors = (("original", self._original), ("best", self._best))

        # Run potentially expensive scientific evaluations outside the lock.
        for label, anchor in anchors:
            if feasible(deepcopy(anchor), deepcopy(branch.candidate)) is not True:
                return PromotionDecision(False, f"infeasible_{label}")
        bounds = {}
        for label, anchor in anchors:
            values = lcb(deepcopy(anchor), deepcopy(branch.candidate))
            try:
                bounds[label] = _vector(values)
            except (ValueError, TypeError, OverflowError, KeyError):
                return PromotionDecision(False, f"invalid_lcb_{label}")

        with self._lock:
            if generation != self._generation or self._branches.get(name) is not branch:
                return PromotionDecision(False, "stale_evaluation")
            for label, vector in bounds.items():
                failed = tuple(
                    axis
                    for axis in AXES
                    if axis in self._protected and vector[axis] < -self._epsilon[axis]
                )
                if failed:
                    self._misses += 1
                    return PromotionDecision(False, f"regression_{label}", failed)
            if not verified_defect_closure:
                for label, vector in bounds.items():
                    if not any(vector[axis] > self._delta[axis] for axis in AXES):
                        self._misses += 1
                        return PromotionDecision(False, f"no_improvement_{label}")
            self._best = branch.candidate
            del self._branches[name]
            self._generation += 1
            self._misses = 0
            reason = (
                "verified_defect_closure" if verified_defect_closure else "promoted"
            )
            return PromotionDecision(True, reason)

    def evaluate_stop(
        self,
        *,
        unresolved_critical_defects: int,
        author_input_required: bool = False,
        negative_improvement: bool = False,
    ) -> StopDecision:
        """Stop for scientific gaps, resolution, measured decline, or saturation.

        Saturation counts consecutive completed, feasible comparisons without
        promotion. A negative lower bound alone does not prove a decline, so
        negative improvement is an explicit input from the evaluation process.
        """
        if (
            type(unresolved_critical_defects) is not int
            or unresolved_critical_defects < 0
        ):
            raise ValueError("Expected a nonnegative count of critical defects")
        if (
            type(author_input_required) is not bool
            or type(negative_improvement) is not bool
        ):
            raise TypeError("Stopping flags must be booleans")
        if author_input_required:
            return StopDecision(True, "author_input_required")
        if not unresolved_critical_defects:
            return StopDecision(True, "no_critical_defects")
        if negative_improvement:
            return StopDecision(True, "negative_improvement")
        with self._lock:
            if self._misses >= self._limit:
                return StopDecision(True, "saturation")
        return StopDecision(False, "continue")
