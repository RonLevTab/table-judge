"""A small client for SubQ's OpenAI-compatible API: streamed, patient, and it counts what it spends.

The key is read from SUBQ_API_KEY, or from the file named by SUBQ_ENV_FILE (default `.env`).
"""

from __future__ import annotations

import datetime as dt
import json
import os
import random
import threading
import time
from pathlib import Path

import httpx

BASE_URL = os.environ.get("SUBQ_BASE_URL", "https://api.subq.ai/v1")
MODEL = "subq-savant-1.4"
PRICE_PER_M = {"fresh": 0.10, "cached": 0.01, "output": 0.50}  # dollars, list price
PAID_FROM = dt.datetime(2026, 12, 14, 7, 59, tzinfo=dt.timezone.utc)  # end of the free period
BUDGET = float(os.environ.get("TABLEJUDGE_BUDGET", "1.90"))
LEDGER = Path("runs/ledger.jsonl")
TRACE = os.environ.get("TABLEJUDGE_TRACE") == "1"
RETRY_STATUS = {408, 409, 425, 429}
_ledger_lock = threading.Lock()


def load_key() -> str:
    if key := os.environ.get("SUBQ_API_KEY"):
        return key
    path = Path(os.environ.get("SUBQ_ENV_FILE", ".env"))
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            name, sep, value = line.strip().partition("=")
            if sep and name == "SUBQ_API_KEY" and (key := value.strip().strip('"').strip("'")):
                return key
    raise SubQError("no API key: copy .env.example to .env and put your SubQ key after SUBQ_API_KEY=")


def cost(usage: dict) -> float:
    cached = usage.get("cached_tokens", 0)
    fresh = usage.get("prompt_tokens", 0) - cached
    return (fresh * PRICE_PER_M["fresh"] + cached * PRICE_PER_M["cached"]
            + usage.get("completion_tokens", 0) * PRICE_PER_M["output"]) / 1e6


def paid_so_far() -> float:
    if not LEDGER.exists():
        return 0.0
    total = 0.0
    for line in LEDGER.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if dt.datetime.fromisoformat(row["at"]) >= PAID_FROM:
            total += row["cost"]
    return total


class SubQError(RuntimeError):
    pass


class SubQ:
    def __init__(self, attempts: int = 4, idle_s: float = 300, total_s: float = 2400):
        self.key = load_key()
        self.attempts, self.idle_s, self.total_s = attempts, idle_s, total_s

    def chat(self, messages: list[dict], *, tag: str, response_format: dict | None = None,
             tools: list | None = None, effort: str = "high", max_tokens: int = 48000,
             cache_key: str | None = None) -> dict:
        body: dict = {"model": MODEL, "messages": messages, "max_tokens": max_tokens,
                      "reasoning_effort": effort, "stream": True, "stream_options": {"include_usage": True}}
        if response_format:
            body["response_format"] = response_format
        if tools:
            body["tools"] = tools
        if cache_key:
            body["prompt_cache_key"] = cache_key
        problem = ""
        for attempt in range(1, self.attempts + 1):
            if dt.datetime.now(dt.timezone.utc) >= PAID_FROM and paid_so_far() >= BUDGET:
                raise SubQError(f"budget reached: ${paid_so_far():.2f} of paid use")
            started = time.monotonic()
            wait = min(90.0, 4.0 * 2 ** (attempt - 1))
            try:
                out = self._stream(body, started)
                out["seconds"] = round(time.monotonic() - started, 1)
                out["attempts"] = attempt
                self._note(tag, out)
                return out
            except SubQError:
                raise
            except _Retry as exc:
                problem = str(exc)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                problem = type(exc).__name__
            print(f"  [{tag}] attempt {attempt}: {problem}", flush=True)
            if attempt < self.attempts:
                time.sleep(wait * random.uniform(0.7, 1.3))
        raise SubQError(f"gave up after {self.attempts} attempts: {problem}")

    def _stream(self, body: dict, started: float) -> dict:
        # A very long game takes minutes to read before the first word comes back: wait longer for a longer request.
        size = sum(len(m.get("content") or "") for m in body["messages"])
        total_s = max(self.total_s, size / 3000)
        timeout = httpx.Timeout(max(self.idle_s, size / 10_000), connect=30.0, write=180.0)
        headers = {"Authorization": f"Bearer {self.key}", "User-Agent": "table-judge/0.1"}
        content: list[str] = []
        calls: dict[int, dict] = {}
        finish, usage, blank = None, {}, 0
        first, said, thought = None, 0, 0
        with httpx.stream("POST", f"{BASE_URL}/chat/completions", json=body, headers=headers,
                          timeout=timeout) as response:
            if response.status_code != 200:
                text = response.read().decode("utf-8", "replace")[:400].replace(self.key, "[redacted]")
                if response.status_code in RETRY_STATUS or response.status_code >= 500:
                    raise _Retry(f"HTTP {response.status_code}: {text[:160]}")
                raise SubQError(f"HTTP {response.status_code}: {text}")
            for line in response.iter_lines():
                if time.monotonic() - started > total_s:
                    raise _Retry("took too long")
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                chunk = json.loads(data)
                if "error" in chunk:
                    raise _Retry(f"stream error: {str(chunk['error'])[:160]}")
                if chunk.get("usage"):
                    usage = _usage(chunk["usage"])
                if first is None:
                    first = last = time.monotonic()
                    if TRACE:
                        print(f"    first chunk after {first - started:.0f}s", flush=True)
                for choice in chunk.get("choices") or []:
                    delta = choice.get("delta") or {}
                    thought += len(delta.get("reasoning") or delta.get("reasoning_content") or "")
                    said += len(delta.get("content") or "")
                    if TRACE and time.monotonic() - last > 20:
                        last = time.monotonic()
                        print(f"    {last - started:.0f}s: {thought} chars of reasoning, {said} of answer", flush=True)
                    if text := delta.get("content"):
                        content.append(text)
                        blank = blank + len(text) if not text.strip() else len(text) - len(text.rstrip())
                    for call in delta.get("tool_calls") or []:
                        slot = calls.setdefault(call.get("index", 0), {"id": "", "name": "", "arguments": ""})
                        slot["id"] = call.get("id") or slot["id"]
                        function = call.get("function") or {}
                        slot["name"] = function.get("name") or slot["name"]
                        slot["arguments"] += function.get("arguments") or ""
                    finish = choice.get("finish_reason") or finish
                if blank > 2000:  # JSON mode can fall into writing whitespace for ever
                    finish = "runaway"
                    break
        if finish is None:
            raise _Retry("stream ended early")
        return {"content": "".join(content), "tool_calls": [calls[i] for i in sorted(calls)],
                "finish": finish, "usage": usage}

    def _note(self, tag: str, out: dict) -> None:
        row = {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "tag": tag,
               **out["usage"], "seconds": out["seconds"], "finish": out["finish"], "cost": round(cost(out["usage"]), 6)}
        with _ledger_lock:
            LEDGER.parent.mkdir(exist_ok=True)
            with LEDGER.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")


class _Retry(Exception):
    pass


def _usage(u: dict) -> dict:
    return {
        "prompt_tokens": u.get("prompt_tokens") or 0,
        "cached_tokens": (u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0,
        "completion_tokens": u.get("completion_tokens") or 0,
        "reasoning_tokens": (u.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0,
    }
