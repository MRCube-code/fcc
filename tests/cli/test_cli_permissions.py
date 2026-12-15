from unittest.mock import AsyncMock, patch

import pytest

from cli.session import CLISession


@pytest.mark.asyncio
async def test_bot_session_keeps_permissions_and_hides_secrets(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "secret")
    process = AsyncMock()
    process.stdout.read.side_effect = [b""]
    process.stderr.read.return_value = b""
    process.wait.return_value = 0
    with patch("asyncio.create_subprocess_exec", new_callable=AsyncMock) as run:
        run.return_value = process
        session = CLISession("/tmp", "http://localhost:8082/v1")
        async for _ in session.start_task("--dangerously-skip-permissions"):
            pass
    command = run.call_args[0]
    assert command[-2:] == ("--", "--dangerously-skip-permissions")
    assert "--dangerously-skip-permissions" not in command[:-1]
    assert "GROQ_API_KEY" not in run.call_args[1]["env"]
