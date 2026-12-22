"""Claude client with a disk cache.

Every request is stored under its hash with the response, token counts and latency. Running
the evaluation again replays the cache, so scores can be checked by anyone without an API key
and without paying for the calls a second time.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path


class MissingResponse(RuntimeError):
    """Raised in offline mode when a request is not in the cache."""


def request_key(kwargs: dict) -> str:
    blob = json.dumps(kwargs, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class ClaudeClient:
    def __init__(self, cache_dir: str | Path | None = None, offline: bool = False, api_client=None):
        self.cache_dir = Path(cache_dir) if cache_dir else None
        if self.cache_dir:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.offline = offline
        self._client = api_client

    def _api(self):
        if self._client is None:
            import anthropic

            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise RuntimeError("ANTHROPIC_API_KEY is not set. Export your Claude API key first.")
            self._client = anthropic.Anthropic(max_retries=6, timeout=120)
        return self._client

    def create(self, **kwargs) -> dict:
        key = request_key(kwargs)
        path = self.cache_dir / f"{key}.json" if self.cache_dir else None
        if path and path.exists():
            record = json.loads(path.read_text(encoding="utf-8"))
            return {**record["response"], "_latency_s": record["latency_s"], "_cached": True}
        if self.offline:
            raise MissingResponse(f"no cached response for request {key[:12]}")

        start = time.perf_counter()
        resp = self._api().messages.create(**kwargs)
        latency = round(time.perf_counter() - start, 3)
        data = resp.model_dump(mode="json")
        if path:
            record = {"key": key, "model": kwargs.get("model"), "latency_s": latency,
                      "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "response": data}
            path.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
        return {**data, "_latency_s": latency, "_cached": False}
