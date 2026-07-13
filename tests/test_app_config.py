import importlib.util
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "app_config.py"
SPEC = importlib.util.spec_from_file_location("app_config", MODULE_PATH)
app_config = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(app_config)


class AppConfigTests(unittest.TestCase):
    def test_load_app_config_merges_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "app_config.json"
            path.write_text('{"server":{"port":9999},"pipeline":{"models":{"seedance":"custom-model"}}}', encoding="utf-8")

            loaded = app_config.load_app_config(path)

        self.assertEqual(loaded["server"]["host"], "127.0.0.1")
        self.assertEqual(loaded["server"]["port"], 9999)
        self.assertEqual(loaded["pipeline"]["models"]["image2"], "gpt-image-2")
        self.assertEqual(loaded["pipeline"]["models"]["seedance"], "custom-model")

    def test_save_app_config_persists_merged_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "app_config.json"

            saved = app_config.save_app_config({"projects": {"default_name": "episode_lab"}}, path)
            reloaded = app_config.load_app_config(path)

        self.assertEqual(saved["projects"]["default_name"], "episode_lab")
        self.assertEqual(reloaded["projects"]["default_name"], "episode_lab")
        self.assertEqual(reloaded["server"]["port"], 8765)


if __name__ == "__main__":
    unittest.main()
