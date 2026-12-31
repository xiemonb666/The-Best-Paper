"""Project-scoped provider gateway, independent of the manuscript undo log."""

from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
import math
import re
import sqlite3
import tempfile
import threading
from collections.abc import Sequence
from contextlib import closing, contextmanager
from pathlib import Path
from typing import TypeVar
from uuid import uuid4

import httpx
from pydantic import BaseModel, ValidationError

from paperstudio.models import ModelRun, ProviderConsent
from paperstudio.storage._sqlite import configure_checkpoints, read_snapshot

from .base import (IMAGE_MIME, Budget, BudgetExceeded, ConsentRequired, ModelProvider, ProviderError,
                   Reply, RetryableError, RunCancelled, UsageEstimate)

T = TypeVar("T", bound=BaseModel)
_VALIDATION_OPTIONS = {"extra": "forbid"} if "extra" in inspect.signature(BaseModel.model_validate).parameters else {}

# Only these adapter errors may appear in project state or public exceptions.
_PUBLIC_ERRORS = frozenset({
    "invalid_output", "invalid_response", "invalid_configuration", "request_rejected",
    "missing_api_key", "codex_unavailable", "codex_failed", "ollama_cloud_not_disabled",
    "local_model_unverified",
})

# The v7 editorial pipeline requests independent reviews without an explicit
# evaluation ID. Keep the policy narrow so ordinary analysis stays cacheable.
_INDEPENDENT_REVIEW = re.compile(
    r"stage6_semantic_audit|stage4c_diagnosis_peer_review|isolated_per_edit_score_h[1-9][0-9]*"
)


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
    try:
        parsed = json.loads(raw, object_pairs_hook=_unique_object, parse_constant=_finite_number,
                            parse_float=_finite_number)
        if (not _VALIDATION_OPTIONS and isinstance(parsed, dict)
                and set(parsed) - set(model.model_json_schema().get("properties", {}))):
            raise ProviderError("invalid_output")
        try:
            return model.model_validate(parsed, strict=True, **_VALIDATION_OPTIONS)
        except ValidationError as exc:
            # JSON has no native dates, UUIDs, tuples, etc. Preserve Pydantic's
            # strict JSON handling for these exceptional schemas.
            if not any(e["type"] in {"date_type", "datetime_type", "time_type", "time_delta_type",
                                     "uuid_type", "tuple_type", "set_type", "frozen_set_type",
                                     "bytes_type", "is_instance_of"} for e in exc.errors(include_input=False)):
                raise
            return model.model_validate_json(raw, strict=True, **_VALIDATION_OPTIONS)
    except (TypeError, ValueError, RecursionError):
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


async def _wait_cancel(cancel: threading.Event | asyncio.Event):
    if isinstance(cancel, asyncio.Event):
        await cancel.wait()
    else:
        # threading.Event has no async subscription API. Avoid indefinitely
        # blocking executor threads when a request finishes without cancellation.
        while not cancel.is_set():
            await asyncio.sleep(0.25)


async def _cancellable(work, cancel):
    if cancel is None:
        return await work
    pending = asyncio.create_task(work)
    watcher = asyncio.create_task(_wait_cancel(cancel))
    try:
        done, _ = await asyncio.wait({pending, watcher}, return_when=asyncio.FIRST_COMPLETED)
        if watcher in done:
            watcher.result()
            raise RunCancelled("cancelled")
        _check_cancel(cancel)
        return await pending
    finally:
        watcher.cancel()
        pending.cancel()
        await asyncio.gather(pending, watcher, return_exceptions=True)


async def _dispatch(provider, prompt, layout, timeout, cancel, images) -> Reply:
    """Stop pending HTTP work or terminate the CLI on timeout or cancellation."""
    _check_cancel(cancel)
    kwargs = {"images": images} if images else {}
    async with asyncio.timeout(timeout):
        return await _cancellable(provider._generate(prompt, layout, timeout, **kwargs), cancel)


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
        with closing(sqlite3.connect(self.path, timeout=10, isolation_level=None)) as db, db:
            configure_checkpoints(db)
            db.executescript("""
                PRAGMA journal_mode=WAL;
                BEGIN IMMEDIATE;
                CREATE TABLE IF NOT EXISTS consent(
                    seq INTEGER PRIMARY KEY, scope TEXT NOT NULL, data TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS consent_scope ON consent(scope, seq);
                CREATE TABLE IF NOT EXISTS runs(
                    id TEXT PRIMARY KEY, data TEXT NOT NULL, requests INTEGER NOT NULL,
                    tokens INTEGER NOT NULL, cost REAL);
                CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY, result TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS usage_totals(
                    id INTEGER PRIMARY KEY CHECK(id=1), requests INTEGER NOT NULL,
                    tokens INTEGER NOT NULL, cost REAL NOT NULL, unpriced_api INTEGER NOT NULL);
                CREATE TRIGGER IF NOT EXISTS runs_insert AFTER INSERT ON runs BEGIN
                    UPDATE usage_totals SET requests=requests+NEW.requests, tokens=tokens+NEW.tokens,
                        cost=cost+COALESCE(NEW.cost,0),
                        unpriced_api=unpriced_api+(NEW.cost IS NULL AND json_extract(NEW.data,'$.tier')='EXTERNAL_API');
                END;
                CREATE TRIGGER IF NOT EXISTS runs_update AFTER UPDATE ON runs BEGIN
                    UPDATE usage_totals SET requests=requests+(NEW.requests-OLD.requests),
                        tokens=tokens+(NEW.tokens-OLD.tokens),
                        cost=cost+(COALESCE(NEW.cost,0)-COALESCE(OLD.cost,0)),
                        unpriced_api=unpriced_api+(NEW.cost IS NULL AND json_extract(NEW.data,'$.tier')='EXTERNAL_API')
                            -(OLD.cost IS NULL AND json_extract(OLD.data,'$.tier')='EXTERNAL_API');
                END;
            """)
            # One-time migration under the same write lock as trigger creation.
            if db.execute("SELECT 1 FROM usage_totals").fetchone() is None:
                db.execute("""
                    INSERT INTO usage_totals SELECT 1, COALESCE(SUM(requests),0), COALESCE(SUM(tokens),0),
                        COALESCE(SUM(cost),0),
                        COUNT(*) FILTER (WHERE cost IS NULL AND json_extract(data,'$.tier')='EXTERNAL_API')
                    FROM runs
                """)

    @contextmanager
    def _db(self, *, write=False):
        with closing(sqlite3.connect(self.path, timeout=10, isolation_level=None)) as db, db:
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

    @staticmethod
    def _consents(db: sqlite3.Connection) -> list[ProviderConsent]:
        return [ProviderConsent.model_validate_json(row[0])
                for row in db.execute("SELECT data FROM consent ORDER BY seq")]

    @staticmethod
    def _runs(db: sqlite3.Connection) -> list[ModelRun]:
        return [ModelRun.model_validate_json(row[0])
                for row in db.execute("SELECT data FROM runs ORDER BY rowid")]

    @classmethod
    def read_ledger(cls, project_dir: str | Path) -> tuple[list[ProviderConsent], list[ModelRun]]:
        """Read both lists at the same commit, without initializing or migrating a ledger."""
        path = Path(project_dir) / "provider.sqlite3"
        if not path.is_file():
            return [], []

        def read(db: sqlite3.Connection) -> tuple[list[ProviderConsent], list[ModelRun]]:
            # A first-time writer may still be creating the tables. An older
            # project can also lack the newer budget cache and its triggers.
            tables = {row[0] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('consent', 'runs')"
            )}
            return (cls._consents(db) if "consent" in tables else [],
                    cls._runs(db) if "runs" in tables else [])

        return read_snapshot(path, read)

    def consents(self) -> list[ProviderConsent]:
        return read_snapshot(self.path, self._consents)

    def runs(self) -> list[ModelRun]:
        return read_snapshot(self.path, self._runs)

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
            SELECT requests,tokens,cost,unpriced_api FROM usage_totals WHERE id=1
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
            cached = None if run.bypass_cache else db.execute(
                "SELECT result FROM cache WHERE key=?", (key,)
            ).fetchone()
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
            if output is not None and not run.bypass_cache:
                db.execute("INSERT OR REPLACE INTO cache VALUES(?,?)", (key, output))

    def run(self, provider: ModelProvider, *, task: str, prompt: str, schema: type[T],
            prompt_version: str = "1", timeout: float = 60, retries: int = 0,
            cancel: threading.Event | None = None, images: Sequence[str | Path] | None = None,
            bypass_cache: bool = False, evaluation_run_id: str | None = None) -> T:
        """Run synchronously. Either bypass_cache or an evaluation ID disables cache reads and writes."""
        return asyncio.run(self.run_async(provider, task=task, prompt=prompt, schema=schema,
                                          prompt_version=prompt_version, timeout=timeout,
                                          retries=retries, cancel=cancel, images=images,
                                          bypass_cache=bypass_cache, evaluation_run_id=evaluation_run_id))

    async def run_async(self, provider: ModelProvider, *, task: str, prompt: str, schema: type[T],
                        prompt_version: str = "1", timeout: float = 60, retries: int = 0,
                        cancel: threading.Event | asyncio.Event | None = None,
                        images: Sequence[str | Path] | None = None,
                        bypass_cache: bool = False, evaluation_run_id: str | None = None) -> T:
        """Each evaluation dispatches afresh, even when another attempt shares its ID."""
        if type(bypass_cache) is not bool:
            raise TypeError("bypass_cache requires a boolean")
        if evaluation_run_id is None and _INDEPENDENT_REVIEW.fullmatch(task):
            evaluation_run_id = uuid4().hex
        if evaluation_run_id is not None:
            if not isinstance(evaluation_run_id, str) or not evaluation_run_id.strip():
                raise ValueError("evaluation_run_id must be a nonempty string")
            bypass_cache = True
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
                                            retries, cancel, paths, digest, bypass_cache, evaluation_run_id)

    async def _run_attempts(self, provider, task, prompt, schema: type[T], prompt_version, timeout,
                            retries, cancel, images, digest, bypass_cache, evaluation_run_id) -> T:
        layout = _schema(schema)
        key = _sha(json.dumps([_scope(provider), digest, task, provider.model, prompt_version, layout,
                               provider.max_output_tokens, getattr(provider, "response_format", None)],
                              sort_keys=True))
        estimate = self.estimate(provider, prompt, schema)
        if images and provider.tier != "LOCAL_OFFLINE":
            # Use the same conservative byte reservation until transport metering arrives.
            estimate = provider.usage(estimate.input_tokens + sum(p.stat().st_size for p in images),
                                      estimate.output_tokens)
        for attempt in range(retries + 1):
            _check_cancel(cancel)
            run = ModelRun(provider=provider.name, tier=provider.tier, model=provider.model,
                           task=task, input_sha256=digest, prompt_version=prompt_version,
                           bypass_cache=bypass_cache, evaluation_run_id=evaluation_run_id)
            cached = self._reserve(provider, run, estimate, key, schema)
            if cached is not None:
                return cached
            retry = False
            retry_after = None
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
            except (RetryableError, httpx.NetworkError) as exc:
                error, retry = "temporarily_unavailable", True
                retry_after = getattr(exc, "retry_after", None)
            except ProviderError as exc:
                error = exc.code if exc.code in _PUBLIC_ERRORS else "provider_failed"
                if provider.name == "codex_cli" and error == "codex_failed":
                    stderr = exc.stderr
                elif provider.name == "ollama" and error == "ollama_cloud_not_disabled":
                    stderr = provider.disclosure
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
            delay = min(0.1 * 2 ** min(attempt, 5), 2)
            await _cancellable(asyncio.sleep(max(delay, retry_after or 0)), cancel)
