from providers.common.lean import (
    OLD_TOOL_RESULT_CHARS,
    RECENT_TOOL_RESULTS,
    trim_tool_results,
)


def _body(*results: str) -> dict:
    messages: list[dict] = [{"role": "user", "content": "go"}]
    for i, text in enumerate(results):
        messages.append({"role": "assistant", "content": f"step {i}"})
        messages.append({"role": "tool", "tool_call_id": str(i), "content": text})
    return {"model": "m", "messages": messages}


def _tool_texts(body: dict) -> list[str]:
    return [m["content"] for m in body["messages"] if m["role"] == "tool"]


def test_short_results_are_left_alone():
    body = _body("a" * 100, "b" * 100)
    assert trim_tool_results(body, 6000) == body


def test_a_long_result_keeps_its_start_and_end_with_a_marker():
    text = "START" + "x" * 20000 + "END"
    out = _tool_texts(trim_tool_results(_body(text), 1000))[0]
    assert len(out) < 1200
    assert out.startswith("START")
    assert out.endswith("END")
    assert "characters trimmed by the gateway" in out


def test_older_results_are_cut_harder_than_recent_ones():
    texts = ["o" * 5000] + ["r" * 5000] * RECENT_TOOL_RESULTS
    old, *recent = _tool_texts(trim_tool_results(_body(*texts), 4000))
    assert len(old) < OLD_TOOL_RESULT_CHARS + 100
    assert all(3500 < len(r) < 4200 for r in recent)


def test_the_old_limit_never_exceeds_the_main_limit():
    texts = ["o" * 5000] + ["r" * 5000] * RECENT_TOOL_RESULTS
    old = _tool_texts(trim_tool_results(_body(*texts), 500))[0]
    assert len(old) < 700


def test_the_input_is_not_changed_and_other_messages_are_kept():
    body = _body("x" * 9000)
    original = [dict(m) for m in body["messages"]]
    out = trim_tool_results(body, 1000)
    assert body["messages"] == original
    assert out["messages"][0] == original[0]
    assert out["model"] == "m"


def test_non_text_tool_content_is_ignored():
    body = {
        "messages": [
            {"role": "tool", "content": [{"type": "text", "text": "x" * 9000}]}
        ]
    }
    assert trim_tool_results(body, 100) == body
