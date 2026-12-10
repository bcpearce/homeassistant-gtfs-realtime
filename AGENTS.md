# Project Overview

Home Assistant GTFS Realtime provides a custom integration for the Home Assistant Marketplace for creating sensors for public transit arrival and alert data. 

It uses a standard layout where the source code is kept in a custom_components folder containing the integration. 

## Tech Stack
- **Language/Runtime:** Python 3.14+ (type annotations expected), see `.python-version`
- **Framework:** Home Assistant Custom Integration / Marketplace
- **Package Manager:** uv
- **Linting/Typing:** `ruff` and `ty`

## Commands
- **Install:** `uv pip install .`
- **Virtual Env:** `source .venv/bin/activate`
- **Dev Server:** `python -m homeassisant` (activate virtual env first)
- **Test:** `uv run pytest`
- **Lint & Format:** Use `pre-commit run` or `prek run`. Do not run `ruff` directly; use the hook runner for all linting and formatting, including when checking changed files. Do not list specific files in `prek run` calls and rely on the command defaults.
- **Pre-commit Hook:** `pre-commit install` (runs automatically on new commit)

## Project Structure 
- `.github/workflows` - Project Management and CI Workflows
- `custom_components/gtfs_realtime` - source
- `custom_components/gtfs_realtime/feeds.json` - helpful starters for setting up feeds, pulled from master on GitHub by default
- `tests/test_*.py` - test files
- **Source Control:** - git
