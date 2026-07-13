import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "video_pipeline.py"
SPEC = importlib.util.spec_from_file_location("video_pipeline", MODULE_PATH)
video_pipeline = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(video_pipeline)


class VideoPipelineTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
