import unittest
from pathlib import Path


UI_PATH = Path(__file__).resolve().parents[1] / "ui" / "index.html"


class UIContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = UI_PATH.read_text(encoding="utf-8")

    def test_required_desktop_regions_are_present(self):
        markers = (
            'id="projectSwitcher"',
            'id="projectOverview"',
            'id="nextAction"',
            'id="workspaceTabs"',
            'data-workspace="jobs"',
            'data-workspace="storyboard"',
            'data-workspace="outputs"',
            'data-workspace="inputs"',
            'id="advancedSettings"',
        )

        for marker in markers:
            with self.subTest(marker=marker):
                self.assertTrue(marker in self.html, f"Missing UI marker: {marker}")

    def test_mobile_specific_layout_is_absent(self):
        forbidden = "max-width: 720px"
        self.assertTrue(forbidden not in self.html, f"Forbidden UI marker present: {forbidden}")
        forbidden = "mobile-nav"
        self.assertTrue(forbidden not in self.html, f"Forbidden UI marker present: {forbidden}")

    def test_model_errors_are_scoped_to_settings(self):
        markers = (
            'id="settingsStatus"',
            'setStatus("settingsStatus", error.message, "bad")',
        )

        for marker in markers:
            with self.subTest(marker=marker):
                self.assertTrue(marker in self.html, f"Missing UI marker: {marker}")

    def test_next_action_support_markers_are_present(self):
        markers = (
            "next-action-create",
            "next-action-import",
            "next-action-assets",
            "next-action-resume",
            "next-action-videos",
            "next-action-outputs",
        )

        for marker in markers:
            with self.subTest(marker=marker):
                self.assertTrue(marker in self.html, f"Missing UI marker: {marker}")


if __name__ == "__main__":
    unittest.main()
