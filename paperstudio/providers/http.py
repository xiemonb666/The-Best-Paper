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

from .base import IMAGE_MIME, ModelProvider, ProviderError, Reply, RetryableError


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


def _count(data: dict, key: str) -> int | None:
    value = data.get(key)
    if value is not None and (type(value) is not int or not 0 <= value < 2**62):
        raise ProviderError("invalid_response")
    return value


async def _post(client: httpx.AsyncClient, path: str, body: dict, headers=None) -> dict:
    response = await client.post(path, json=body, headers=headers)
    if response.status_code in (408, 429, 500, 502, 503, 504):
        raise RetryableError("temporarily_unavailable", retry_after=_retry_after(response.headers.get("Retry-After")))
    if not response.is_success:
        raise ProviderError("request_rejected")
    try:
        payload = response.json()
    except (ValueError, RecursionError):
        raise ProviderError("invalid_response") from None
    if not isinstance(payload, dict) or "error" in payload:
        raise ProviderError("invalid_response")
    return payload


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
            metadata = await _post(client, "/api/show", {"model": self.model})
            if (not isinstance(metadata.get("model_info"), dict) or not metadata["model_info"]
                    or metadata.get("remote_model")
                    or metadata.get("remote_host") or metadata.get("remote")):
                raise ProviderError("local_model_unverified")
            data = await _post(client, "/api/generate", {
                "model": self.model, "prompt": prompt, "stream": False, "format": schema,
                **({"images": [data for _, data in _encoded(images)]} if images else {}),
                "options": {"num_predict": self.max_output_tokens},
            })
            return Reply(_text(data.get("response")), _count(data, "prompt_eval_count"), _count(data, "eval_count"))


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
            data = await _post(client, "/chat/completions", {
                "model": self.model, "messages": [{"role": "user", "content": [{"type": "text", "text": prompt}, *blocks] if blocks else prompt}],
                "response_format": fmt, limit: self.max_output_tokens,
            }, {"Authorization": "Bearer " + key} if key else {})
        usage = _object(data.get("usage", {}))
        message = _object(_objects(data.get("choices"))[0].get("message"))
        return Reply(_text(message.get("content")),
                     _count(usage, "prompt_tokens"), _count(usage, "completion_tokens"))


@dataclass(frozen=True)
class AnthropicProvider(_APIProvider):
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
            data = await _post(client, "/messages", {
                "model": self.model, "messages": [{"role": "user", "content": [{"type": "text", "text": prompt}, *blocks] if blocks else prompt}],
                "output_config": {"format": {"type": "json_schema", "schema": schema}},
                "max_tokens": self.max_output_tokens,
            }, {"x-api-key": self._key(), "anthropic-version": "2023-06-01"})
        usage = _object(data.get("usage", {}))
        text = "".join(_text(item.get("text")) for item in _objects(data.get("content"))
                       if _text(item.get("type")) == "text")
        return Reply(_text(text), _count(usage, "input_tokens"), _count(usage, "output_tokens"))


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
            data = await _post(client, path, {
                "contents": [{"parts": [{"text": prompt}, *blocks]}],
                "generationConfig": {"responseMimeType": "application/json",
                                     "responseJsonSchema": schema,
                                     "maxOutputTokens": self.max_output_tokens},
            }, {"x-goog-api-key": self._key()})
        usage = _object(data.get("usageMetadata", {}))
        content = _object(_objects(data.get("candidates"))[0].get("content"))
        parts = _objects(content.get("parts"))
        text = "".join(_text(p.get("text")) for p in parts if not p.get("thought"))
        outputs = _count(usage, "candidatesTokenCount")
        if outputs is not None:
            outputs += _count(usage, "thoughtsTokenCount") or 0
        return Reply(_text(text), _count(usage, "promptTokenCount"), outputs)
