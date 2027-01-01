"""HTTP transports with explicit destinations, opt-in proxy settings and no redirects."""

from __future__ import annotations

import base64
import json
import math
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import ClassVar, Literal
from urllib.parse import quote

import httpx

from .base import (COMPLETE_STOPS, IMAGE_MIME, ModelProvider, ProviderError, Reply, RetryableError,
                   finish_code, model_id, output_digest, token_counts, unique_object)


def _encoded(images: tuple[Path, ...]):
    for image in images:
        mime = IMAGE_MIME.get(image.suffix.lower())
        if mime and image.is_file():
            yield mime, base64.b64encode(image.read_bytes()).decode("ascii")


def _destination(url: str, *, local: bool) -> str:
    parsed = httpx.URL(url)
    if parsed.userinfo or parsed.query or parsed.fragment or not parsed.host or "\\" in url:
        raise ValueError("invalid provider URL")
    if parsed.host == "localhost":
        parsed = parsed.copy_with(host="127.0.0.1")
    loopback = parsed.host in ("127.0.0.1", "::1")
    if local and (not loopback or parsed.path != "/"):
        raise ValueError("Ollama requires a loopback origin")
    if parsed.scheme != "https" and not (loopback and parsed.scheme == "http"):
        raise ValueError("remote provider must use HTTPS")
    return str(parsed).rstrip("/")


def _retry_after(header: str | None) -> float | None:
    if not header:
        return None
    try:
        seconds = float(header)
    except ValueError:
        try:
            seconds = (parsedate_to_datetime(header) - datetime.now(timezone.utc)).total_seconds()
        except (ValueError, TypeError, OverflowError):
            return None
    return min(seconds, 30.0) if math.isfinite(seconds) and seconds >= 0 else None


def _objects(items) -> list[dict]:
    if not isinstance(items, list) or not items or not all(isinstance(item, dict) for item in items):
        raise ProviderError("invalid_response")
    return items


def _object(item) -> dict:
    if not isinstance(item, dict):
        raise ProviderError("invalid_response")
    return item


def _text(value) -> str:
    if not isinstance(value, str) or not value:
        raise ProviderError("invalid_response")
    return value


def _envelopes(data: dict):
    """Walk transport objects only. Never parse generated text as metadata."""
    envelopes = [data]
    for item in envelopes:
        yield item
        for key in ("choices", "candidates", "message", "content", "parts", "output", "delta",
                    "incomplete_details", "error", "usage", "usageMetadata"):
            child = item.get(key)
            if isinstance(child, dict):
                envelopes.append(child)
            elif isinstance(child, list):
                envelopes.extend(x for x in child if isinstance(x, dict))


_STOP_FIELDS = ("finish_reason", "finishReason", "done_reason", "stop_reason", "native_finish_reason")


def _truncated(item: dict, *, failed_request: bool = False) -> bool:
    if item.get("truncated") is True or any(finish_code(item.get(k)) == "length" for k in _STOP_FIELDS):
        return True
    # A rejected input can exceed the context window before generation even starts.
    # On an HTTP failure require an explicit truncation code or completion signal.
    codes = (item.get(k) for k in ("reason", "code", "type", "error", "status", "incomplete_details"))
    return any(code == "TRUNCATED_LENGTH" or (not failed_request and finish_code(code) == "length") for code in codes)


def _check_completion(data: dict, protocol: str | None = None) -> str | None:
    """Require the transport's own terminal signal on every candidate."""
    reasons = set()
    invalid = False
    for item in _envelopes(data):
        if _truncated(item):
            raise ProviderError("TRUNCATED_LENGTH")
        for key in _STOP_FIELDS:
            if key not in item:
                continue
            value = item[key]
            if key == "stop_reason" and "finish_reason" in item and (value is None or type(value) is int):
                # Some compatible servers additionally report a matched token id.
                continue
            reasons.add(finish_code(value))
        status = item.get("status", "completed")
        if (not isinstance(status, str)
                or status.strip().casefold() not in {"completed", "complete", "success", "succeeded", "ok", "done"}
                or item.get("done", True) is not True or item.get("success", True) is not True
                or item.get("error") is not None or item.get("incomplete_details") is not None
                or item.get("refusal") or item.get("type") in ("refusal", "error")
                or item.get("truncated") or item.get("incomplete")):
            invalid = True
    feedback = data.get("promptFeedback")
    reason = next(iter(reasons)) if len(reasons) == 1 else None
    if protocol == "chat":
        signals = [c.get("finish_reason") for c in _objects(data.get("choices"))]
        allowed = {"stop", "eos", "eos_token"}
    elif protocol == "gemini":
        signals = [c.get("finishReason") for c in _objects(data.get("candidates"))]
        allowed = {"stop"}
    elif protocol == "anthropic":
        signals, allowed = [data.get("stop_reason")], {"end_turn", "stop_sequence"}
    elif protocol == "ollama":
        signals, allowed = [data.get("done_reason")], {"stop"}
        invalid |= data.get("done") is not True
    else:
        # Ollama /api/show is a metadata lookup, not a generation.
        signals, allowed = [], COMPLETE_STOPS
    if (invalid or (isinstance(feedback, dict) and feedback.get("blockReason"))
            or ((protocol or reasons) and reason not in allowed)
            or any(finish_code(signal) != reason for signal in signals)):
        raise ProviderError("invalid_response", finish_reason=reason)
    return reason


def _response_text(data: dict, protocol: str) -> str:
    if protocol == "chat":
        message = _object(_objects(data.get("choices"))[0].get("message"))
        return _text(message.get("content"))
    if protocol == "gemini":
        content = _object(_objects(data.get("candidates"))[0].get("content"))
        return _text("".join(_text(p.get("text")) for p in _objects(content.get("parts"))
                             if not p.get("thought")))
    if protocol == "anthropic":
        return _text("".join(_text(item.get("text")) for item in _objects(data.get("content"))
                             if _text(item.get("type")) == "text"))
    return _text(data.get("response"))


def _metered(data: dict, partial: bool, protocol: str, usage, input_key: str, output_key: str, *,
             total_key: str = "total_tokens", extra_inputs: tuple[str, ...] = (),
             extra_outputs: tuple[str, ...] = ()) -> Reply:
    inputs, outputs, total, invalid = token_counts(
        usage, input_key, output_key, total_key=total_key, extra_inputs=extra_inputs, extra_outputs=extra_outputs,
    )
    model = model_id(data.get("modelVersion") or data.get("model") or data.get("model_version"))
    reason = None
    try:
        text = _response_text(data, protocol)
    except ProviderError:
        text = None
    try:
        reason = _check_completion(data, protocol)
        if partial or invalid or text is None:
            raise ProviderError("invalid_response")
        return Reply(text, inputs, outputs, total, reason, model)
    except ProviderError as exc:
        raise ProviderError(exc.code, input_tokens=inputs, output_tokens=outputs, total_tokens=total,
                            finish_reason=exc.finish_reason or reason, returned_model=model,
                            output_sha256=output_digest(text)) from None


async def _post(client: httpx.AsyncClient, path: str, body: dict, headers=None) -> tuple[dict, bool]:
    response = await client.post(path, json=body, headers=headers)
    try:
        payload = response.json(object_pairs_hook=unique_object)
    except (ValueError, RecursionError):
        payload = None
    if not response.is_success and isinstance(payload, dict) and any(
        _truncated(item, failed_request=True) for item in _envelopes(payload)
    ):
        # Preserve metering through the protocol parser. Never retry or accept a truncated output.
        return payload, True
    if response.status_code in (408, 429, 500, 502, 503, 504):
        raise RetryableError("temporarily_unavailable", retry_after=_retry_after(response.headers.get("Retry-After")))
    if not response.is_success:
        if path == "/messages" and "max_tokens" not in body and response.status_code in (400, 422):
            if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
                message = str(payload["error"].get("message", "")).casefold()
                if "max_tokens" in message and ("required" in message or "missing" in message):
                    raise ProviderError("output_limit_required")
        raise ProviderError("request_rejected")
    if not isinstance(payload, dict):
        raise ProviderError("invalid_response")
    return payload, response.status_code == 206 or "Content-Range" in response.headers


def _client(base_url: str, timeout: float, *, trust_env: bool = False) -> httpx.AsyncClient:
    # Local models must stay on loopback even when NO_PROXY is unset.
    remote = httpx.URL(base_url).host not in ("127.0.0.1", "::1", "localhost")
    return httpx.AsyncClient(base_url=base_url, timeout=timeout, trust_env=remote and trust_env,
                             follow_redirects=False)


@dataclass(frozen=True)
class OllamaProvider(ModelProvider):
    """Use a trusted local Ollama daemon started with OLLAMA_NO_CLOUD=1.

    A client environment variable alone cannot change a running daemon. Check
    model metadata before sending a prompt and reject remote aliases as well.
    """

    base_url: str = "http://127.0.0.1:11434"
    tier = "LOCAL_MODEL"
    name = "ollama"
    disclosure = "Sends text and optional images to local Ollama. Start the daemon with OLLAMA_NO_CLOUD=1."

    def __post_init__(self):
        super().__post_init__()
        object.__setattr__(self, "base_url", _destination(self.base_url, local=True))
        if "cloud" in self.model.lower():
            raise ValueError("cloud model not permitted for local execution")

    @property
    def endpoint(self) -> str:
        return self.base_url

    async def _generate(self, prompt: str, schema: dict, timeout: float, *,
                        images: tuple[Path, ...] = ()) -> Reply:
        if os.getenv("OLLAMA_NO_CLOUD") != "1":
            raise ProviderError("ollama_cloud_not_disabled", stderr=self.disclosure)
        async with _client(self.base_url, timeout) as client:
            metadata, partial = await _post(client, "/api/show", {"model": self.model})
            _check_completion(metadata)
            if partial:
                raise ProviderError("invalid_response")
            if (not isinstance(metadata.get("model_info"), dict) or not metadata["model_info"]
                    or metadata.get("remote_model")
                    or metadata.get("remote_host") or metadata.get("remote")):
                raise ProviderError("local_model_unverified")
            data, partial = await _post(client, "/api/generate", {
                "model": self.model, "prompt": prompt, "stream": False, "format": schema,
                **({"images": [data for _, data in _encoded(images)]} if images else {}),
                **({"options": {"num_predict": self.max_output_tokens}} if self.max_output_tokens is not None else {}),
            })
            return _metered(data, partial, "ollama", data, "prompt_eval_count", "eval_count")


@dataclass(frozen=True)
class _APIProvider(ModelProvider):
    base_url: str = ""
    api_key: str | None = field(default=None, repr=False)
    key_env: str | None = None
    trust_env: bool = field(default=False, kw_only=True)
    default_keys: ClassVar[dict[str, str]]
    tier = "EXTERNAL_API"
    disclosure = "Sends text, optional images and output schema to an external API. Token charges may apply."

    def __post_init__(self):
        super().__post_init__()
        if type(self.trust_env) is not bool:
            raise ValueError("trust_env must be a boolean")
        object.__setattr__(self, "base_url", _destination(self.base_url, local=False))

    @property
    def endpoint(self) -> str:
        return self.base_url

    def _key(self) -> str:
        # A custom endpoint must never silently inherit another vendor's key.
        host = httpx.URL(self.base_url).host
        env = self.key_env or self.default_keys.get(host)
        key = self.api_key or (os.getenv(env) if env else None)
        if not key and (env or host not in ("127.0.0.1", "::1")):
            raise ProviderError("missing_api_key")
        return key or ""


@dataclass(frozen=True)
class OpenAICompatProvider(_APIProvider):
    """Chat completions. Choose json_object for servers without JSON Schema."""

    base_url: str = "https://api.openai.com/v1"
    response_format: Literal["json_schema", "json_object"] | None = None
    name = "openai_compat"
    default_keys = {"api.openai.com": "OPENAI_API_KEY", "api.deepseek.com": "DEEPSEEK_API_KEY",
                    "openrouter.ai": "OPENROUTER_API_KEY"}

    async def _generate(self, prompt: str, schema: dict, timeout: float, *,
                        images: tuple[Path, ...] = ()) -> Reply:
        key = self._key()
        host = httpx.URL(self.base_url).host
        mode = self.response_format or ("json_object" if host == "api.deepseek.com" else "json_schema")
        if mode == "json_object":
            fmt = {"type": mode}
            prompt = f"Respond with a JSON object matching {json.dumps(schema)}.\n{prompt}"
        elif mode == "json_schema":
            fmt = {"type": mode, "json_schema": {"name": "result", "schema": schema, "strict": True}}
        else:
            raise ProviderError("invalid_configuration")
        blocks = [
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{data}"}}
            for mime, data in _encoded(images)
        ]
        limit = "max_completion_tokens" if host == "api.openai.com" else "max_tokens"
        async with _client(self.base_url, timeout, trust_env=self.trust_env) as client:
            data, partial = await _post(client, "/chat/completions", {
                "model": self.model, "messages": [{"role": "user", "content": [{"type": "text", "text": prompt}, *blocks] if blocks else prompt}],
                "response_format": fmt,
                **({limit: self.max_output_tokens} if self.max_output_tokens is not None else {}),
            }, {"Authorization": "Bearer " + key} if key else {})
        return _metered(data, partial, "chat", data.get("usage", {}), "prompt_tokens", "completion_tokens")


@dataclass(frozen=True)
class AnthropicProvider(_APIProvider):
    """Set max_output_tokens explicitly for endpoints that require max_tokens."""

    base_url: str = "https://api.anthropic.com/v1"
    name = "anthropic"
    default_keys = {"api.anthropic.com": "ANTHROPIC_API_KEY"}

    async def _generate(self, prompt: str, schema: dict, timeout: float, *,
                        images: tuple[Path, ...] = ()) -> Reply:
        blocks = [
            {"type": "image", "source": {"type": "base64", "media_type": mime, "data": data}}
            for mime, data in _encoded(images)
        ]
        async with _client(self.base_url, timeout, trust_env=self.trust_env) as client:
            data, partial = await _post(client, "/messages", {
                "model": self.model, "messages": [{"role": "user", "content": [{"type": "text", "text": prompt}, *blocks] if blocks else prompt}],
                "output_config": {"format": {"type": "json_schema", "schema": schema}},
                **({"max_tokens": self.max_output_tokens} if self.max_output_tokens is not None else {}),
            }, {"x-api-key": self._key(), "anthropic-version": "2023-06-01"})
        return _metered(data, partial, "anthropic", data.get("usage", {}), "input_tokens", "output_tokens",
                        extra_inputs=("cache_creation_input_tokens", "cache_read_input_tokens"))


@dataclass(frozen=True)
class GeminiProvider(_APIProvider):
    base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    name = "gemini"
    default_keys = {"generativelanguage.googleapis.com": "GEMINI_API_KEY"}

    async def _generate(self, prompt: str, schema: dict, timeout: float, *,
                        images: tuple[Path, ...] = ()) -> Reply:
        blocks = [{"inlineData": {"mimeType": mime, "data": data}} for mime, data in _encoded(images)]
        path = "/models/" + quote(self.model, safe="") + ":generateContent"
        async with _client(self.base_url, timeout, trust_env=self.trust_env) as client:
            data, partial = await _post(client, path, {
                "contents": [{"parts": [{"text": prompt}, *blocks]}],
                "generationConfig": {"responseMimeType": "application/json",
                                     "responseJsonSchema": schema,
                                     **({"maxOutputTokens": self.max_output_tokens}
                                        if self.max_output_tokens is not None else {})},
            }, {"x-goog-api-key": self._key()})
        return _metered(data, partial, "gemini", data.get("usageMetadata", {}),
                        "promptTokenCount", "candidatesTokenCount", total_key="totalTokenCount",
                        extra_inputs=("toolUsePromptTokenCount",), extra_outputs=("thoughtsTokenCount",))
