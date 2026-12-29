"""Project-scoped provider gateway, independent of the manuscript undo log."""

from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
import math
import sqlite3
import tempfile
import threading
from collections.abc import Sequence
from contextlib import closing, contextmanager, suppress
from pathlib import Path
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from paperstudio.models import ModelRun, ProviderConsent
from paperstudio.storage._sqlite import configure_checkpoints

from .base import (IMAGE_MIME, Budget, BudgetExceeded, ConsentRequired, ModelProvider, ProviderError,
                   Reply, RetryableError, RunCancelled, UsageEstimate)

T = TypeVar("T", bound=BaseModel)

# Only these adapter errors may appear in project state or public exceptions.
_PUBLIC_ERRORS = frozenset({
    "invalid_output", "invalid_response", "invalid_configuration", "request_rejected",
    "missing_api_key", "codex_unavailable", "codex_failed", "ollama_cloud_not_disabled",
    "local_model_unverified",
})


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _scope(provider: ModelProvider) -> str:
    # Preserve existing default scopes. Changes in network policy must not reuse
    # older consent or a judge result obtained with web search enabled.
    options = [key for key in ("trust_env", "disable_web_search") if getattr(provider, key, False)]
    return _sha(json.dumps([provider.name, provider.tier, provider.model, provider.endpoint, *options]))


def _schema(model: type[BaseModel]) -> dict:
    """Close Pydantic object schemas for providers that require structured outputs."""
    schema = model.model_json_schema()
    for item in (schema, *schema.get("$defs", {}).values()):
        if item.get("type") == "object" and "properties" in item:
            item["additionalProperties"] = False
            item["required"] = list(item["properties"])
    return schema


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate key")
    return data


def _finite_number(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("nonfinite number")
    return number


def _parse(model: type[T], raw: str) -> T:
    # Per-call extra= was added after Pydantic 2.0.
    opts = {"extra": "forbid"} if "extra" in inspect.signature(model.model_validate_json).parameters else {}
    try:
        parsed = json.loads(raw, object_pairs_hook=_unique_object, parse_constant=_finite_number,
                            parse_float=_finite_number)
        value = model.model_validate_json(raw, strict=True, **opts)
        if not opts and isinstance(parsed, dict) and set(parsed) - set(model.model_json_schema().get("properties", {})):
            raise ProviderError("invalid_output")
        return value
    except (TypeError, ValidationError, ValueError):
        raise ProviderError("invalid_output") from None


def _check_cancel(cancel: threading.Event | asyncio.Event | None):
    if cancel is not None and cancel.is_set():
        raise RunCancelled("cancelled")


@contextmanager
def _snapshot_images(images: Sequence[str | Path] | None):
    """Hash and dispatch the same private copies, including across retries."""
    if not images:
        yield (), []
        return
    paths, fingerprints = [], []
    with tempfile.TemporaryDirectory(prefix="paperstudio-images-") as directory:
        for source in images:
            path = Path(source)
            suffix = path.suffix.lower()
            if not path.is_file() or (suffix and suffix not in IMAGE_MIME):
                continue
            try:
                data = path.read_bytes()
            except OSError:
                raise ProviderError("image_unavailable") from None
            digest = hashlib.sha256(data).hexdigest()
            # Source objects are named by digest, without their original extension.
            if not suffix:
                if path.name != digest:
                    continue
                if data.startswith(b"\x89PNG\r\n\x1a\n"):
                    suffix = ".png"
                elif data.startswith(b"\xff\xd8\xff"):
                    suffix = ".jpg"
                else:
                    continue
            target = Path(directory) / f"image_{len(paths)}{suffix}"
            target.write_bytes(data)
            paths.append(target)
            fingerprints.append((IMAGE_MIME[suffix], digest))
        yield tuple(paths), fingerprints


async def _dispatch(provider, prompt, layout, timeout, cancel, images) -> Reply:
    """Stop pending HTTP work or terminate the CLI on timeout or cancellation."""
    _check_cancel(cancel)
    kwargs = {"images": images} if images else {}
    pending = asyncio.create_task(provider._generate(prompt, layout, timeout, **kwargs))
    try:
        async with asyncio.timeout(timeout):
            while cancel is not None and not pending.done():
                await asyncio.wait({pending}, timeout=0.05)
                _check_cancel(cancel)
            return await pending
    finally:
        if not pending.done():
            pending.cancel()
            with suppress(asyncio.CancelledError):
                await pending


class ProviderGateway:
    """Consent, cache and cost ledger for a single .paperproject directory.

    Budget limits are applied atomically before each attempt, including retries.
    Missing usage, timeouts and interrupted processes retain the reservation.
    Token and dollar limits use estimates, not a vendor-enforced billing cap.
    Cached *validated outputs* can contain manuscript text. Keep provider.sqlite3
    private just like project.sqlite3. The raw prompt and API key are not logged.
    """

    def __init__(self, project_dir: str | Path, *, budget: Budget | None = None):
        root = Path(project_dir)
        root.mkdir(parents=True, exist_ok=True)
        self.path = root / "provider.sqlite3"
        self.budget = budget or Budget()
        with closing(sqlite3.connect(self.path)) as db:
            configure_checkpoints(db)
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS consent(
                    seq INTEGER PRIMARY KEY, scope TEXT NOT NULL, data TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS consent_scope ON consent(scope, seq);
                CREATE TABLE IF NOT EXISTS runs(
                    id TEXT PRIMARY KEY, data TEXT NOT NULL, requests INTEGER NOT NULL,
                    tokens INTEGER NOT NULL, cost REAL);
                CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY, result TEXT NOT NULL);
            """)

    @contextmanager
    def _db(self, *, write=False):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            configure_checkpoints(db)
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db

    def set_consent(self, provider: ModelProvider, granted: bool) -> ProviderConsent:
        if type(granted) is not bool:
            raise TypeError("consent requires a boolean")
        consent = ProviderConsent(provider=provider.name, tier=provider.tier, model=provider.model,
                                  endpoint=provider.endpoint, granted=granted)
        with self._db(write=True) as db:
            db.execute("INSERT INTO consent(scope,data) VALUES(?,?)",
                       (_scope(provider), consent.model_dump_json()))
        return consent

    def consents(self) -> list[ProviderConsent]:
        with self._db() as db:
            return [ProviderConsent.model_validate_json(row[0])
                    for row in db.execute("SELECT data FROM consent ORDER BY seq")]

    def runs(self) -> list[ModelRun]:
        with self._db() as db:
            return [ModelRun.model_validate_json(row[0])
                    for row in db.execute("SELECT data FROM runs ORDER BY rowid")]

    @staticmethod
    def estimate(provider: ModelProvider, prompt: str, schema: type[BaseModel] | None = None) -> UsageEstimate:
        if provider.tier == "LOCAL_OFFLINE":
            return provider.usage(0, 0)
        # Conservative byte-based reservation plus framing and requested output.
        size = len(prompt.encode("utf-8")) + 64
        if schema:
            size += len(json.dumps(_schema(schema)))
        return provider.usage(size, provider.max_output_tokens)

    def _check_budget(self, db, provider: ModelProvider, estimate: UsageEstimate):
        limits = self.budget
        if provider.tier == "LOCAL_OFFLINE":
            return
        requests, tokens, cost, unknown = db.execute("""
            SELECT COALESCE(SUM(requests),0), COALESCE(SUM(tokens),0),
                   COALESCE(SUM(cost),0), COUNT(*)-COUNT(cost) FROM runs
        """).fetchone()
        if limits.max_requests is not None and requests >= limits.max_requests:
            raise BudgetExceeded("request_limit")
        if provider.tier == "EXTERNAL_CLI" and (limits.max_tokens is not None or limits.max_cost_usd is not None):
            # An agent may make multiple turns. No enforceable completion cap.
            raise BudgetExceeded("cli_usage_unbounded")
        if limits.max_tokens is not None and tokens + estimate.total_tokens > limits.max_tokens:
            raise BudgetExceeded("token_limit")
        if limits.max_cost_usd is not None:
            if unknown or estimate.cost_usd is None:
                raise BudgetExceeded("price_unknown")
            if cost + estimate.cost_usd > limits.max_cost_usd:
                raise BudgetExceeded("cost_limit")

    def _reserve(self, provider, run, estimate, key, schema):
        with self._db(write=True) as db:
            if provider.tier != "LOCAL_OFFLINE":
                row = db.execute("SELECT data FROM consent WHERE scope=? ORDER BY seq DESC LIMIT 1",
                                 (_scope(provider),)).fetchone()
                consent = ProviderConsent.model_validate_json(row[0]) if row else None
                if not consent or not consent.granted:
                    raise ConsentRequired(provider.disclosure)
                run.consent = consent.id
            cached = db.execute("SELECT result FROM cache WHERE key=?", (key,)).fetchone()
            if cached:
                result = _parse(schema, cached[0])
                run.status = "cached"
                run.usage = UsageEstimate(0, 0, 0.0).metadata(estimated=False)
                db.execute("INSERT INTO runs VALUES(?,?,0,0,0)", (run.id, run.model_dump_json()))
                return result
            self._check_budget(db, provider, estimate)
            run.usage = estimate.metadata(estimated=True)
            db.execute("INSERT INTO runs VALUES(?,?,?,?,?)",
                       (run.id, run.model_dump_json(), int(provider.tier != "LOCAL_OFFLINE"),
                        estimate.total_tokens, estimate.cost_usd))

    def _finish(self, run, key, output=None):
        with self._db(write=True) as db:
            db.execute("UPDATE runs SET data=?, tokens=?, cost=? WHERE id=?",
                       (run.model_dump_json(), run.usage["total_tokens"], run.usage.get("cost_usd"), run.id))
            if output is not None:
                db.execute("INSERT OR REPLACE INTO cache VALUES(?,?)", (key, output))

    def run(self, provider: ModelProvider, *, task: str, prompt: str, schema: type[T],
            prompt_version: str = "1", timeout: float = 60, retries: int = 0,
            cancel: threading.Event | None = None, images: Sequence[str | Path] | None = None) -> T:
        """Synchronous entry point. Inside an event loop use await run_async(...)."""
        return asyncio.run(self.run_async(provider, task=task, prompt=prompt, schema=schema,
                                          prompt_version=prompt_version, timeout=timeout,
                                          retries=retries, cancel=cancel, images=images))

    async def run_async(self, provider: ModelProvider, *, task: str, prompt: str, schema: type[T],
                        prompt_version: str = "1", timeout: float = 60, retries: int = 0,
                        cancel: threading.Event | asyncio.Event | None = None,
                        images: Sequence[str | Path] | None = None) -> T:
        if not math.isfinite(timeout) or timeout <= 0 or type(retries) is not int or retries < 0:
            raise ValueError("invalid timeout or retries")
        _check_cancel(cancel)
        with _snapshot_images(images) as (paths, fingerprints):
            digest = _sha(prompt)
            if fingerprints:
                # Separate multimodal fingerprints from every possible UTF-8 text prompt.
                payload = json.dumps([digest, fingerprints]).encode("ascii")
                digest = hashlib.sha256(b"\xff" + payload).hexdigest()
            return await self._run_attempts(provider, task, prompt, schema, prompt_version, timeout,
                                            retries, cancel, paths, digest)

    async def _run_attempts(self, provider, task, prompt, schema: type[T], prompt_version, timeout,
                            retries, cancel, images, digest) -> T:
        layout = _schema(schema)
        key = _sha(json.dumps([_scope(provider), digest, task, provider.model, prompt_version, layout],
                              sort_keys=True))
        estimate = self.estimate(provider, prompt, schema)
        if images and provider.tier != "LOCAL_OFFLINE":
            # Use the same conservative byte reservation until transport metering arrives.
            estimate = provider.usage(estimate.input_tokens + sum(p.stat().st_size for p in images),
                                      estimate.output_tokens)
        for attempt in range(retries + 1):
            _check_cancel(cancel)
            run = ModelRun(provider=provider.name, tier=provider.tier, model=provider.model,
                           task=task, input_sha256=digest, prompt_version=prompt_version)
            cached = self._reserve(provider, run, estimate, key, schema)
            if cached is not None:
                return cached
            retry = False
            stderr = ""
            try:
                reply = await _dispatch(provider, prompt, layout, timeout, cancel, images)
                if all(type(n) is int and 0 <= n < 2**62 for n in (reply.input_tokens, reply.output_tokens)):
                    run.usage = provider.usage(reply.input_tokens, reply.output_tokens).metadata(estimated=False)
                result = _parse(schema, reply.text)
                output = result.model_dump_json(by_alias=True)
            except (RunCancelled, asyncio.CancelledError):
                run.status, run.error = "cancelled", "cancelled"
                self._finish(run, key)
                raise
            except (TimeoutError, httpx.TimeoutException):
                error, retry = "timeout", True
            except (RetryableError, httpx.NetworkError):
                error, retry = "temporarily_unavailable", True
            except ProviderError as exc:
                error = exc.code if exc.code in _PUBLIC_ERRORS else "provider_failed"
                if provider.name == "codex_cli" and error == "codex_failed":
                    stderr = exc.stderr
            except Exception:
                error = "provider_failed"
            else:
                run.status = "success"
                self._finish(run, key, output)
                return result
            run.status, run.error = "failed", error
            self._finish(run, key)
            if not retry or attempt == retries:
                raise ProviderError(error, stderr=stderr) from None
            await asyncio.sleep(min(0.1 * 2 ** min(attempt, 5), 2))
