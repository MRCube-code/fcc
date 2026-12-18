@echo off
rem Windows launcher: same as typing fcc on Linux. Works in cmd, PowerShell and Git Bash.
uv run --project "%~dp0." python "%~dp0fcc_launcher.py" %*
