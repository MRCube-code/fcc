import fcc_cli


def test_lite_is_the_default_and_full_turns_it_off():
    assert fcc_cli.lite_flags(["fix it"], full=False) == [
        "--tools",
        fcc_cli.LITE_TOOLS,
        "--strict-mcp-config",
    ]
    assert fcc_cli.lite_flags(["fix it"], full=True) == []


def test_lite_leaves_subcommands_and_a_chosen_tool_list_alone():
    assert fcc_cli.lite_flags(["mcp", "list"], full=False) == []
    assert fcc_cli.lite_flags(["--tools", "Read"], full=False) == []
    assert fcc_cli.lite_flags(["--tools=Read"], full=False) == []
