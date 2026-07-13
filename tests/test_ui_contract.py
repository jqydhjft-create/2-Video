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

    def function_source(self, start, end):
        start_index = self.html.index(start)
        end_index = self.html.index(end, start_index)
        return self.html[start_index:end_index]

    def test_model_refresh_posts_secret_in_json_body(self):
        source = self.function_source("async function refreshModels()", "function fillSelect")

        self.assertTrue('api("/api/models", {' in source, "refreshModels must call the fixed model endpoint")
        self.assertTrue('method: "POST"' in source, "refreshModels must use POST")
        self.assertTrue("body: JSON.stringify({" in source, "refreshModels must send a JSON body")
        self.assertTrue("URLSearchParams" not in source, "refreshModels must not put secrets in the query string")

    def test_paid_operations_and_polling_use_shared_guards(self):
        markers = (
            "pendingOperations: new Set()",
            "pollInFlight: false",
            "state.pendingOperations.has(operationKey)",
            "state.pendingOperations.add(operationKey)",
            "state.pendingOperations.delete(operationKey)",
            "if (state.pollInFlight) return",
            "state.pollInFlight = true",
            "state.pollInFlight = false",
        )
        missing = [marker for marker in markers if marker not in self.html]
        self.assertFalse(missing, f"Missing shared guard markers: {missing}")

    def test_project_requests_discard_stale_responses(self):
        for start, end in (
            ("async function loadProjectState()", "async function loadOutputs()"),
            ("async function loadOutputs()", "async function detectServer()"),
        ):
            source = self.function_source(start, end)
            with self.subTest(function=start):
                self.assertTrue(
                    'const requestedProject = value("projectPath")' in source,
                    f"{start} must capture the requested project",
                )
                self.assertTrue(
                    'if (value("projectPath") !== requestedProject) return' in source,
                    f"{start} must discard stale responses",
                )

    def test_retryable_jobs_match_the_active_project(self):
        source = self.function_source("function deriveNextAction()", "function renderOverview()")

        self.assertTrue("function normalizeProjectPath" in self.html, "Missing project path normalizer")
        self.assertTrue(
            "normalizeProjectPath(job.project) === normalizeProjectPath(activeProject.path)" in source,
            "Retryable jobs must match the active project",
        )

    def test_settings_drawer_is_modal_and_manages_focus(self):
        markers = (
            'role="dialog"',
            'aria-modal="true"',
            "settingsOpener: null",
            "function focusableSettingsControls()",
            "state.settingsOpener = document.activeElement",
            "state.settingsOpener?.focus()",
            'event.key === "Tab"',
            "event.shiftKey",
        )
        missing = [marker for marker in markers if marker not in self.html]
        self.assertFalse(missing, f"Missing dialog focus markers: {missing}")

    def test_storyboard_shapes_are_normalized_before_rendering(self):
        markers = (
            "Array.isArray(refs.characters)",
            "Array.isArray(refs.crowds)",
            "Array.isArray(refs.scenes)",
            "Array.isArray(refs.props)",
            'typeof group === "object"',
            "groups.filter(group => group && typeof group === \"object\")",
            "Array.isArray(group.segments)",
            "分镜结构无效",
        )
        missing = [marker for marker in markers if marker not in self.html]
        self.assertFalse(missing, f"Missing storyboard normalization markers: {missing}")

    def test_pending_cleanup_uses_the_original_control_snapshot(self):
        source = self.function_source("async function withPending", "function initDesktopLayout")
        markers = (
            "const pendingButtons = operationButtons(operationKey, button)",
            "setButtonsPending(pendingButtons, true)",
            "setButtonsPending(pendingButtons, false)",
        )
        missing = [marker for marker in markers if marker not in source]
        self.assertFalse(missing, f"Missing pending snapshot markers: {missing}")
        self.assertNotIn(
            "setOperationButtons(operationKey, false",
            source,
            "Pending cleanup must not rediscover controls from mutable UI state",
        )

    def test_project_and_output_requests_use_monotonic_generations(self):
        contracts = (
            (
                "async function loadProjectState()",
                "async function loadOutputs()",
                "projectStateRequestGeneration: 0",
                "++state.projectStateRequestGeneration",
                "requestGeneration !== state.projectStateRequestGeneration",
            ),
            (
                "async function loadOutputs()",
                "async function detectServer()",
                "outputRequestGeneration: 0",
                "++state.outputRequestGeneration",
                "requestGeneration !== state.outputRequestGeneration",
            ),
        )
        for start, end, state_marker, increment_marker, guard_marker in contracts:
            source = self.function_source(start, end)
            missing = [
                marker
                for marker in (state_marker, increment_marker, guard_marker)
                if marker not in (self.html if marker == state_marker else source)
            ]
            with self.subTest(function=start):
                self.assertFalse(missing, f"Missing request generation markers: {missing}")

    def test_job_logs_use_job_id_and_monotonic_generation_guard(self):
        source = self.function_source("async function loadJobLogs()", "async function refreshRuntime()")
        markers = (
            "jobLogRequestGeneration: 0",
            "const requestedJobId = state.activeJobId",
            "++state.jobLogRequestGeneration",
            "requestGeneration !== state.jobLogRequestGeneration",
            "state.activeJobId !== requestedJobId",
        )
        missing = [marker for marker in markers if marker not in self.html]
        self.assertFalse(missing, f"Missing job log ownership markers: {missing}")

    def test_overview_requires_a_valid_storyboard_group(self):
        markers = (
            "function storyboardGroups()",
            "const groups = storyboardGroups();",
            "const hasStoryboard = storyboardGroups().length > 0;",
            '${hasStoryboard ? "分镜已载入" : "待导入分镜"}',
        )
        missing = [marker for marker in markers if marker not in self.html]
        self.assertFalse(missing, f"Missing storyboard readiness markers: {missing}")


if __name__ == "__main__":
    unittest.main()
