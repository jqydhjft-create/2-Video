# Desktop UX and Release Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver a desktop-first project dashboard, a verified source ZIP, and the first safe publication to `jqydhjft-create/2-Video`.

**Architecture:** Keep the Python standard-library server and single-file HTML application. Reorganize the existing DOM and reuse its API functions, add small UI state helpers inside the page, and implement packaging as a standalone Python standard-library module with an explicit runtime allowlist.

**Tech Stack:** Python 3 standard library, `unittest`, HTML/CSS, vanilla JavaScript, PowerShell entrypoints, Git/GitHub.

---

## File Map

- Modify `ui/index.html`: desktop dashboard, workspace tabs, advanced-settings panel, pending states, next-action derivation, and scoped errors.
- Create `tests/test_ui_contract.py`: static UI contract checks for required desktop regions and release-blocking copy regressions.
- Create `scripts/package_release.py`: deterministic allowlist-based ZIP builder and archive verifier.
- Create `tests/test_package_release.py`: package inclusion, exclusion, path-safety, and verification tests.
- Create `.gitignore`: exclude secrets, runtime data, local projects, caches, media, temporary design files, and release output.
- Modify `README.md`: desktop workflow, configuration safety, test, package, and release instructions.
- Modify `.codex-plugin/plugin.json`: normalize release version and developer metadata if required by final validation.

### Task 1: Lock the Desktop UI Contract

**Files:**

- Create: `tests/test_ui_contract.py`
- Test: `tests/test_ui_contract.py`

- [ ] **Step 1: Write the failing structural tests**

```python
import unittest
from pathlib import Path


UI_PATH = Path(__file__).resolve().parents[1] / "ui" / "index.html"


class UiContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = UI_PATH.read_text(encoding="utf-8")

    def test_desktop_dashboard_regions_exist(self):
        for marker in (
            'id="projectSwitcher"',
            'id="projectOverview"',
            'id="nextAction"',
            'id="workspaceTabs"',
            'data-workspace="jobs"',
            'data-workspace="storyboard"',
            'data-workspace="outputs"',
            'data-workspace="inputs"',
            'id="advancedSettings"',
        ):
            self.assertIn(marker, self.html)

    def test_mobile_specific_layout_is_not_added(self):
        self.assertNotIn("max-width: 720px", self.html)
        self.assertNotIn("mobile-nav", self.html)

    def test_model_errors_are_scoped_to_settings(self):
        self.assertIn('id="settingsStatus"', self.html)
        self.assertIn('setStatus("settingsStatus", error.message, "bad")', self.html)

    def test_next_action_supports_required_states(self):
        for state in ("create", "import", "assets", "resume", "videos", "outputs"):
            self.assertIn(f'next-action-{state}', self.html)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run the UI contract and verify RED**

Run: `python -m unittest tests.test_ui_contract -v`

Expected: FAIL because the existing page has no `projectOverview`, workspace tabs, advanced-settings panel, or next-action state markers.

- [ ] **Step 3: Commit the red test**

```powershell
git add tests/test_ui_contract.py
git commit -m "test: define desktop dashboard contract"
```

### Task 2: Build the Desktop Project Dashboard

**Files:**

- Modify: `ui/index.html`
- Test: `tests/test_ui_contract.py`

- [ ] **Step 1: Replace the two-column form-first shell with the approved header and overview**

The header must use this contract while retaining existing form controls in later sections:

```html
<header class="app-header">
  <div class="header-inner">
    <a class="brand" href="#" aria-label="2-Video 项目总览">
      <span class="brand-mark">2V</span>
      <span><strong>2-Video</strong><small>AI short drama production desk</small></span>
    </a>
    <label class="project-switcher">当前项目
      <select id="projectSwitcher"><option value="">未选择项目</option></select>
    </label>
    <span class="service-state" id="serverMode">检测中</span>
    <button id="openSettings" aria-controls="advancedSettings" aria-expanded="false">高级设置</button>
  </div>
</header>

<main class="app-shell">
  <section class="project-overview" id="projectOverview">
    <div>
      <p class="eyebrow">PROJECT OVERVIEW</p>
      <h1 id="overviewTitle">创建第一个视频项目</h1>
      <p id="overviewCopy">导入 storyboard.json 与 asset_prompts.md 后开始生成。</p>
    </div>
    <div class="next-action-panel">
      <span id="nextActionHint">下一步</span>
      <button class="primary" id="nextAction" data-action="create">创建项目</button>
    </div>
    <div class="summary-grid" aria-label="项目运行摘要">
      <div class="metric"><strong id="metricProgress">0%</strong><span>总进度</span></div>
      <div class="metric"><strong id="metricRunning">0</strong><span>运行中</span></div>
      <div class="metric"><strong id="metricFailed">0</strong><span>异常</span></div>
      <div class="metric"><strong id="metricOutputs">0</strong><span>产出</span></div>
    </div>
    <div class="progress-bar"><div id="globalProgressBar"></div></div>
    <div id="runtimeStatus" class="status">正在连接本地服务。</div>
  </section>
```

Remove the old mobile media query and use desktop constraints:

```css
.header-inner,.app-shell { width:min(1560px,calc(100vw - 48px)); margin:0 auto; }
.app-shell { min-width:976px; padding:24px 0 36px; }
.project-overview { display:grid; grid-template-columns:minmax(0,1fr) 360px; gap:20px; }
.project-overview .summary-grid { grid-column:1/-1; grid-template-columns:repeat(4,minmax(0,1fr)); }
.board,.gallery { grid-template-columns:repeat(3,minmax(0,1fr)); }
@media (min-width:1680px) { .board,.gallery { grid-template-columns:repeat(4,minmax(0,1fr)); } }
```

- [ ] **Step 2: Add the four workspace tabs and panels**

```html
<nav class="workspace-tabs" id="workspaceTabs" aria-label="项目工作区">
  <button class="active" data-tab="jobs">任务</button>
  <button data-tab="storyboard">分镜看板</button>
  <button data-tab="outputs">输出预览</button>
  <button data-tab="inputs">项目输入</button>
</nav>
<section class="workspace-panel active" data-workspace="jobs">
  <div class="jobs-split"><div class="job-list" id="jobsList"></div><div class="log-output" id="jobLogs">暂无日志</div></div>
</section>
<section class="workspace-panel" data-workspace="storyboard" hidden>
  <div class="board" id="storyBoard"></div>
</section>
<section class="workspace-panel" data-workspace="outputs" hidden>
  <div class="gallery" id="previewGrid"></div>
</section>
<section class="workspace-panel" data-workspace="inputs" hidden>
  <div id="projectInputControls"><!-- Move the existing project and input controls here without changing their IDs. --></div>
  <div id="inputStatus" class="status">等待导入输入文件。</div>
</section>
```

Move the existing job list and logs into a desktop split view, the existing board and gallery into their matching panels, and all project input controls into the inputs panel. Do not rename existing API-bound control IDs.

- [ ] **Step 3: Move configuration into the advanced-settings panel**

```html
<aside id="advancedSettings" class="settings-panel" hidden aria-labelledby="settingsTitle">
  <div class="settings-head">
    <div><p class="eyebrow">RUNTIME CONFIG</p><h2 id="settingsTitle">高级设置</h2></div>
    <button id="closeSettings" aria-label="关闭高级设置">关闭</button>
  </div>
  <!-- Existing provider, base URL, API key, model, resolution, concurrency and gate controls. -->
  <div id="settingsStatus" class="status">修改仅影响后续新任务。</div>
</aside>
<div id="settingsBackdrop" class="settings-backdrop" hidden></div>
```

Keep `apiKey` session-only. Do not include it in `appConfigPayload()`.

- [ ] **Step 4: Implement workspace and settings behavior**

```javascript
function selectWorkspace(name) {
  document.querySelectorAll("[data-workspace]").forEach(panel => {
    const active = panel.dataset.workspace === name;
    panel.hidden = !active;
    panel.classList.toggle("active", active);
  });
  document.querySelectorAll("[data-tab]").forEach(button => {
    button.classList.toggle("active", button.dataset.tab === name);
  });
}

function setSettingsOpen(open) {
  $("advancedSettings").hidden = !open;
  $("settingsBackdrop").hidden = !open;
  $("openSettings").setAttribute("aria-expanded", String(open));
}
```

Bind each tab once, bind open/close/backdrop controls, and use `Escape` to close settings.

- [ ] **Step 5: Implement explicit next-action derivation**

```javascript
function deriveNextAction() {
  const activeProject = state.projects.find(project => project.path === value("projectPath"));
  const retryable = state.jobs.find(job => ["failed", "interrupted"].includes(job.status));
  const groups = state.storyboard && Array.isArray(state.storyboard.groups) ? state.storyboard.groups : [];
  const outputCount = state.outputs.length;

  if (!activeProject) return { id:"next-action-create", action:"create", label:"创建项目", hint:"先建立本地项目目录" };
  if (!groups.length || !state.assetPromptsText.trim()) return { id:"next-action-import", action:"inputs", label:"导入项目输入", hint:"补齐分镜和资产提示词" };
  if (retryable) return { id:"next-action-resume", action:"resume", jobId:retryable.id, label:"从断点恢复", hint:"继续最近的异常任务" };
  if (!activeProject.assets) return { id:"next-action-assets", action:"assets", label:"生成资产", hint:`${groups.length} 个分镜组已就绪` };
  if (!activeProject.videos) return { id:"next-action-videos", action:"videos", label:"生成视频", hint:"参考资产已准备完成" };
  return { id:"next-action-outputs", action:"outputs", label:"查看输出", hint:`已有 ${outputCount} 个产出` };
}
```

Add `jobs` and `outputs` arrays to `state`, update them from `refreshJobs()` and `loadOutputs()`, render overview copy after project/job/output changes, and dispatch the next action to create, select inputs, run assets/videos, resume, or select outputs.

- [ ] **Step 6: Scope pending and error feedback**

```javascript
async function withPending(button, task) {
  if (button.disabled) return;
  button.disabled = true;
  button.setAttribute("aria-busy", "true");
  try { return await task(); }
  finally {
    button.disabled = false;
    button.removeAttribute("aria-busy");
  }
}
```

Use `withPending()` for create, save inputs, run, resume, save settings, and model refresh. Send model and settings failures only to `settingsStatus`; reserve `runtimeStatus` for server and job state. Do not expose a model-list 404 as project runtime state.

- [ ] **Step 7: Run UI and backend tests and verify GREEN**

Run: `python -m unittest tests.test_ui_contract -v`

Expected: all UI contract tests pass.

Run: `python -m unittest discover -s tests`

Expected: all tests pass with no failures.

- [ ] **Step 8: Commit the dashboard**

```powershell
git add ui/index.html tests/test_ui_contract.py
git commit -m "feat: add desktop project workspace"
```

### Task 3: Define Release Package Behavior with Tests

**Files:**

- Create: `tests/test_package_release.py`
- Test: `tests/test_package_release.py`

- [ ] **Step 1: Write failing package policy tests**

```python
import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts.package_release import build_archive, release_files, verify_archive


class PackageReleaseTests(unittest.TestCase):
    def test_release_files_include_runtime_and_exclude_local_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("app.py", "open_app.cmd", "README.md", "ui/index.html", "scripts/local_server.py"):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("fixture", encoding="utf-8")
            for name in (".env", "config/runtime_state.json", "projects/private/output/video.mp4", "__pycache__/app.pyc"):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("secret", encoding="utf-8")

            files = {path.relative_to(root).as_posix() for path in release_files(root)}

        self.assertIn("app.py", files)
        self.assertIn("ui/index.html", files)
        self.assertIn("scripts/local_server.py", files)
        self.assertNotIn(".env", files)
        self.assertFalse(any(name.startswith("projects/") for name in files))
        self.assertFalse(any("__pycache__" in name for name in files))

    def test_build_and_verify_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            for name in ("app.py", "open_app.cmd", "README.md", "ui/index.html", "scripts/local_server.py", "scripts/project_runtime.py", "scripts/video_pipeline.py"):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("fixture", encoding="utf-8")
            archive = build_archive(root, Path(tmp) / "2-video-v0.1.0.zip", "0.1.0")
            report = verify_archive(archive)

        self.assertEqual(report["version"], "0.1.0")
        self.assertGreater(report["file_count"], 0)

    def test_verify_rejects_traversal_member(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "bad.zip"
            with zipfile.ZipFile(archive, "w") as handle:
                handle.writestr("../secret.txt", "bad")
            with self.assertRaisesRegex(ValueError, "unsafe archive member"):
                verify_archive(archive)
```

- [ ] **Step 2: Run package tests and verify RED**

Run: `python -m unittest tests.test_package_release -v`

Expected: ERROR because `scripts.package_release` does not exist.

- [ ] **Step 3: Commit the red test**

```powershell
git add tests/test_package_release.py
git commit -m "test: define release archive policy"
```

### Task 4: Implement and Verify the Release Builder

**Files:**

- Create: `scripts/package_release.py`
- Modify: `README.md`
- Test: `tests/test_package_release.py`

- [ ] **Step 1: Implement the allowlist and safety checks**

```python
from __future__ import annotations

import argparse
import json
import shutil
import tempfile
import zipfile
from pathlib import Path, PurePosixPath


ROOT_FILES = {"app.py", "open_app.cmd", "open_control_panel.cmd", "README.md", ".mcp.json"}
ROOT_DIRS = {".codex-plugin", "config", "integrations", "scripts", "skills", "templates", "ui"}
EXCLUDED_PARTS = {".git", ".superpowers", "__pycache__", ".pytest_cache", "dist"}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".log"}
REQUIRED_FILES = {"app.py", "open_app.cmd", "README.md", "ui/index.html", "scripts/local_server.py", "scripts/video_pipeline.py"}


def release_files(root: Path):
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if relative.name in ROOT_FILES or relative.parts[0] in ROOT_DIRS:
            if not EXCLUDED_PARTS.intersection(relative.parts) and path.suffix.lower() not in EXCLUDED_SUFFIXES:
                yield path


def safe_member(name: str) -> bool:
    member = PurePosixPath(name)
    return not member.is_absolute() and ".." not in member.parts
```

- [ ] **Step 2: Implement archive build and verification**

```python
def build_archive(root: Path, destination: Path, version: str) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    files = list(release_files(root))
    names = {path.relative_to(root).as_posix() for path in files}
    missing = REQUIRED_FILES - names
    if missing:
        raise ValueError(f"missing required release files: {', '.join(sorted(missing))}")
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        archive.writestr("RELEASE.json", json.dumps({"name":"2-video", "version":version}, indent=2))
        for path in files:
            archive.write(path, path.relative_to(root).as_posix())
    return destination


def verify_archive(archive_path: Path) -> dict[str, object]:
    with zipfile.ZipFile(archive_path) as archive:
        names = set(archive.namelist())
        for name in names:
            if not safe_member(name):
                raise ValueError(f"unsafe archive member: {name}")
        missing = REQUIRED_FILES - names
        if missing:
            raise ValueError(f"archive missing required files: {', '.join(sorted(missing))}")
        metadata = json.loads(archive.read("RELEASE.json"))
    return {"version": metadata["version"], "file_count": len(names), "path": str(archive_path)}
```

The CLI parses `--version`, defaults the destination to `dist/2-video-v<version>.zip`, builds the archive, verifies it, and prints the JSON report. It exits non-zero on any failure.

- [ ] **Step 3: Run package tests and verify GREEN**

Run: `python -m unittest tests.test_package_release -v`

Expected: all package tests pass.

- [ ] **Step 4: Document packaging and release usage**

Add these commands to `README.md`:

```powershell
python -m unittest discover -s tests
python scripts\package_release.py --version 0.1.0
python scripts\package_release.py --version 0.1.0 --verify-only dist\2-video-v0.1.0.zip
```

Document that API keys belong in environment variables or the session-only UI field and that `projects/`, runtime logs, and `dist/` are not tracked.

- [ ] **Step 5: Commit the package builder**

```powershell
git add scripts/package_release.py tests/test_package_release.py README.md
git commit -m "build: add verified source release package"
```

### Task 5: Add Repository Hygiene and Release Metadata

**Files:**

- Create: `.gitignore`
- Modify: `.codex-plugin/plugin.json`
- Modify: `README.md`

- [ ] **Step 1: Add the repository ignore policy**

```gitignore
.env
.env.*
!.env.example
*.pem
*.key
__pycache__/
*.py[cod]
.pytest_cache/
.coverage
.superpowers/
dist/
config/runtime_state.json
config/runtime_errors.jsonl
projects/
examples/*/output/
*.log
Thumbs.db
.DS_Store
```

- [ ] **Step 2: Normalize release metadata**

Set the plugin version to `0.1.0`, developer name to `jqydhjft-create`, and retain the existing runtime and integration paths. Add the repository URL to README release notes rather than inventing unsupported manifest fields.

- [ ] **Step 3: Validate the candidate tracked file set**

Run: `git status --short --ignored`

Expected: local project data, caches, runtime state, `dist/`, and `.superpowers/` show as ignored; source, tests, documentation, templates, and selected example inputs remain candidates.

Remove generated media and example error logs from the candidate set. Retain only deterministic example input/config/task JSON needed for documentation; do not commit multi-megabyte example output media.

- [ ] **Step 4: Commit repository hygiene**

```powershell
git add .gitignore .codex-plugin/plugin.json README.md
git commit -m "chore: prepare repository for public release"
```

### Task 6: Full Verification, Package Smoke Test, and Browser Acceptance

**Files:**

- Verify: all tracked source and tests
- Create locally: `dist/2-video-v0.1.0.zip`

- [ ] **Step 1: Run complete automated verification**

Run: `python -m unittest discover -s tests`

Expected: all tests pass with zero failures.

Run: `python -m py_compile app.py scripts\app_config.py scripts\local_server.py scripts\project_runtime.py scripts\video_pipeline.py scripts\package_release.py`

Expected: exit code 0.

- [ ] **Step 2: Run a release-candidate secret scan**

Inspect `git ls-files` candidates for private-key headers, bearer tokens, common API-key assignments, `.env` files, runtime logs, and machine-specific project paths. Known placeholder strings and environment-variable names are allowed; any credential-like value or local project payload stops release.

- [ ] **Step 3: Build and inspect the ZIP**

Run: `python scripts\package_release.py --version 0.1.0`

Expected: JSON reports version `0.1.0`, a non-zero file count, and `dist/2-video-v0.1.0.zip`.

Extract the ZIP into a temporary directory, run the packaged compile command, launch `python app.py`, then verify:

```text
GET /api/health -> 200 with ok=true
GET /ui/ -> 200 and contains id="projectOverview"
```

- [ ] **Step 4: Perform desktop browser acceptance**

Use the local server and verify at 1024px, 1280px, and 1920px:

- Header, project selector, server state, and settings entry are visible.
- Overview states and next action update with the active project.
- Jobs, Storyboard, Outputs, and Project Inputs tabs switch without reload.
- Advanced Settings opens, closes, preserves API key only in memory, saves config, and scopes model errors locally.
- Job cards, logs, resume actions, storyboard cards, and output previews render.
- No `not found` text appears in the overview or runtime summary.
- No horizontal document overflow occurs at 1024px.

- [ ] **Step 5: Review the Git candidate**

Run: `git status --short`

Run: `git diff --check`

Run: `git ls-files`

Expected: no runtime data, media outputs, credentials, `.superpowers`, or ZIP is tracked.

### Task 7: Publish Source and Release Artifact

**Files:**

- Git remote: `https://github.com/jqydhjft-create/2-Video.git`
- Release artifact: `dist/2-video-v0.1.0.zip`

- [ ] **Step 1: Add and verify the remote**

```powershell
git remote add origin https://github.com/jqydhjft-create/2-Video.git
git ls-remote origin
```

Expected: the remote remains empty immediately before first push. If it is no longer empty, stop and inspect before reconciling histories.

- [ ] **Step 2: Create the verified source commit**

Stage the reviewed source candidate explicitly, inspect `git diff --cached --stat` and `git diff --cached --check`, then commit:

```powershell
git commit -m "feat: release 2-video desktop pipeline v0.1.0"
```

- [ ] **Step 3: Push main**

Run: `git push -u origin main`

Expected: `main` is created on `jqydhjft-create/2-Video` and tracks `origin/main`.

- [ ] **Step 4: Create the release when GitHub CLI authentication is available**

Run: `gh auth status`

If authenticated for the target account:

```powershell
gh release create v0.1.0 dist\2-video-v0.1.0.zip --repo jqydhjft-create/2-Video --title "2-Video v0.1.0" --notes "Desktop-first local control console, resumable generation jobs, hot configuration, storyboard board, runtime summary, and verified source package."
```

If `gh` is unavailable or unauthenticated, report source publication as complete and provide the verified local ZIP path without committing the archive.

- [ ] **Step 5: Verify publication**

Run: `git status --short --branch`

Run: `git ls-remote --heads origin main`

If a GitHub release was created, run: `gh release view v0.1.0 --repo jqydhjft-create/2-Video`

Expected: clean local source state, `main` exists remotely at the local commit, and the release lists the ZIP when release creation was available.
