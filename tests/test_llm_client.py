"""The real Anthropic SDK against a mock HTTP endpoint: request shape, response parsing, cache."""
import json

import anthropic
import pytest

try:  # newer SDK releases moved to httpx2
    import httpx2 as httpx
except ImportError:
    import httpx

from copilot import agent
from copilot.llm import ClaudeClient, pack

pytestmark = pytest.mark.needs_db


def make_client(tmp_path, seen):
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        if body.get("tools"):
            content = [{"type": "tool_use", "id": f"toolu_{len(seen)}", "name": "submit_query",
                        "input": {"plan": "count", "answerable": True,
                                  "sql": "SELECT count(*) AS deals FROM closed_deals", "explanation": "x"}}]
            stop = "tool_use"
        else:
            content = [{"type": "text", "text": "842 deals were won."}]
            stop = "end_turn"
        return httpx.Response(200, json={
            "id": f"msg_{len(seen)}", "type": "message", "role": "assistant", "model": body["model"],
            "content": content, "stop_reason": stop, "stop_sequence": None,
            "usage": {"input_tokens": 1200, "output_tokens": 80, "cache_creation_input_tokens": 0,
                      "cache_read_input_tokens": 1000}})

    api = anthropic.Anthropic(api_key="test", base_url="http://mock",
                              http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    return ClaudeClient(cache_dir=tmp_path / "cache", api_client=api)


def test_sdk_request_and_cache(tmp_path):
    seen = []
    client = make_client(tmp_path, seen)
    cfg = agent.Config(name="t", model="claude-haiku-4-5-20251001", mode="copilot")
    out = agent.ask("How many deals were won?", "olist_funnel", cfg, client)
    assert out["rows"] == [[842]] and out["answer"] == "842 deals were won."
    req = seen[0]
    assert req["tool_choice"] == {"type": "tool", "name": "submit_query"}
    assert req["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "temperature" not in req
    assert out["usage"]["cache_read_input_tokens"] == 2000

    again = agent.ask("How many deals were won?", "olist_funnel", cfg, ClaudeClient(cache_dir=tmp_path / "cache",
                                                                                    offline=True))
    assert again["rows"] == [[842]] and again["cached_calls"] == 2 and len(seen) == 2


def test_packed_cache_replays_without_the_files(tmp_path):
    seen = []
    client = make_client(tmp_path, seen)
    cfg = agent.Config(name="t", model="claude-haiku-4-5-20251001", mode="copilot")
    agent.ask("How many deals were won?", "olist_funnel", cfg, client)
    assert pack(tmp_path / "cache") == 2
    for f in (tmp_path / "cache").glob("*.json"):
        f.unlink()
    out = agent.ask("How many deals were won?", "olist_funnel", cfg,
                    ClaudeClient(cache_dir=tmp_path / "cache", offline=True))
    assert out["rows"] == [[842]] and out["cached_calls"] == 2 and len(seen) == 2
