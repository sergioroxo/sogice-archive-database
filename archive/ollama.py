"""Small Ollama HTTP client (standard library only).

The calls the pipeline needs:

* ``chat_json`` — one structured reading call. Output is constrained by a JSON
  schema (Ollama ``format``), output tokens are always capped (a 31B call once
  looped for 14 minutes in October) and "thinking" is switched off unless asked.
* ``chat_text`` — the same call with a plain-text reply, for verbatim
  transcription of a page image (``image_message``; a trial, docs/MODELS.md).
* ``embed`` — EmbeddingGemma 2 vectors for text, images and audio. Each input
  is a string or a ``media_input(...)`` object. Ollama does not accept video:
  embed sampled frames and the audio track instead.

Model names come from ``config/models.yaml``; callers pass them in.
Every call sends ``keep_alive`` (default 0) so a model is unloaded as soon as
it finishes: one resident model at a time on the Mac Studio.

A model kept loaded through a batch can grow: on 7 Dec 2026 the second stance
model (an MLX build) reached about 75 GB on the 64 GB Mac Studio after a few
hours of calls, and the machine was deep in swap. So a client given
``unload_above_gb`` asks after each call how much memory the model holds and,
past that limit, unloads it and waits until it is gone; the next call loads it
fresh. The answers do not change, only the memory (docs/MODELS.md).
"""
from __future__ import annotations

import base64
import json
import math
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Sequence

DEFAULT_NUM_PREDICT = 1024
DEFAULT_KEEP_ALIVE = 0


class OllamaError(RuntimeError):
    """The Ollama server could not be reached or returned an error."""


@dataclass
class ChatResult:
    data: Any                 # parsed JSON object, or None if the reply was not JSON
    text: str                 # raw reply text
    model: str
    seconds: float
    prompt_tokens: int | None
    output_tokens: int | None
    done_reason: str | None   # "stop", or "length" when the token cap was hit
    raw: dict = field(repr=False, default_factory=dict)

    @property
    def truncated(self) -> bool:
        return self.done_reason == "length"


@dataclass
class EmbedResult:
    vectors: list[list[float]]
    model: str
    seconds: float
    raw: dict = field(repr=False, default_factory=dict)


def media_input(*, text: str | None = None, image: bytes | None = None,
                audio: bytes | None = None) -> dict:
    """One multimodal embedding input: any of text, image bytes, audio bytes."""
    item: dict[str, str] = {}
    if text is not None:
        item["text"] = text
    if image is not None:
        item["image"] = base64.b64encode(image).decode("ascii")
    if audio is not None:
        item["audio"] = base64.b64encode(audio).decode("ascii")
    if not item:
        raise ValueError("media_input needs text, image or audio")
    return item


def image_message(text: str, images: Sequence[bytes]) -> dict:
    """One user chat message with page images (PNG or JPEG bytes) for a vision model."""
    if not images:
        raise ValueError("image_message needs at least one image")
    return {"role": "user", "content": text,
            "images": [base64.b64encode(image).decode("ascii") for image in images]}


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    if len(a) != len(b):
        raise ValueError(f"vector lengths differ: {len(a)} != {len(b)}")
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def server_version(client) -> str | None:
    """The Ollama server's version, asked at the start of each model run and stored in its inputs: the server
    updates itself, and a run's results can depend on it. None for a stand-in client or a server that does
    not answer (the run's own calls will then fail and say so)."""
    if not getattr(client, "base_url", None) or not callable(getattr(client, "version", None)):
        return None
    try:
        return client.version() or None
    except Exception:          # noqa: BLE001 - a missing version never stops a run
        return None


class OllamaClient:
    def __init__(self, base_url: str, timeout_seconds: float = 600, *,
                 unload_above_gb: float | None = None, unload_wait_seconds: float = 120):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout_seconds
        self.unload_above_gb = unload_above_gb
        self.unload_wait_seconds = unload_wait_seconds
        self.memory_unloads: list[dict] = []   # each unload for memory: model, gb, gone

    # -- transport ---------------------------------------------------------

    def _request(self, path: str, body: dict | None = None, *, timeout: float | None = None) -> dict:
        url = self.base_url + path
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(
            url, data=data, method="GET" if body is None else "POST",
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=timeout or self.timeout) as response:
                payload = response.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:500]
            try:
                detail = json.loads(detail).get("error", detail)
            except (ValueError, AttributeError):
                pass
            raise OllamaError(f"{path}: HTTP {exc.code}: {detail}") from None
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            raise OllamaError(f"{path}: cannot reach {self.base_url}: {exc}") from None
        try:
            return json.loads(payload)
        except ValueError:
            raise OllamaError(f"{path}: reply is not JSON: {payload[:200]!r}") from None

    # -- server ------------------------------------------------------------

    def version(self) -> str:
        return str(self._request("/api/version", timeout=10).get("version", ""))

    def tags(self) -> dict[str, str]:
        """Installed models: name -> digest."""
        models = self._request("/api/tags", timeout=10).get("models", [])
        return {m["name"]: m.get("digest", "") for m in models}

    def show(self, model: str) -> dict:
        return self._request("/api/show", {"model": model}, timeout=30)

    def loaded(self) -> list[str]:
        return [m["name"] for m in self._request("/api/ps", timeout=10).get("models", [])]

    def held_gb(self, model: str) -> float | None:
        """How much memory the server holds for a loaded model, in GB; None if it is not loaded."""
        for m in self._request("/api/ps", timeout=10).get("models", []):
            if model in (m.get("name"), m.get("model")):
                return max(m.get("size") or 0, m.get("size_vram") or 0) / 1e9
        return None

    def _mind_memory(self, model: str) -> None:
        """After a call: past the limit, unload the model and wait until the server has let it go.
        Never fails the call it follows."""
        if not self.unload_above_gb:
            return
        try:
            gb = self.held_gb(model)
            if gb is None or gb <= self.unload_above_gb:
                return
            self.unload(model)
            deadline = time.monotonic() + self.unload_wait_seconds
            gone = False
            while time.monotonic() < deadline:
                if self.held_gb(model) is None:
                    gone = True
                    break
                time.sleep(1)
        except OllamaError as exc:
            print(f"ollama: could not check or free {model}'s memory: {exc}", file=sys.stderr, flush=True)
            return
        self.memory_unloads.append({"model": model, "gb": round(gb, 1), "gone": gone})
        print(f"ollama: {model} held {gb:.1f} GB (limit {self.unload_above_gb:g}); unloaded"
              + ("" if gone else f", still listed after {self.unload_wait_seconds:g} s"), file=sys.stderr, flush=True)

    # -- calls -------------------------------------------------------------

    def chat_json(self, model: str, messages: list[dict], *, schema: dict | None = None,
                  temperature: float | None = 0, num_predict: int = DEFAULT_NUM_PREDICT,
                  num_ctx: int | None = None, think: bool | str | None = False,
                  keep_alive: int | str = DEFAULT_KEEP_ALIVE) -> ChatResult:
        """One non-streaming chat call whose reply must be JSON.

        ``schema`` constrains the reply; without it Ollama's plain JSON mode is
        used. ``think=None`` leaves the model's thinking setting alone (for
        models without that capability); a level ("low", "medium", "high") is
        for models that always reason (gpt-oss ignores ``False``).
        """
        return self._chat(model, messages, schema if schema is not None else "json",
                          temperature=temperature, num_predict=num_predict, num_ctx=num_ctx,
                          think=think, keep_alive=keep_alive, parse=True)

    def chat_text(self, model: str, messages: list[dict], *, temperature: float | None = 0,
                  num_predict: int = DEFAULT_NUM_PREDICT, num_ctx: int | None = None,
                  think: bool | str | None = False,
                  keep_alive: int | str = DEFAULT_KEEP_ALIVE) -> ChatResult:
        """One non-streaming chat call with a free-text reply (``data`` is None)."""
        return self._chat(model, messages, None, temperature=temperature, num_predict=num_predict,
                          num_ctx=num_ctx, think=think, keep_alive=keep_alive, parse=False)

    def _chat(self, model: str, messages: list[dict], fmt: Any, *, temperature: float | None,
              num_predict: int, num_ctx: int | None, think: bool | str | None,
              keep_alive: int | str, parse: bool) -> ChatResult:
        if num_predict <= 0:
            raise ValueError("num_predict must be positive: output is always capped")
        options: dict[str, Any] = {"num_predict": num_predict}
        if temperature is not None:
            options["temperature"] = temperature
        if num_ctx is not None:
            options["num_ctx"] = num_ctx
        body: dict[str, Any] = {
            "model": model, "messages": messages, "stream": False,
            "options": options, "keep_alive": keep_alive,
        }
        if fmt is not None:
            body["format"] = fmt
        if think is not None:
            body["think"] = think
        started = time.monotonic()
        reply = self._request("/api/chat", body)
        seconds = time.monotonic() - started
        self._mind_memory(model)
        text = (reply.get("message") or {}).get("content", "")
        data = None
        if parse:
            try:
                data = json.loads(text)
            except ValueError:
                data = None
        return ChatResult(
            data=data, text=text, model=reply.get("model", model), seconds=seconds,
            prompt_tokens=reply.get("prompt_eval_count"), output_tokens=reply.get("eval_count"),
            done_reason=reply.get("done_reason"), raw=reply)

    def embed(self, model: str, inputs: Sequence[str | dict], *,
              keep_alive: int | str = DEFAULT_KEEP_ALIVE, truncate: bool = False) -> EmbedResult:
        """Embed a batch. Raises if the server returns a different number of vectors.

        ``truncate`` defaults to False: an over-long input is an error, not a
        silently shortened vector.
        """
        if not inputs:
            raise ValueError("embed needs at least one input")
        body = {"model": model, "input": list(inputs), "keep_alive": keep_alive,
                "truncate": truncate}
        started = time.monotonic()
        reply = self._request("/api/embed", body)
        seconds = time.monotonic() - started
        self._mind_memory(model)
        vectors = reply.get("embeddings") or []
        if len(vectors) != len(inputs):
            raise OllamaError(
                f"/api/embed: sent {len(inputs)} inputs, got {len(vectors)} vectors "
                "(the server may not accept this input type)")
        return EmbedResult(vectors=vectors, model=reply.get("model", model),
                           seconds=seconds, raw=reply)

    def unload(self, model: str) -> None:
        """Ask the server to drop a model from memory now."""
        self._request("/api/generate", {"model": model, "keep_alive": 0}, timeout=60)
