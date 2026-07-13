import importlib.util
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "local_server.py"
SPEC = importlib.util.spec_from_file_location("local_server", MODULE_PATH)
local_server = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(local_server)


class LocalServerTests(unittest.TestCase):
    def tearDown(self):
        local_server.JOBS.clear()
        local_server.JOB_THREADS.clear()
        local_server.GATES.clear()
        local_server.GATE_SIZES.clear()

    def test_display_model_from_slug_restores_common_version_pattern(self):
        self.assertEqual(local_server.display_model_from_slug("doubao-seedance-2-0"), "doubao-seedance-2.0")
        self.assertEqual(local_server.display_model_from_slug("gpt-image-2"), "gpt-image-2")

    def test_hinted_model_variants_extracts_fast_and_mini(self):
        html = """
        <div>doubao-seedance-2.0</div>
        <div>doubao-seedance-2.0-fast</div>
        <div>doubao-seedance-2.0-mini</div>
        """

        variants = local_server.hinted_model_variants(html, ["doubao-seedance-2.0"])

        self.assertIn("doubao-seedance-2.0", variants)
        self.assertIn("doubao-seedance-2.0-fast", variants)
        self.assertIn("doubao-seedance-2.0-mini", variants)

    def test_candidate_model_urls_includes_common_fallbacks(self):
        urls = local_server.candidate_model_urls("https://api.apimart.ai/v1")

        self.assertIn("https://api.apimart.ai/v1/models", urls)
        self.assertIn("https://api.apimart.ai/models", urls)
        self.assertIn("https://api.apimart.ai/api/models", urls)

    def test_model_catalog_request_forwards_body_fields(self):
        self.assertTrue(hasattr(local_server, "model_catalog_request"), "model_catalog_request helper is missing")
        calls = []
        original_fetch = local_server.fetch_model_catalog
        local_server.fetch_model_catalog = lambda base_url, api_key="", model_hints=None: calls.append(
            (base_url, api_key, model_hints)
        ) or {"ok": True}
        try:
            result = local_server.model_catalog_request(
                {
                    "base_url": "https://models.example/v1",
                    "api_key": "session-secret",
                    "image_model": "image-hint",
                    "video_model": "video-hint",
                }
            )
        finally:
            local_server.fetch_model_catalog = original_fetch

        self.assertEqual(result, {"ok": True})
        self.assertEqual(
            calls,
            [("https://models.example/v1", "session-secret", ["image-hint", "video-hint"])],
        )

    def test_model_catalog_query_rejects_api_key_without_fetching(self):
        self.assertTrue(hasattr(local_server, "model_catalog_query"), "model_catalog_query helper is missing")
        calls = []
        original_fetch = local_server.fetch_model_catalog
        local_server.fetch_model_catalog = lambda *args, **kwargs: calls.append((args, kwargs))
        try:
            with self.assertRaisesRegex(ValueError, "API key"):
                local_server.model_catalog_query(
                    {
                        "base_url": ["https://models.example/v1"],
                        "api_key": ["must-not-reach-fetch"],
                        "image_model": ["image-hint"],
                        "video_model": ["video-hint"],
                    }
                )
        finally:
            local_server.fetch_model_catalog = original_fetch

        self.assertEqual(calls, [])

    def test_model_catalog_query_forwards_public_hints_with_empty_key(self):
        self.assertTrue(hasattr(local_server, "model_catalog_query"), "model_catalog_query helper is missing")
        calls = []
        original_fetch = local_server.fetch_model_catalog
        local_server.fetch_model_catalog = lambda base_url, api_key="", model_hints=None: calls.append(
            (base_url, api_key, model_hints)
        ) or {"ok": True}
        try:
            result = local_server.model_catalog_query(
                {
                    "base_url": ["https://models.example/v1"],
                    "image_model": ["image-hint"],
                    "video_model": ["video-hint"],
                }
            )
        finally:
            local_server.fetch_model_catalog = original_fetch

        self.assertEqual(result, {"ok": True})
        self.assertEqual(calls, [("https://models.example/v1", "", ["image-hint", "video-hint"])])

    def test_classify_model_separates_image_and_video(self):
        self.assertEqual(local_server.classify_model("gpt-image-2"), "image")
        self.assertEqual(local_server.classify_model("doubao-seedance-2.0"), "video")
        self.assertEqual(local_server.classify_model("my-custom-model"), "other")

    def test_classify_model_item_uses_metadata_before_name(self):
        image_item = {
            "id": "creative-pro-max",
            "modalities": ["text-to-image"],
            "capabilities": ["image-generation"],
        }
        video_item = {
            "id": "motion-pro-max",
            "type": "video-generation",
            "tags": ["image-to-video"],
        }

        self.assertEqual(local_server.classify_model_item(image_item, "creative-pro-max"), "image")
        self.assertEqual(local_server.classify_model_item(video_item, "motion-pro-max"), "video")

    def test_fetch_model_catalog_retries_after_not_found(self):
        attempted = []

        class FakeResponse:
            def __init__(self, payload):
                self.payload = payload

            def read(self):
                return json.dumps(self.payload).encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

        def fake_urlopen(request, timeout=30):
            url = request.full_url
            attempted.append(url)
            if url.endswith("/v1/models"):
                raise urllib.error.HTTPError(url, 404, "Not Found", hdrs=None, fp=None)
            return FakeResponse({"data": [{"id": "gpt-image-2"}, {"id": "doubao-seedance-2.0"}]})

        original_urlopen = local_server.urllib.request.urlopen
        local_server.urllib.request.urlopen = fake_urlopen
        try:
            result = local_server.fetch_model_catalog("https://api.apimart.ai/v1")
        finally:
            local_server.urllib.request.urlopen = original_urlopen

        self.assertEqual(result["source_url"], "https://api.apimart.ai/models")
        self.assertIn("gpt-image-2", result["image_models"])
        self.assertIn("doubao-seedance-2.0", result["video_models"])
        self.assertGreaterEqual(len(attempted), 2)

    def test_fetch_model_catalog_falls_back_to_apimart_website(self):
        attempted = []

        class FakeResponse:
            def __init__(self, body: str):
                self.body = body

            def read(self):
                return self.body.encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

        def fake_urlopen(request, timeout=30):
            url = request.full_url
            attempted.append(url)
            if "api.apimart.ai" in url:
                raise urllib.error.HTTPError(url, 404, "Not Found", hdrs=None, fp=None)
            return FakeResponse(
                '<a href="/zh/model/doubao-seedance-2-0">Seedance</a>'
                '<a href="/zh/model/doubao-seedance-2-0-fast">Seedance Fast</a>'
                '<a href="/zh/model/gpt-image-2">GPT Image 2</a>'
            )

        original_urlopen = local_server.urllib.request.urlopen
        local_server.urllib.request.urlopen = fake_urlopen
        try:
            result = local_server.fetch_model_catalog(
                "https://api.apimart.ai/v1",
                model_hints=["gpt-image-2", "doubao-seedance-2.0"],
            )
        finally:
            local_server.urllib.request.urlopen = original_urlopen

        self.assertEqual(result["source_kind"], "website_fallback")
        self.assertIn("gpt-image-2", result["image_models"])
        self.assertIn("doubao-seedance-2.0", result["video_models"])
        self.assertTrue(any("apimart.ai/zh/model" in url for url in attempted))

    def test_fetch_model_catalog_merges_apimart_website_variants_after_api_success(self):
        class FakeResponse:
            def __init__(self, body: str):
                self.body = body

            def read(self):
                return self.body.encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

        def fake_urlopen(request, timeout=30):
            url = request.full_url
            if "api.apimart.ai" in url:
                return FakeResponse(json.dumps({"data": [{"id": "doubao-seedance-2.0"}]}))
            return FakeResponse(
                '<div>doubao-seedance-2.0-fast</div>'
                '<div>doubao-seedance-2.0-mini</div>'
            )

        original_urlopen = local_server.urllib.request.urlopen
        local_server.urllib.request.urlopen = fake_urlopen
        try:
            result = local_server.fetch_model_catalog(
                "https://api.apimart.ai/v1",
                model_hints=["doubao-seedance-2.0"],
            )
        finally:
            local_server.urllib.request.urlopen = original_urlopen

        self.assertIn("doubao-seedance-2.0", result["video_models"])
        self.assertIn("doubao-seedance-2.0-fast", result["video_models"])
        self.assertIn("doubao-seedance-2.0-mini", result["video_models"])
        self.assertEqual(result["source_kind"], "api+website_fallback")

    def test_apply_app_defaults_to_project_writes_pipeline_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "episode_lab"
            config_path = project / "config" / "config.json"
            original_loader = local_server.load_app_config
            local_server.load_app_config = lambda: {
                "pipeline": {
                    "models": {"seedance": "seedance-custom"},
                    "defaults": {"video_concurrency": 7},
                }
            }
            try:
                local_server.apply_app_defaults_to_project(project)
            finally:
                local_server.load_app_config = original_loader

            saved = json.loads(config_path.read_text(encoding="utf-8"))

        self.assertEqual(saved["models"]["seedance"], "seedance-custom")
        self.assertEqual(saved["defaults"]["video_concurrency"], 7)

    def test_build_job_creates_stage_state_machine(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "episode_lab"
            job = local_server.build_job(
                "job-1",
                {
                    "project": str(project),
                    "mode": "full",
                    "resolution": "720p",
                    "asset_concurrency": 3,
                    "video_concurrency": 2,
                },
            )

        self.assertEqual(job["status"], "queued")
        self.assertEqual(job["progress"], 0)
        self.assertEqual(
            [step["id"] for step in job["steps"]],
            ["prepare-assets", "generate-assets", "prepare-videos", "generate-videos", "check"],
        )
        self.assertTrue(all(step["status"] == "queued" for step in job["steps"]))

    def test_mark_interrupted_jobs_converts_running_jobs(self):
        local_server.JOBS["job-1"] = {
            "id": "job-1",
            "status": "running",
            "steps": [{"id": "generate-assets", "status": "running"}],
            "logs": [],
        }

        original_state_path = local_server.RUNTIME_STATE_PATH
        with tempfile.TemporaryDirectory() as tmp:
            local_server.RUNTIME_STATE_PATH = Path(tmp) / "runtime_state.json"
            try:
                local_server.mark_interrupted_jobs()
            finally:
                local_server.RUNTIME_STATE_PATH = original_state_path

        self.assertEqual(local_server.JOBS["job-1"]["status"], "interrupted")
        self.assertEqual(local_server.JOBS["job-1"]["steps"][0]["status"], "interrupted")
        self.assertIn("server restarted", local_server.JOBS["job-1"]["error"])

    def test_runtime_summary_reports_counts_and_progress(self):
        local_server.JOBS.update(
            {
                "job-1": {"id": "job-1", "status": "running", "progress": 40, "steps": [{"id": "a", "status": "running"}]},
                "job-2": {"id": "job-2", "status": "failed", "progress": 50, "steps": []},
                "job-3": {"id": "job-3", "status": "succeeded", "progress": 100, "steps": []},
            }
        )
        local_server.GATE_SIZES.update({"cpu": 1, "asset": 1, "video": 1})
        local_server.GATES.update(
            {
                "cpu": threading.BoundedSemaphore(1),
                "asset": threading.BoundedSemaphore(1),
                "video": threading.BoundedSemaphore(1),
            }
        )

        summary = local_server.runtime_summary()

        self.assertEqual(summary["counts"]["running"], 1)
        self.assertEqual(summary["counts"]["failed"], 1)
        self.assertEqual(summary["counts"]["succeeded"], 1)
        self.assertEqual(summary["average_progress"], 40)

    def test_resolve_ui_asset_rejects_paths_outside_ui_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            ui_root = Path(tmp) / "ui"
            ui_root.mkdir()
            (ui_root / "index.html").write_text("ok", encoding="utf-8")

            self.assertEqual(
                local_server.resolve_ui_asset("index.html", ui_root),
                (ui_root / "index.html").resolve(),
            )
            for unsafe in (
                "../secret.txt",
                "%2e%2e/secret.txt",
                "..%2fsecret.txt",
                r"..\secret.txt",
                "C:/Users/user/.ssh/id_rsa",
                r"C:\Users\user\.ssh\id_rsa",
                r"\\server\share\secret.txt",
                "/etc/passwd",
            ):
                with self.subTest(unsafe=unsafe):
                    with self.assertRaises(ValueError):
                        local_server.resolve_ui_asset(unsafe, ui_root)

    def test_browser_origin_allows_only_matching_loopback_origin(self):
        self.assertTrue(local_server.browser_origin_allowed(None, "127.0.0.1:8765"))
        self.assertTrue(
            local_server.browser_origin_allowed(
                "http://127.0.0.1:8765",
                "127.0.0.1:8765",
            )
        )
        self.assertTrue(
            local_server.browser_origin_allowed(
                "http://localhost:8765",
                "localhost:8765",
            )
        )
        for origin, host in (
            ("https://evil.example", "127.0.0.1:8765"),
            ("http://127.0.0.1:9999", "127.0.0.1:8765"),
            ("http://evil.example:8765", "evil.example:8765"),
            ("null", "127.0.0.1:8765"),
        ):
            with self.subTest(origin=origin, host=host):
                self.assertFalse(local_server.browser_origin_allowed(origin, host))

    def test_http_server_blocks_ui_escape_and_cross_origin_post(self):
        server = local_server.ThreadingHTTPServer(("127.0.0.1", 0), local_server.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base_url = f"http://127.0.0.1:{server.server_port}"
        try:
            with self.assertRaises(urllib.error.HTTPError) as traversal:
                urllib.request.urlopen(f"{base_url}/ui/%2e%2e/README.md")
            self.assertEqual(traversal.exception.code, 400)

            request = urllib.request.Request(
                f"{base_url}/api/health",
                data=b"{}",
                headers={
                    "Content-Type": "application/json",
                    "Origin": "https://evil.example",
                },
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as cross_origin:
                urllib.request.urlopen(request)
            self.assertEqual(cross_origin.exception.code, 403)

            with urllib.request.urlopen(f"{base_url}/api/health") as response:
                self.assertIsNone(response.headers.get("Access-Control-Allow-Origin"))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
