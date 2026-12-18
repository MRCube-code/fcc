@echo off
rem Windows setup: installs the Python packages, makes the fcc command, adds the plugin.
where uv >nul 2>nul || (
  echo uv is not installed. Run: winget install --id=astral-sh.uv -e
  echo Then open a NEW terminal and run install.cmd again.
  exit /b 1
)
uv run --no-project "%~dp0install.py"
