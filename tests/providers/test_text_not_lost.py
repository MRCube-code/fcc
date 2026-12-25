import pytest

from providers.common.heuristic_tool_parser import HeuristicToolParser


def _run(text: str, size: int) -> tuple[str, list]:
    parser = HeuristicToolParser()
    out, tools = "", []
    for i in range(0, len(text), size):
        piece, found = parser.feed(text[i : i + size])
        out += piece
        tools += found
    tools += parser.flush()
    return out + parser.flush_text(), tools


@pytest.mark.parametrize("size", [1, 3, 10_000])
@pytest.mark.parametrize(
    "text",
    [
        "List: ● one ● two <function> end",
        "● short",
        "ends with a bullet ●",
        "● <function=",
        "● " + "long bullet " * 30,
    ],
)
def test_bullets_are_ordinary_text(text, size):
    assert _run(text, size) == (text, [])


@pytest.mark.parametrize("size", [1, 3, 10_000])
def test_bullet_before_a_real_call_is_kept(size):
    out, tools = _run(
        "● first point\n● <function=Read><parameter=file_path>a</parameter>", size
    )
    assert out == "● first point\n"
    assert [(t["name"], t["input"]) for t in tools] == [("Read", {"file_path": "a"})]


@pytest.mark.parametrize("size", [1, 2, 3, 10_000])
def test_a_split_sentinel_token_is_removed(size):
    assert _run("a<|tool_call_end|>b", size) == ("ab", [])
    assert _run("<|x|>", size) == ("", [])


@pytest.mark.parametrize("size", [1, 3])
def test_a_lone_angle_bracket_is_kept(size):
    assert _run("if a < b and c <d", size) == ("if a < b and c <d", [])
