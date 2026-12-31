"""Provider contracts. Credentials and manuscript text never enter run metadata."""

from __future__ import annotations

import math
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

from paperstudio.models import ProviderTier


IMAGE_MIME = {".png": "image/png", ".jpeg": "image/jpeg", ".jpg": "image/jpeg", ".webp": "image/webp"}


class ProviderError(RuntimeError):
    """A public failure code, optionally accompanied by sanitized CLI diagnostics."""

    def __init__(self, code: str, *, stderr: str = "", input_tokens: int | None = None,
                 output_tokens: int | None = None, total_tokens: int | None = None):
        super().__init__(code)
        self.code = code
        self.stderr = stderr
        # A vendor may bill a malformed or truncated completion.
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.total_tokens = total_tokens

    def __str__(self) -> str:
        return f"{self.code}: {self.stderr}" if self.stderr else self.code


class ConsentRequired(ProviderError):
    pass


class BudgetExceeded(ProviderError):
    pass


class RunCancelled(ProviderError):
    pass


class RetryableError(ProviderError):
    def __init__(self, code: str, *, retry_after: float | None = None, stderr: str = ""):
        super().__init__(code, stderr=stderr)
        self.retry_after = retry_after


def _nonnegative(value: float | None) -> None:
    if value is not None and (type(value) not in (float, int) or not math.isfinite(value) or value < 0):
        raise ValueError("expected a nonnegative finite amount")


@dataclass(frozen=True)
class Budget:
    """Cumulative project limits across all attempts, including outstanding reservations."""

    max_tokens: int | None = None
    max_cost_usd: float | None = None
    max_requests: int | None = None

    def __post_init__(self):
        for count in (self.max_tokens, self.max_requests):
            if count is not None and (type(count) is not int or count < 0):
                raise ValueError("invalid budget count")
        _nonnegative(self.max_cost_usd)


@dataclass(frozen=True)
class UsageEstimate:
    input_tokens: int
    output_tokens: int
    cost_usd: float | None

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def metadata(self, *, estimated: bool) -> dict[str, int | float]:
        usage = dict(input_tokens=self.input_tokens, output_tokens=self.output_tokens,
                     total_tokens=self.total_tokens, estimated=int(estimated))
        if self.cost_usd is not None:
            usage["cost_usd"] = self.cost_usd
        return usage


@dataclass(frozen=True)
class Reply:
    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None


@dataclass(frozen=True)
class ModelProvider(ABC):
    """Immutable provider configuration, scoped to one model and destination.

    Use ProviderGateway.run or run_async for all requests. The protected adapter
    method is solely the transport boundary, after consent and budget checks.
    """

    model: str
    max_output_tokens: int | None = None
    input_usd_per_million: float | None = None
    output_usd_per_million: float | None = None
    name: ClassVar[str]
    tier: ClassVar[ProviderTier]
    disclosure: ClassVar[str]

    def __post_init__(self):
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./:+@-]*", self.model) or ".." in self.model:
            raise ValueError("invalid model identifier")
        if self.max_output_tokens is not None and (
            type(self.max_output_tokens) is not int or self.max_output_tokens < 1
        ):
            raise ValueError("invalid output limit")
        _nonnegative(self.input_usd_per_million)
        _nonnegative(self.output_usd_per_million)

    @property
    def endpoint(self) -> str:
        return ""

    def usage(self, inputs: int, outputs: int) -> UsageEstimate:
        price = None
        if self.tier in ("LOCAL_MODEL", "LOCAL_OFFLINE"):
            price = 0.0
        elif self.input_usd_per_million is not None and self.output_usd_per_million is not None:
            price = (inputs * self.input_usd_per_million + outputs * self.output_usd_per_million) / 1e6
        return UsageEstimate(inputs, outputs, price)

    @abstractmethod
    async def _generate(self, prompt: str, schema: dict, timeout: float, *,
                        images: tuple[Path, ...] = ()) -> Reply:
        """Return raw JSON plus optional metering. Never implement a provider fallback."""


@dataclass(frozen=True)
class OfflineProvider(ModelProvider):
    """Validate locally computed JSON supplied as prompt without invoking a model."""

    model: str = "offline"
    name = "offline"
    tier = "LOCAL_OFFLINE"
    disclosure = "No network or model execution. Accepts locally computed JSON."

    async def _generate(self, prompt: str, schema: dict, timeout: float, *,
                        images: tuple[Path, ...] = ()) -> Reply:
        return Reply(prompt, 0, 0)
