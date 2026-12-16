# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

OpenRouter + LiteLLM model cost map tool: a Windows desktop Tkinter application that downloads public model data from OpenRouter and LiteLLM, converts OpenRouter data into LiteLLM cost-map format, and merges both catalogs into a single JSON file. No API key or third-party Python package is required to run from source.

Project status: clean on `main`. Version 2.1.0 (see `Prompt_note.md` for original requirements; `show_about` in `costmap_app.py` reports author/contact/version).

## Commands

All commands run from the repository root. Python 3.12 with Tkinter is required.

### Run from source
```powershell
python .\costmap_app.py
```
Default save directory is the folder containing `costmap_app.py` (or the executable's folder when frozen). Creates four JSON files (see `costmap_builder.FILES`).

### Run tests
Tests are offline; cases that depend on missing local snapshots skip themselves.
```powershell
python -m unittest test_costmap_app test_costmap_builder test_litellm_converter_gui -v
```

### Run a single test
```powershell
python -m unittest test_costmap_builder.BuilderTests.test_merge_local_raw_and_converted_without_network -v
```

### Build Windows executable (PyInstaller)
Produces `dist\OpenRouter-LiteLLM-Manager-v2.1.0.exe`; requires Tkinter in the build environment.
```powershell
python -m PyInstaller --noconfirm --onefile --windowed --name OpenRouter-LiteLLM-Manager-v2.1.0 --icon "$PWD\app_icon.ico" --add-data "$PWD\app_icon.ico;." --distpath .\dist --workpath .\build\OpenRouter-LiteLLM-Manager-v2.1.0 --specpath .\build\OpenRouter-LiteLLM-Manager-v2.1.0 .\costmap_app.py
```
There is also a PyInstaller spec for the older GUI (`LiteLLM-CostMap-Tool-v1.0.0.spec` builds `litellm_converter_gui.py`).

### Lint
No linter is configured in this repo (`.claude/settings.json` only lists allowed Bash commands, no formatting/tooling). Do not add tooling unless asked.

## Architecture

The code splits into a pure library layer and two GUI layers.

### Library layer — `costmap_builder.py`
Zero GUI dependencies. This is where you should make logic changes.
- `FILES` — the four output filenames in order: `openrouter-models.json`, `model_prices_and_context_window.json`, `openrouter-litellm.json`, `model_prices_and_context_window-merged.json`.
- `fetch_json(url)` — downloads and strictly parses JSON (rejects duplicate keys, NaN, Infinity; 50 MiB cap).
- `fetch_openrouter()` — pages `https://openrouter.ai/api/v1/models?output_modalities=all` (offset/limit), validates `total_count` stability, detects incomplete pagination, returns `{data, ...}`.
- `convert_catalog(raw)` — converts each OpenRouter model to a LiteLLM-style spec via `convert_to_litellm.convert`, infers `mode` from endpoints/output modalities, handles image/rerank pricing edge cases, keys as `openrouter/<id>`.
- `validate_official(data)` — LiteLLM map must be a non-empty dict of model-name → config dict with at least one of `litellm_provider`/`mode`/`alias_of`.
- `merge_local(directory, overwrite, progress)` — offline path: reads the two source files, validates them, converts OpenRouter, merges (converted wins key conflicts), writes `openrouter-litellm.json` and `model_prices_and_context_window-merged.json`. Never modifies inputs.
- `build(directory, overwrite, progress, fetch)` — full online path: downloads both catalogs, converts, merges, writes all four files. Network calls are injected as `fetch` so tests can mock them.
- `write_json(path, data, overwrite)` — atomic write via tempfile + fsync + `os.replace`/`os.link`, with temp cleanup in `finally`.

### Conversion rules — `convert_to_litellm.py`
Used by both `costmap_builder.convert_catalog` and `litellm_converter_gui.py`. Keys each model `openrouter/<id>` (preserving the actual API id, e.g. `openrouter/auto` → `openrouter/openrouter/auto`). Prices map `prompt/completion/audio/…` to `input_cost_per_token/…`; negative routing-price sentinels are omitted; unknown fields are omitted, not zeroed. `mode` defaults to `chat`; context window feeds `max_input_tokens`, and `max_output_tokens`/`max_tokens` fall back to it unless `top_provider.max_completion_tokens` is absent (in which case output-limit keys are dropped — a shared window is not a documented output limit).

### GUI layer 1 (current app) — `costmap_app.py`
Primary app (v2.1.0). `tkinter` single window: sidebar, two source cards (LiteLLM/OpenRouter), action buttons ("更新获取合并" build, "直接合并" merge), directory picker, log panel, statistics. Worker thread performs network/file work; results flow through `queue.Queue` to `self.poll` scheduled via `after(100, …)`. `default_directory()` handles frozen vs source. `start(action)` confirms overwrite for existing targets, then dispatches to `build`/`merge`/single downloads.

### GUI layer 2 (older) — `litellm_converter_gui.py`
Separate Tkinter app with three tabs: fetch OpenRouter JSON (with documented query parameters), convert OpenRouter → cost map, merge official + custom cost map. Built via `LiteLLM-CostMap-Tool-v1.0.0.spec`. Shares `convert_to_litellm.convert` and `openrouter_query_params`.

### Parameter definitions — `openrouter_query_params.py`
Defines OpenRouter `GET /models` query parameters (pagination, sort, modalities, pricing, age, ratings, org/privacy/region) plus `validate_parameters` and `validate_api_key`. RSS parameters are explicitly rejected (not part of the JSON workflow).

### Data flow
```
fetch_openrouter / local openrouter-models.json
      ↓ convert_catalog (convert_to_litellm.convert)
openrouter-litellm.json  +  model_prices_and_context_window.json (LiteLLM official)
      ↓ combine (converted wins key conflicts)
model_prices_and_context_window-merged.json
```

### Key behaviors to preserve
- Network failures, invalid/incomplete data, and existing outputs without `overwrite` all raise before any write — inputs and previous outputs are never partially clobbered.
- Merge does not modify the two input files; outputs are written only after full validation.
- Local OpenRouter file accepts three shapes: raw `{"data": [...]}`, model array, or already-converted `openrouter/<id>` map.
- The LiteLLM submodule at `litellm/model_prices_and_context_window.json` is the fallback official cost map (used by `litellm_converter_gui.DEFAULT_OFFICIAL`).

### Files not to confuse
- `dist\OpenRouter-LiteLLM-Manager-v2.1.0.exe` — the shipped Windows binary (double-click to run, no Python needed). `dist/` and `build/` are gitignored build outputs.
- `model-catalog-output/` — contains generated snapshots (`openrouter-models.json`, `model_prices_and_context_window.json`, `openrouter-litellm.json`, `model_prices_and_context_window-merged.json`), gitignored.
- `litellm/` — git submodule (BerriAI/litellm). Its `.git` is a pointer file; do not edit its contents.
- `README.md` — user-facing docs for the desktop app (download/merge behavior, file table, packaging command). `Prompt_note.md` captures the original feature requirements.

### Security guardrail: pre-commit secret scan

A `pre-commit` hook lives at `.githooks/pre-commit` and is activated via `git config core.hooksPath .githooks`. It runs automatically on every commit and scans staged files (excluding the `litellm/` third-party submodule) for:

- `sk-` style API keys
- PEM private key blocks (`BEGIN ... PRIVATE KEY`)
- Hardcoded credential assignments (`api_key`, `secret`, `password`, `authorization`, `bearer`, etc.)

Local folder paths, the author's email (`zny05@hotmail.com`) and author name (`BG5CGQ`) are intentionally not treated as secrets and are allowed.

If a commit introduces a possible secret, the hook blocks it. To bypass (not recommended), use `git commit --no-verify`. To re-activate the hook after a fresh clone, run:

```powershell
git config core.hooksPath .githooks
```
