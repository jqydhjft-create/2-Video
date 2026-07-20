import importlib.util
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "video_pipeline.py"
SPEC = importlib.util.spec_from_file_location("video_pipeline", MODULE_PATH)
video_pipeline = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(video_pipeline)


class VideoPipelineTests(unittest.TestCase):
    def test_init_project_uses_flat_asset_output_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "episode_lab"
            video_pipeline.init_project(type("Args", (), {"project": project})())

            self.assertTrue((project / "output" / "assets").is_dir())
            for name in ("characters", "scenes", "props", "crowds"):
                with self.subTest(name=name):
                    self.assertFalse((project / "output" / "assets" / name).exists())

    def test_build_payload_rejects_non_apimart_provider(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaisesRegex(SystemExit, "1"):
                video_pipeline.build_payload(
                    {"id": "asset_001", "prompt": "portrait"},
                    "some-model",
                    {},
                    kind="asset",
                    provider="soullens",
                )

    def test_cli_help_exposes_only_core_workflow_commands(self):
        result = subprocess.run(
            [sys.executable, str(MODULE_PATH), "--help"],
            text=True,
            encoding="utf-8",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=True,
        )

        self.assertIn("init-project", result.stdout)
        self.assertIn("prepare-assets", result.stdout)
        self.assertIn("generate-assets", result.stdout)
        self.assertIn("prepare-videos", result.stdout)
        self.assertIn("generate-videos", result.stdout)
        self.assertIn("check", result.stdout)
        self.assertNotIn("clear-errors", result.stdout)
        self.assertNotIn("stitch", result.stdout)

        generate_help = subprocess.run(
            [sys.executable, str(MODULE_PATH), "generate-assets", "--help"],
            text=True,
            encoding="utf-8",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=True,
        )
        self.assertNotIn("--dry-run", generate_help.stdout)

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

        def fake_request_json(method, url, api_key, payload=None, *, user_agent=""):
            calls.append((method, url, api_key, payload, user_agent))
            return {"data": {"status": "succeeded"}}

        video_pipeline.request_json = fake_request_json
        try:
            result = video_pipeline.poll(
                "task-123",
                {"api": {"timeout_seconds": 1, "poll_interval_seconds": 0}},
                "https://api.apimart.ai/v1",
                "secret",
                "ua",
                "/tasks/{task_id}",
            )
        finally:
            video_pipeline.request_json = original_request_json

        self.assertEqual(result, {"data": {"status": "succeeded"}})
        parsed = urllib.parse.urlparse(calls[0][1])
        self.assertEqual(parsed.path, "/v1/tasks/task-123")
        self.assertEqual(urllib.parse.parse_qs(parsed.query), {"language": ["zh"]})

    def test_placeholder_api_key_is_rejected(self):
        self.assertTrue(video_pipeline.is_placeholder_api_key("PASTE_YOUR_KEY_HERE"))
        self.assertTrue(video_pipeline.is_placeholder_api_key("your_api_key_here"))
        self.assertFalse(video_pipeline.is_placeholder_api_key("sk-realistic-looking-value"))

    def test_selects_only_assets_referenced_by_group(self):
        manifest = {
            "character_001": {
                "name": "Alice",
                "type": "character",
                "url": "https://example.com/alice.png",
            },
            "character_002": {
                "name": "Bob",
                "type": "character",
                "url": "https://example.com/bob.png",
            },
            "scene_001": {
                "name": "Hall",
                "type": "scene",
                "url": "https://example.com/hall.png",
            },
        }
        group = {
            "references": {
                "characters": ["Alice"],
                "scenes": ["Hall"],
                "props": [],
                "crowds": [],
            }
        }

        urls = video_pipeline.asset_urls_for_group(manifest, group)

        self.assertEqual(
            urls,
            [
                "https://example.com/alice.png",
                "https://example.com/hall.png",
            ],
        )

    def test_task_signature_changes_when_resolution_changes(self):
        task = {
            "id": "group_001",
            "prompt": "walk through snow",
            "image_urls": ["https://example.com/a.png"],
            "resolution": "480p",
        }
        other = dict(task, resolution="720p")

        self.assertNotEqual(
            video_pipeline.task_signature(task, "doubao-seedance-2.0", {"resolution": "480p"}),
            video_pipeline.task_signature(other, "doubao-seedance-2.0", {"resolution": "480p"}),
        )

    def test_resolves_video_asset_ids_from_asset_manifest(self):
        manifest = {
            "character_001": {"url": "https://cdn.test/character.png"},
            "scene_001": {"urls": ["https://cdn.test/scene.png"]},
        }
        task = {
            "id": "group_001",
            "prompt": "motion",
            "asset_ids": ["character_001", "scene_001"],
        }

        resolved = video_pipeline.resolve_video_asset_references(task, manifest)

        self.assertEqual(
            resolved["image_urls"],
            ["https://cdn.test/character.png", "https://cdn.test/scene.png"],
        )
        self.assertNotIn("asset_ids", resolved)

    def test_resolves_image_with_roles_asset_ids_from_asset_manifest(self):
        manifest = {
            "character_001": {"url": "https://cdn.test/character.png"},
            "scene_001": {"url": "https://cdn.test/scene.png"},
        }
        task = {
            "id": "group_001",
            "prompt": "motion",
            "image_with_roles": [
                {"asset_id": "character_001", "role": "character"},
                {"asset_id": "scene_001", "role": "scene"},
            ],
        }

        resolved = video_pipeline.resolve_video_asset_references(task, manifest)

        self.assertEqual(
            resolved["image_with_roles"],
            [
                {"url": "https://cdn.test/character.png", "role": "character"},
                {"url": "https://cdn.test/scene.png", "role": "scene"},
            ],
        )

    def test_task_file_for_run_copies_video_tasks_from_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "episode_lab"
            paths = video_pipeline.project_paths(project)
            video_pipeline.write_json(paths["input_video_tasks"], [{"id": "group_001", "prompt": "motion"}])

            task_path = video_pipeline.task_file_for_run(paths, "video")
            copied = json.loads(paths["video_tasks"].read_text(encoding="utf-8"))

        self.assertEqual(task_path, paths["video_tasks"])
        self.assertEqual(copied, [{"id": "group_001", "prompt": "motion"}])

    def test_task_file_for_run_reports_missing_video_tasks_without_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "episode_lab"
            paths = video_pipeline.project_paths(project)

            with contextlib.redirect_stderr(io.StringIO()) as stderr:
                with self.assertRaises(SystemExit):
                    video_pipeline.task_file_for_run(paths, "video")

        self.assertIn("missing video_tasks.json", stderr.getvalue())
        self.assertIn("import and save video task JSON", stderr.getvalue())

    def test_missing_video_asset_id_fails_before_paid_request(self):
        with self.assertRaises(SystemExit):
            video_pipeline.resolve_video_asset_references(
                {"id": "group_001", "prompt": "motion", "asset_ids": ["missing_asset"]},
                {},
            )

    def test_storyboard_prompt_reads_direct_segments(self):
        group = {
            "id": 1,
            "duration": 15,
            "references": {
                "characters": ["林晚", "沈宴辞"],
                "scenes": ["律所会议室"],
                "props": ["离婚协议"],
                "crowds": [],
            },
            "camera_track": "MS Static -> CU Static",
            "rhythm": {
                "theme": "笔悬一刻",
                "axis": "协议视线轴",
                "strategy": "中景建立，特写推进",
            },
            "blocking": {
                "entry": {
                    "characters": "林晚坐长桌一侧；沈宴辞在桌对面",
                    "lighting": "冷白顶光",
                },
                "beats": ["笔尖悬停协议", "林晚睁眼"],
                "exit": {
                    "characters": "林晚抬头；沈宴辞僵坐",
                    "emotion": "林晚清醒；沈宴辞错愕",
                },
            },
            "segments": [
                {
                    "time": "t0~3s",
                    "type": "剧情时段",
                    "action": "林晚笔尖悬在离婚协议签名栏上方",
                    "lens": "MS Static",
                    "audio": "空调低频白噪",
                    "lighting": "冷白顶光均匀铺洒",
                    "dialogue": "这字，我签。",
                }
            ],
        }

        prompt = video_pipeline.storyboard_prompt(group, {})

        self.assertIn("theme: 笔悬一刻.", prompt)
        self.assertIn("camera_track: MS Static -> CU Static.", prompt)
        self.assertIn("beats: 笔尖悬停协议; 林晚睁眼.", prompt)
        self.assertIn("林晚笔尖悬在离婚协议签名栏上方", prompt)
        self.assertIn("MS Static", prompt)
        self.assertIn("空调低频白噪", prompt)
        self.assertIn("这字，我签。", prompt)

    def test_project_report_strict_flags_missing_manifest_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            paths = video_pipeline.project_paths(project)
            paths["storyboard"].parent.mkdir(parents=True)
            paths["storyboard"].write_text('{"groups": []}', encoding="utf-8")
            paths["asset_prompts"].write_text("# assets\n", encoding="utf-8")
            video_pipeline.write_json(paths["asset_tasks"], [])
            video_pipeline.write_json(paths["asset_manifest"], {})
            video_pipeline.write_json(paths["video_tasks"], [{"id": "group_001"}])
            video_pipeline.write_json(
                paths["video_manifest"],
                {"group_001": {"files": [str(project / "output" / "videos" / "missing.mp4")]}},
            )

            report = video_pipeline.project_report(project, strict=True)

        self.assertEqual(report["missing_output_files"], 1)
        self.assertFalse(report["ok"])

    def test_project_report_strict_accepts_structured_task_workflow(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            output = project / "output" / "videos" / "group_001_1.mp4"
            output.parent.mkdir(parents=True)
            output.write_bytes(b"video")
            paths = video_pipeline.project_paths(project)
            video_pipeline.write_json(paths["asset_tasks"], [{"id": "asset_001", "prompt": "portrait"}])
            video_pipeline.write_json(paths["asset_manifest"], {"asset_001": {"files": ["asset.png"]}})
            video_pipeline.write_json(paths["video_tasks"], [{"id": "group_001", "prompt": "motion"}])
            video_pipeline.write_json(paths["video_manifest"], {"group_001": {"files": [str(output)]}})

            report = video_pipeline.project_report(project, strict=True)

        self.assertTrue(report["ok"])

    def test_check_project_strict_exits_nonzero_when_report_is_not_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)

            with contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit):
                    video_pipeline.check_project(type("Args", (), {"project": project, "strict": True})())

    def test_run_batch_exits_nonzero_when_task_submission_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            paths = video_pipeline.project_paths(project)
            video_pipeline.write_json(
                paths["video_tasks"],
                [{"id": "group_001", "prompt": "motion", "image_urls": ["https://example.test/a.png"]}],
            )
            original_request_json = video_pipeline.request_json
            original_env = os.environ.get("APIMART_API_KEY")
            video_pipeline.request_json = lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("HTTP 402"))
            os.environ["APIMART_API_KEY"] = "real-key"
            try:
                with contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit):
                        video_pipeline.run_batch(
                            type("Args", (), {"project": project, "download": False, "force": False, "concurrency": 1})(),
                            "video",
                        )
            finally:
                video_pipeline.request_json = original_request_json
                if original_env is None:
                    os.environ.pop("APIMART_API_KEY", None)
                else:
                    os.environ["APIMART_API_KEY"] = original_env


if __name__ == "__main__":
    unittest.main()
