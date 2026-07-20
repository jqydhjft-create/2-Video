# Core Workflow Pruning Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove functionality outside the APIMart `gpt-image-2` to `doubao-seedance-2.0` core workflow.

**Architecture:** Keep the local web workflow intact while deleting generic model discovery, non-APIMart provider payloads, and non-core CLI commands. Tests encode the smaller public surface.

**Tech Stack:** Python stdlib, `unittest`, single-file HTML UI.

---

### Task 1: Fixed Local Model Catalog

**Files:**
- Modify: `tests/test_local_server.py`
- Modify: `scripts/local_server.py`

- [ ] **Step 1: Write tests**

Assert `/api/models` no longer relies on network discovery and removed helpers are absent.

- [ ] **Step 2: Run local server tests**

Run: `python -m unittest tests.test_local_server -v`

- [ ] **Step 3: Delete model discovery helpers**

Remove URL guessing, website scraping, slug handling, metadata classification, catalog merging, and network fetches. Make `fetch_model_catalog` return fixed APIMart models.

- [ ] **Step 4: Re-run local server tests**

Run: `python -m unittest tests.test_local_server -v`

### Task 2: APIMart-Only Pipeline

**Files:**
- Modify: `tests/test_video_pipeline.py`
- Modify: `scripts/video_pipeline.py`

- [ ] **Step 1: Write tests**

Assert unsupported providers fail, and CLI help no longer exposes `clear-errors`, `stitch`, or `--dry-run`.

- [ ] **Step 2: Run video pipeline tests**

Run: `python -m unittest tests.test_video_pipeline -v`

- [ ] **Step 3: Delete non-core pipeline branches**

Remove `soullens`, generic fallback payload generation, `ratio_to_size`, `clear_errors`, `stitch_videos`, `--dry-run`, and related imports.

- [ ] **Step 4: Re-run video pipeline tests**

Run: `python -m unittest tests.test_video_pipeline -v`

### Task 3: UI and Docs Cleanup

**Files:**
- Modify: `tests/test_ui_contract.py`
- Modify: `ui/index.html`
- Modify: `README.md`

- [ ] **Step 1: Write/update contract tests**

Assert the UI does not contain generic template/provider affordances and still contains fixed APIMart models.

- [ ] **Step 2: Update UI copy and README**

Keep Advanced Settings focused on APIMart and update README to remove dynamic model/provider wording.

- [ ] **Step 3: Run UI contract tests**

Run: `python -m unittest tests.test_ui_contract -v`

### Task 4: Full Verification

**Files:**
- No production file changes.

- [ ] **Step 1: Run complete test suite**

Run: `python -m unittest discover -s tests`

- [ ] **Step 2: Review diff**

Run: `git diff --stat`
