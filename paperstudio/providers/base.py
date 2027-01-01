"""Provider contracts. Credentials and manuscript text never enter run metadata."""

from __future__ import annotations

import hashlib
import math
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

from paperstudio.models import ProviderTier


IMAGE_MIME = {".png": "image/png", ".jpeg": "image/jpeg", ".jpg": "image/jpeg", ".webp": "image/webp"}

LENGTH_STOPS = frozenset({
    "length", "truncated_length", "max_tokens", "max_output_tokens", "max_completion_tokens", "max_new_tokens",
    "model_context_window_exceeded", "context_length_exceeded", "token_limit", "token_limit_reached",
})
COMPLETE_STOPS = frozenset({"stop", "end_turn", "stop_sequence", "eos", "eos_token"})


def unique_object(pairs: list[tuple[str, object]]) -> dict:
    """Reject ambiguous transport metadata and generated JSON."""
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate key")
    return data


def finish_code(value: object) -> str | None:
    """Normalize transport codes without writing free-form diagnostics to the ledger."""
    code = value.strip().casefold() if isinstance(value, str) else ""
    if code in LENGTH_STOPS:
        return "length"
    if code in COMPLETE_STOPS or code in {
        "turn.completed", "cli_exit_0", "offline", "adapter_complete",
        "content_filter", "refusal", "safety", "error", "failed",
        "incomplete", "cancelled", "tool_calls", "tool_use", "pause_turn",
    }:
        return code
    return None


def is_truncated(finish_reason: object, error: object = None) -> bool:
    """Either terminal field can carry the only length signal in a provider receipt."""
    return error == "TRUNCATED_LENGTH" or finish_code(finish_reason) == "length"


def model_id(value: object) -> str | None:
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./:+@-]{0,255}", value):
        return value
    return None


def output_digest(text: str | None) -> str | None:
    if isinstance(text, str):
        try:
            return hashlib.sha256(text.encode("utf-8")).hexdigest()
        except UnicodeEncodeError:
            pass
    return None


def token_counts(usage: object, input_key: str = "input_tokens", output_key: str = "output_tokens", *,
                 total_key: str = "total_tokens", extra_inputs: tuple[str, ...] = (),
                 extra_outputs: tuple[str, ...] = ()) -> tuple[int | None, int | None, int | None, bool]:
    """Keep independently valid meter readings even when output validation fails."""
    invalid = not isinstance(usage, dict)

    def count(key: str, *extras: str) -> int | None:
        nonlocal invalid
        if not isinstance(usage, dict):
            return None
        values = [usage.get(key), *(usage.get(k) for k in extras)]
        if any(v is not None and (type(v) is not int or not 0 <= v < 2**62) for v in values):
            invalid = True
            return None
        if values[0] is None:
            return None
        total = sum(v for v in values if v is not None)
        if total >= 2**62:
            invalid = True
            return None
        return total

    inputs = count(input_key, *extra_inputs)
    outputs = count(output_key, *extra_outputs)
    total = count(total_key)
    known = (inputs or 0) + (outputs or 0)
    if total is not None and (total < known or (None not in (inputs, outputs) and total != known)):
        invalid = True
        total = None
    return inputs, outputs, total, invalid


class ProviderError(RuntimeError):
    """A public failure code, optionally accompanied by sanitized CLI diagnostics."""

    def __init__(self, code: str, *, stderr: str = "", input_tokens: int | None = None,
                 output_tokens: int | None = None, total_tokens: int | None = None,
                 finish_reason: str | None = None, returned_model: str | None = None,
                 output_sha256: str | None = None):
        super().__init__(code)
        self.code = code
        self.stderr = stderr
        # A vendor may bill a malformed or truncated completion.
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.total_tokens = total_tokens
        self.finish_reason = "length" if code == "TRUNCATED_LENGTH" else finish_code(finish_reason)
        self.returned_model = model_id(returned_model)
        self.output_sha256 = output_sha256 if (
            isinstance(output_sha256, str) and re.fullmatch(r"[a-f0-9]{64}", output_sha256)
        ) else None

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
    """A final adapter reply. Wire adapters supply their own verified terminal signal."""

    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    finish_reason: str | None = "adapter_complete"
    returned_model: str | None = None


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
        return Reply(prompt, 0, 0, finish_reason="offline")
