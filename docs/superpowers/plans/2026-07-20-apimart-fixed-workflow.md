# APIMart Fixed Workflow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keep the app focused on APIMart `gpt-image-2` image generation and `doubao-seedance-2.0` video generation while making model refresh non-blocking.

**Architecture:** The browser UI continues to send session-only API keys to the local server. `scripts/local_server.py` handles model catalog diagnostics and APIMart fallbacks. `scripts/video_pipeline.py` owns APIMart create/poll payloads and response parsing.

**Tech Stack:** Python stdlib HTTP server, Python `unittest`, single-file browser UI.

---

### Task 1: APIMart Pipeline Contract Tests

**Files:**
- Modify: `tests/test_video_pipeline.py`
- Modify: `scripts/video_pipeline.py`

- [ ] **Step 1: Write failing tests**

Add tests that assert APIMart image/video payloads, `data[].task_id`, and poll URL behavior:

```python
def test_apimart_image_payload_matches_gpt_image_2_contract(self):
    payload = video_pipeline.build_payload(
        {"id": "asset_001", "prompt": "portrait", "ratio": "9:16"},
        "gpt-image-2",
        {"n": 1, "asset_size": "9:16", "asset_resolution": "2k"},
        kind="asset",
        provider="apimart",
    )
    self.assertEqual(payload["model"], "gpt-image-2")
    self.assertEqual(payload["prompt"], "portrait")
    self.assertEqual(payload["n"], 1)
    self.assertEqual(payload["size"], "9:16")
    self.assertEqual(payload["resolution"], "2k")

def test_apimart_video_payload_matches_seedance_2_contract(self):
    payload = video_pipeline.build_payload(
        {"id": "group_001", "prompt": "motion", "image_urls": ["https://example.test/a.png"]},
        "doubao-seedance-2.0",
        {"video_size": "9:16", "resolution": "480p", "duration": 10, "generate_audio": False},
        kind="video",
        provider="apimart",
    )
    self.assertEqual(payload["model"], "doubao-seedance-2.0")
    self.assertEqual(payload["prompt"], "motion")
    self.assertEqual(payload["image_urls"], ["https://example.test/a.png"])
    self.assertEqual(payload["size"], "9:16")
    self.assertEqual(payload["resolution"], "480p")
    self.assertEqual(payload["duration"], 10)
    self.assertFalse(payload["generate_audio"])

def test_response_id_reads_apimart_data_task_id(self):
    self.assertEqual(video_pipeline.response_id({"data": [{"task_id": "task-123"}]}), "task-123")

def test_poll_adds_language_parameter_for_apimart_task_status(self):
    calls = []
    original_request_json = video_pipeline.request_json
    video_pipeline.request_json = lambda method, url, api_key, payload=None, user_agent="": calls.append((method, url)) or {"data": {"status": "succeeded"}}
    try:
        video_pipeline.poll(
            "task-123",
            {"api": {"timeout_seconds": 1, "poll_interval_seconds": 0}},
            "https://api.apimart.ai/v1",
            "secret",
            "ua",
            "/tasks/{task_id}",
        )
    finally:
        video_pipeline.request_json = original_request_json
    self.assertEqual(calls[0], ("GET", "https://api.apimart.ai/v1/tasks/task-123?language=zh"))
```

- [ ] **Step 2: Run tests and verify failure**

Run: `python -m unittest tests.test_video_pipeline -v`

Expected: the new task ID and poll URL tests fail against the current implementation.

- [ ] **Step 3: Implement minimal pipeline fixes**

Update `response_id` to inspect each object in `data` lists. Update `poll` to append `language=zh` when polling APIMart task paths and no query string is already present.

- [ ] **Step 4: Run tests and verify pass**

Run: `python -m unittest tests.test_video_pipeline -v`

Expected: all `test_video_pipeline` tests pass.

### Task 2: Model Catalog Fallback Tests

**Files:**
- Modify: `tests/test_local_server.py`
- Modify: `scripts/local_server.py`

- [ ] **Step 1: Write failing tests**

Add tests for APIMart known-model fallback after catalog lookup failure:

```python
def test_fetch_model_catalog_returns_apimart_known_models_after_lookup_failure(self):
    def fake_urlopen(request, timeout=30):
        raise urllib.error.HTTPError(request.full_url, 404, "Not Found", hdrs=None, fp=None)

    original_urlopen = local_server.urllib.request.urlopen
    local_server.urllib.request.urlopen = fake_urlopen
    try:
        result = local_server.fetch_model_catalog("https://api.apimart.ai/v1")
    finally:
        local_server.urllib.request.urlopen = original_urlopen

    self.assertEqual(result["source_kind"], "known_apimart_fallback")
    self.assertEqual(result["image_models"], ["gpt-image-2"])
    self.assertEqual(result["video_models"], ["doubao-seedance-2.0"])
```

- [ ] **Step 2: Run tests and verify failure**

Run: `python -m unittest tests.test_local_server -v`

Expected: the new fallback test fails because the current code raises an error.

- [ ] **Step 3: Implement fallback**

Add constants for APIMart known models in `scripts/local_server.py` and return them when catalog and website fallback both fail for `apimart.ai` base URLs.

- [ ] **Step 4: Run tests and verify pass**

Run: `python -m unittest tests.test_local_server -v`

Expected: all `test_local_server` tests pass.

### Task 3: UI Copy and Payload Scope

**Files:**
- Modify: `ui/index.html`
- Modify: `tests/test_ui_contract.py`

- [ ] **Step 1: Write failing UI contract test**

Add a test that checks the UI contains the fixed APIMart model IDs and does not include custom template controls:

```python
def test_advanced_settings_remains_fixed_apimart_workflow(self):
    html = UI_PATH.read_text(encoding="utf-8")
    self.assertIn("gpt-image-2", html)
    self.assertIn("doubao-seedance-2.0", html)
    self.assertNotIn("requestTemplate", html)
    self.assertNotIn("customApi", html)
```

- [ ] **Step 2: Run tests and verify behavior**

Run: `python -m unittest tests.test_ui_contract -v`

Expected: the test passes if no template UI exists; if copy changes are needed, it guards against accidentally adding template controls.

- [ ] **Step 3: Update UI behavior**

Keep model refresh as a diagnostic action. Ensure failure messages from `refreshModels` remain isolated to `settingsStatus` and do not prevent `saveAppConfig` or `startRun`.

- [ ] **Step 4: Run UI tests**

Run: `python -m unittest tests.test_ui_contract -v`

Expected: all UI contract tests pass.

### Task 4: Full Verification

**Files:**
- No production file changes.

- [ ] **Step 1: Run complete test suite**

Run: `python -m unittest discover -s tests`

Expected: all tests pass.

- [ ] **Step 2: Review git diff**

Run: `git diff -- scripts/local_server.py scripts/video_pipeline.py ui/index.html tests/test_local_server.py tests/test_video_pipeline.py tests/test_ui_contract.py docs/superpowers/specs/2026-07-20-apimart-fixed-workflow-design.md docs/superpowers/plans/2026-07-20-apimart-fixed-workflow.md`

Expected: diff is limited to the fixed APIMart workflow.
