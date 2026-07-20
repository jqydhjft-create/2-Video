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

    def test_model_catalog_request_returns_fixed_apimart_models(self):
        self.assertTrue(hasattr(local_server, "model_catalog_request"), "model_catalog_request helper is missing")
        result = local_server.model_catalog_request({"api_key": "session-secret"})

        self.assertEqual(result["source_kind"], "fixed_apimart_workflow")
        self.assertEqual(result["image_models"], ["gpt-image-2"])
        self.assertEqual(result["video_models"], ["doubao-seedance-2.0"])
        self.assertNotIn("session-secret", json.dumps(result))

    def test_parse_task_array_accepts_common_wrapper_objects(self):
        tasks = local_server.parse_task_array(
            json.dumps({"video_tasks": [{"id": "group_001", "prompt": "motion"}]}),
            "video_tasks_text",
        )

        self.assertEqual(tasks, [{"id": "group_001", "prompt": "motion"}])

    def test_parse_task_array_reports_schema_file_import(self):
        with self.assertRaisesRegex(ValueError, "schema"):
            local_server.parse_task_array(
                json.dumps({"$schema": "https://json-schema.org/draft/2020-12/schema", "type": "array"}),
                "video_tasks_text",
            )

    def test_delete_job_removes_finished_job_and_persists_state(self):
        local_server.JOBS["job-1"] = {
            "id": "job-1",
            "status": "failed",
            "steps": [],
            "logs": ["boom"],
        }
        local_server.JOB_THREADS["job-1"] = threading.Thread(target=lambda: None)

        original_state_path = local_server.RUNTIME_STATE_PATH
        with tempfile.TemporaryDirectory() as tmp:
            local_server.RUNTIME_STATE_PATH = Path(tmp) / "runtime_state.json"
            try:
                deleted = local_server.delete_job("job-1")
                persisted = json.loads(local_server.RUNTIME_STATE_PATH.read_text(encoding="utf-8"))
            finally:
                local_server.RUNTIME_STATE_PATH = original_state_path

        self.assertEqual(deleted["id"], "job-1")
        self.assertNotIn("job-1", local_server.JOBS)
        self.assertNotIn("job-1", local_server.JOB_THREADS)
        self.assertEqual(persisted["jobs"], [])

    def test_delete_job_rejects_running_job(self):
        local_server.JOBS["job-1"] = {"id": "job-1", "status": "running", "steps": [], "logs": []}

        with self.assertRaisesRegex(RuntimeError, "running"):
            local_server.delete_job("job-1")

        self.assertIn("job-1", local_server.JOBS)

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

    def test_model_catalog_query_returns_fixed_apimart_models(self):
        self.assertTrue(hasattr(local_server, "model_catalog_query"), "model_catalog_query helper is missing")
        result = local_server.model_catalog_query({"base_url": ["https://models.example/v1"]})

        self.assertEqual(result["source_kind"], "fixed_apimart_workflow")
        self.assertEqual(result["models"], ["gpt-image-2", "doubao-seedance-2.0"])

    def test_generic_model_discovery_helpers_are_removed(self):
        removed = (
            "candidate_model_urls",
            "fetch_apimart_website_models",
            "website_slug_for_model",
            "display_model_from_slug",
            "canonical_model_variants",
            "hinted_model_variants",
            "merge_model_catalogs",
            "classify_model",
            "classify_model_item",
        )

        for name in removed:
            with self.subTest(name=name):
                self.assertFalse(hasattr(local_server, name))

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

    def test_save_input_texts_writes_structured_task_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "episode_lab"
            saved = local_server.save_input_texts(
                project,
                {
                    "asset_tasks_text": json.dumps(
                        [{"id": "character_001", "prompt": "portrait", "size": "9:16", "resolution": "2k"}]
                    ),
                    "video_tasks_text": json.dumps(
                        [{"id": "group_001", "prompt": "motion", "size": "9:16", "resolution": "720p"}]
                    ),
                },
            )

            paths = local_server.project_paths(project)
            asset_tasks = json.loads(paths["asset_tasks"].read_text(encoding="utf-8"))
            video_tasks = json.loads(paths["video_tasks"].read_text(encoding="utf-8"))
            input_asset_tasks = json.loads((project / "input" / "asset_tasks.json").read_text(encoding="utf-8"))
            input_video_tasks = json.loads((project / "input" / "video_tasks.json").read_text(encoding="utf-8"))

        self.assertEqual(asset_tasks[0]["id"], "character_001")
        self.assertEqual(video_tasks[0]["id"], "group_001")
        self.assertEqual(input_asset_tasks[0]["id"], "character_001")
        self.assertEqual(input_video_tasks[0]["id"], "group_001")
        self.assertEqual(saved["asset_tasks.json"], str(paths["asset_tasks"]))
        self.assertEqual(saved["video_tasks.json"], str(paths["video_tasks"]))
        self.assertEqual(saved["input/asset_tasks.json"], str(project / "input" / "asset_tasks.json"))
        self.assertEqual(saved["input/video_tasks.json"], str(project / "input" / "video_tasks.json"))

    def test_save_input_texts_archives_uploaded_source_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "episode_lab"
            saved = local_server.save_input_texts(
                project,
                {
                    "video_tasks_text": json.dumps(
                        [{"id": "group_001", "prompt": "motion", "size": "9:16", "resolution": "720p"}]
                    ),
                    "video_tasks_file": {
                        "name": "../skill-video-output.json",
                        "text": json.dumps({"video_tasks": [{"id": "group_001", "prompt": "motion"}]}),
                    },
                },
            )

            archived = project / "input" / "skill-video-output.json"
            archived_text = archived.read_text(encoding="utf-8")

        self.assertEqual(archived_text, json.dumps({"video_tasks": [{"id": "group_001", "prompt": "motion"}]}))
        self.assertEqual(saved["input/skill-video-output.json"], str(archived))

    def test_project_state_counts_input_task_files_when_work_files_are_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "episode_lab"
            paths = local_server.project_paths(project)
            paths["input_asset_tasks"].parent.mkdir(parents=True)
            paths["input_asset_tasks"].write_text(json.dumps([{"id": "asset_001", "prompt": "portrait"}]), encoding="utf-8")
            paths["input_video_tasks"].write_text(json.dumps([{"id": "group_001", "prompt": "motion"}]), encoding="utf-8")

            state = local_server.server_storyboard_view(project)

        self.assertEqual(state["asset_tasks"], 1)
        self.assertEqual(state["video_tasks"], 1)
        self.assertTrue(state["asset_tasks_exists"])
        self.assertTrue(state["video_tasks_exists"])

    def test_save_input_texts_rejects_malformed_task_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "episode_lab"
            with self.assertRaisesRegex(ValueError, "asset_tasks_text"):
                local_server.save_input_texts(project, {"asset_tasks_text": json.dumps([{"id": "missing_prompt"}])})

    def test_build_job_creates_asset_stage_without_prepare(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "episode_lab"
            job = local_server.build_job(
                "job-1",
                {
                    "project": str(project),
                    "mode": "assets",
                    "resolution": "720p",
                    "asset_concurrency": 3,
                    "video_concurrency": 2,
                },
            )

        self.assertEqual(job["status"], "queued")
        self.assertEqual(job["progress"], 0)
        self.assertEqual(
            [step["id"] for step in job["steps"]],
            ["generate-assets"],
        )
        self.assertTrue(all(step["status"] == "queued" for step in job["steps"]))

    def test_build_job_creates_video_stage_without_prepare(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "episode_lab"
            job = local_server.build_job("job-1", {"project": str(project), "mode": "videos"})

        self.assertEqual([step["id"] for step in job["steps"]], ["generate-videos", "check"])

    def test_build_job_rejects_full_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "episode_lab"
            with self.assertRaisesRegex(ValueError, "unsupported mode"):
                local_server.build_job("job-1", {"project": str(project), "mode": "full"})

    def test_resume_rebuilds_legacy_prepare_steps(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "episode_lab"
            local_server.JOBS["legacy-job"] = {
                "id": "legacy-job",
                "mode": "assets",
                "project": str(project),
                "status": "failed",
                "resume_count": 0,
                "logs": [],
                "progress": 0,
                "steps": [
                    {"id": "prepare-assets", "status": "failed", "gate": "cpu", "command": ["python", "old"]},
                    {"id": "generate-assets", "status": "queued", "gate": "asset", "command": ["python", "old"]},
                ],
            }

            original_state_path = local_server.RUNTIME_STATE_PATH
            local_server.RUNTIME_STATE_PATH = Path(tmp) / "runtime_state.json"
            try:
                job = local_server.resume_job("legacy-job", {"project": str(project), "mode": "assets"})
            finally:
                local_server.RUNTIME_STATE_PATH = original_state_path

        self.assertEqual([step["id"] for step in job["steps"]], ["generate-assets"])
        self.assertNotIn("prepare-assets", str(job["steps"]))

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
