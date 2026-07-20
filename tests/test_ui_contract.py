import unittest
from pathlib import Path


UI_PATH = Path(__file__).resolve().parents[1] / "ui" / "index.html"


class UIContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = UI_PATH.read_text(encoding="utf-8")

    def test_required_desktop_regions_are_present(self):
        markers = (
            'id="projectOverview"',
            'id="workspaceTabs"',
            'data-workspace="jobs"',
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

    def test_advanced_settings_remains_fixed_apimart_workflow(self):
        self.assertIn("gpt-image-2", self.html)
        self.assertIn("doubao-seedance-2.0", self.html)
        self.assertNotIn('id="provider"', self.html)
        self.assertNotIn("requestTemplate", self.html)
        self.assertNotIn("customApi", self.html)
        self.assertNotIn("custom_api", self.html)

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

    def test_structured_task_import_controls_replace_storyboard_inputs(self):
        required = (
            'id="assetTasksFile"',
            'id="videoTasksFile"',
            'id="assetTasksText"',
            'id="videoTasksText"',
            "asset_tasks_text",
            "video_tasks_text",
            'id="runAssets"',
            'id="runVideos"',
        )
        forbidden = (
            'id="storyboardFile"',
            'id="assetPromptsFile"',
            'id="storyboardText"',
            'id="assetPromptsText"',
            'id="runFull"',
            'data-workspace="storyboard"',
            'data-tab="storyboard"',
        )

        for marker in required:
            with self.subTest(required=marker):
                self.assertIn(marker, self.html)
        for marker in forbidden:
            with self.subTest(forbidden=marker):
                self.assertNotIn(marker, self.html)

    def test_storyboard_prompt_ui_code_is_removed(self):
        forbidden = (
            "function parseAssetPrompts",
            "function storyboardGroups",
            "function renderStoryboard",
            "storyBoard",
            "refsFor(",
            "matchedAssets(",
            "state.storyboard",
            "state.assetPromptsText",
            "legacy storyboard",
            "asset prompts",
        )

        for marker in forbidden:
            with self.subTest(marker=marker):
                self.assertNotIn(marker, self.html)

    def function_source(self, start, end):
        start_index = self.html.index(start)
        end_index = self.html.index(end, start_index)
        return self.html[start_index:end_index]

    def test_model_refresh_ui_is_removed(self):
        self.assertNotIn('id="refreshModels"', self.html)
        self.assertNotIn('id="modelCatalogOutput"', self.html)
        self.assertNotIn("async function refreshModels()", self.html)

    def test_runtime_gate_and_video_resolution_controls_are_removed(self):
        forbidden = (
            'id="videoResolution"',
            'id="maxCpuJobs"',
            'id="maxAssetJobs"',
            'id="maxVideoJobs"',
            'id="gateSummary"',
            "视频分辨率",
            "CPU 闸门",
            "资产闸门",
            "视频闸门",
            'value("videoResolution")',
            'value("maxCpuJobs")',
            'value("maxAssetJobs")',
            'value("maxVideoJobs")',
        )

        for marker in forbidden:
            with self.subTest(marker=marker):
                self.assertNotIn(marker, self.html)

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

    def test_jobs_list_has_pagination_and_delete_controls(self):
        markers = (
            'id="jobsPagination"',
            'id="prevJobsPage"',
            'id="jobsPageLabel"',
            'id="nextJobsPage"',
            "jobsPage: 1",
            "jobsPageSize:",
            "function updateJobsPagination",
            "function deleteJob(jobId)",
            'class="danger delete-job"',
            "method: \"DELETE\"",
            "/api/jobs/${encodeURIComponent(jobId)}",
        )

        missing = [marker for marker in markers if marker not in self.html]
        self.assertFalse(missing, f"Missing job pagination/delete markers: {missing}")

    def test_task_import_accepts_wrappers_and_reports_schema_files(self):
        markers = (
            "function normalizeTaskFilePayload(parsed, targetId)",
            "parsed.$schema",
            "video_tasks",
            "asset_tasks",
            "Task file looks like a JSON schema",
        )

        missing = [marker for marker in markers if marker not in self.html]
        self.assertFalse(missing, f"Missing task import normalization markers: {missing}")

    def test_task_import_preserves_source_files_for_project_input(self):
        markers = (
            "taskSourceFiles:",
            "state.taskSourceFiles.asset",
            "state.taskSourceFiles.video",
            "asset_tasks_file:",
            "video_tasks_file:",
            "name: file.name",
            "text",
        )

        missing = [marker for marker in markers if marker not in self.html]
        self.assertFalse(missing, f"Missing task source file preservation markers: {missing}")

    def test_run_buttons_require_imported_task_files_before_queueing(self):
        source = self.function_source("async function startRun(mode)", "async function resumeJob(jobId)")

        self.assertIn('mode === "assets" && !state.assetTaskCount && !value("assetTasksText")', source)
        self.assertIn('mode === "videos" && !state.videoTaskCount && !value("videoTasksText")', source)
        self.assertIn("请先导入并保存图片任务 JSON", source)
        self.assertIn("请先检查图片输出，然后导入并保存视频任务 JSON", source)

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

    def test_overview_uses_task_import_readiness(self):
        markers = (
            "assetTaskCount: 0",
            "videoTaskCount: 0",
            "state.assetTaskCount",
            "state.videoTaskCount",
        )
        missing = [marker for marker in markers if marker not in self.html]
        self.assertFalse(missing, f"Missing task readiness markers: {missing}")


if __name__ == "__main__":
    unittest.main()
