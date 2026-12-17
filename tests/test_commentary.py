import json

import anthropic
import httpx2

import goldbt.ai.commentary as commentary


def _mock_client(monkeypatch, response_json, captured):
    def handler(request):
        captured["headers"] = dict(request.headers)
        captured["body"] = json.loads(request.content)
        return httpx2.Response(200, json=response_json)

    orig = anthropic.Anthropic
    monkeypatch.setattr(commentary.anthropic, "Anthropic",
                        lambda **kw: orig(**kw, http_client=httpx2.Client(transport=httpx2.MockTransport(handler))))


def _msg(stop_reason="end_turn", text="Şərh"):
    return {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": text}], "stop_reason": stop_reason, "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 5}}


def test_request_shape_and_text(monkeypatch):
    cap = {}
    _mock_client(monkeypatch, _msg(), cap)
    out = commentary.write_commentary({"price": 1}, [{"title": "Gold <up>", "source": "X"}], "sk-test", "claude-opus-5-5")
    assert out == "Şərh"
    body = cap["body"]
    assert body["model"] == "claude-opus-5-5"
    assert body["fallbacks"] == "default"
    assert body["output_config"] == {"effort": "medium"}
    assert "server-side-fallback-2026-07-01" in cap["headers"]["anthropic-beta"]
    assert "<headlines>" in body["messages"][0]["content"]


def test_refusal_returns_none(monkeypatch):
    _mock_client(monkeypatch, _msg(stop_reason="refusal", text=""), {})
    assert commentary.write_commentary({}, [], "sk-test", "claude-opus-5-5") is None


def test_prompt_follows_instrument():
    from goldbt.ai.commentary import SYSTEM_PROMPT, system_prompt

    eur = system_prompt("eurusd")
    assert "EUR/USD bazarı" in eur and "ECB" in eur and "qızıl" not in eur and "{" not in eur
    assert system_prompt("xauusd") == SYSTEM_PROMPT and "real gəlirlik" in SYSTEM_PROMPT
