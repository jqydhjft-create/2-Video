# Structured Task Import Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Convert the web app into a two-file structured task executor for APIMart image and video generation.

**Architecture:** The UI imports asset and video task JSON text/files. The local server validates and writes those arrays directly to project work files. The web job runner skips prepare stages and runs explicit image/video generation actions.

**Tech Stack:** Python stdlib HTTP server, Python `unittest`, single-file browser UI.

---

### Task 1: Server Task Import

**Files:**
- Modify: `tests/test_local_server.py`
- Modify: `scripts/local_server.py`

- [ ] **Step 1: Write failing tests**

Add tests for saving `asset_tasks_text` and `video_tasks_text` into `work/asset_tasks.json` and `work/video_tasks.json`, plus rejection of malformed task JSON.

- [ ] **Step 2: Run local server tests**

Run: `python -m unittest tests.test_local_server -v`

- [ ] **Step 3: Implement task validation and saving**

Add a small task-array parser and update `save_input_texts` to write task files.

- [ ] **Step 4: Re-run local server tests**

Run: `python -m unittest tests.test_local_server -v`

### Task 2: Web Job Modes Skip Prepare Stages

**Files:**
- Modify: `tests/test_local_server.py`
- Modify: `scripts/local_server.py`

- [ ] **Step 1: Write failing tests**

Update command tests so `assets` mode runs only `generate-assets` and `videos` mode runs `generate-videos` then `check`.

- [ ] **Step 2: Run local server tests**

Run: `python -m unittest tests.test_local_server -v`

- [ ] **Step 3: Change `commands_for_mode`**

Remove `full` support and remove prepare commands from web jobs.

- [ ] **Step 4: Re-run local server tests**

Run: `python -m unittest tests.test_local_server -v`

### Task 3: UI Import Surface

**Files:**
- Modify: `tests/test_ui_contract.py`
- Modify: `ui/index.html`

- [ ] **Step 1: Write failing UI contract tests**

Assert task JSON controls are present and storyboard/asset prompt controls and full run button are absent.

- [ ] **Step 2: Run UI tests**

Run: `python -m unittest tests.test_ui_contract -v`

- [ ] **Step 3: Update HTML and JS payloads**

Replace storyboard and asset prompt inputs with asset/video task inputs. Send `asset_tasks_text` and `video_tasks_text` from `saveInputs`. Remove full run button and storyboard tab/panel.

- [ ] **Step 4: Re-run UI tests**

Run: `python -m unittest tests.test_ui_contract -v`

### Task 4: Verification

**Files:**
- No production file changes.

- [ ] **Step 1: Run complete test suite**

Run: `python -m unittest discover -s tests`

- [ ] **Step 2: Review status and diff**

Run: `git status --short` and `git diff --stat`
