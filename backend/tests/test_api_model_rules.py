"""The Anthropic API client follows each model generation's request rules (5.x models answer 400 to temperature and to a
forced tool choice, think adaptively, can start with thinking blocks and can refuse)."""

import httpx
import pytest

from app import llm as L


def _api(model, light=None):
    return L.AnthropicAPILLM("key", model, 30, light_model=light)


def _post(monkeypatch, content, stop="end_turn", seen=None):
    def post(url, json=None, headers=None, timeout=None):
        if seen is not None:
            seen.update(json)
        return httpx.Response(200, json={"content": content, "stop_reason": stop,
                                         "usage": {"input_tokens": 10, "output_tokens": 5}})

    monkeypatch.setattr("app.llm.httpx.post", post)


@pytest.mark.parametrize("model,current", [
    ("claude-sonnet-5-6", True), ("claude-haiku-5-5", True), ("claude-opus-5-6", True), ("claude-fable-5-2", True),
    ("claude-sonnet-5", True), ("claude-sonnet-4-5-20250929", False), ("claude-opus-4-1", False),
    ("claude-3-5-haiku-latest", False), ("sonnet", False), ("", False),
])
def test_which_models_follow_the_new_rules(model, current):
    assert L.current_generation(model) is current


def test_a_current_model_gets_no_sampling_or_forced_tool_and_an_effort_level(monkeypatch):
    seen: dict = {}
    _post(monkeypatch, [{"type": "tool_use", "input": {"ok": True}}], seen=seen)
    api = _api("claude-sonnet-5-6", light="claude-haiku-5-5")
    assert api.complete_json("sys", "p", {"type": "object"}) == {"ok": True}
    assert "temperature" not in seen and "top_p" not in seen and "top_k" not in seen
    assert seen["tool_choice"] == {"type": "auto"} and "thinking" not in seen
    assert seen["output_config"] == {"effort": "medium"} and "respond tool" in seen["system"]
    api.complete_json("sys", "p", {"type": "object"}, tier="light")
    assert seen["model"] == "claude-haiku-5-5" and seen["output_config"] == {"effort": "low"}


def test_an_older_model_keeps_the_old_request(monkeypatch):
    seen: dict = {}
    _post(monkeypatch, [{"type": "tool_use", "input": {"ok": True}}], seen=seen)
    _api("claude-sonnet-4-5-20250929").complete_json("sys", "p", {"type": "object"})
    assert seen["temperature"] == 0 and seen["tool_choice"] == {"type": "tool", "name": "respond"}
    assert "output_config" not in seen and seen["system"] == "sys"


def test_a_thinking_block_before_the_answer_is_skipped(monkeypatch):
    _post(monkeypatch, [{"type": "thinking", "thinking": "", "signature": "x"},
                        {"type": "tool_use", "input": {"score": 7}}])
    assert _api("claude-sonnet-5-6").complete_json("s", "p", {"type": "object"}) == {"score": 7}


def test_an_answer_given_as_json_text_is_accepted(monkeypatch):
    _post(monkeypatch, [{"type": "thinking", "thinking": "", "signature": "x"},
                        {"type": "text", "text": "```json\n{\"score\": 7}\n```"}])
    assert _api("claude-sonnet-5-6").complete_json("s", "p", {"type": "object"}) == {"score": 7}


def test_an_answer_with_neither_tool_nor_json_is_an_error(monkeypatch):
    _post(monkeypatch, [{"type": "text", "text": "Sure, here you go."}])
    with pytest.raises(L.LLMError, match="didn't answer with valid JSON"):
        _api("claude-sonnet-5-6").complete_json("s", "p", {"type": "object"})


def test_a_refusal_is_reported_in_words(monkeypatch):
    _post(monkeypatch, [], stop="refusal")
    with pytest.raises(L.LLMError, match="declined"):
        _api("claude-haiku-5-5").complete_json("s", "p", {"type": "object"}, tier="light")
