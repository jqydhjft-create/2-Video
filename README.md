# Image2 Video Pipeline

`Image2 Video Pipeline` is a standalone local application for turning
`storyboard.json` and `asset_prompts.md` into image-generation tasks, video-generation
tasks, manifests, downloaded outputs, and a browser-based control console.

The Codex/MCP files in this repository are optional integration layers. The app itself
is the local Python server plus the browser UI.

## Desktop workflow

The control console is designed for desktop browsers. Select or create a project,
review its status and next action in the overview, then move between four workspace
tabs without reloading the page: **Jobs**, **Storyboard**, **Output Preview**, and
**Project Inputs**. Jobs and logs share a split view; the other tabs keep project
source material, storyboard state, and generated media separated.

Base URL, fixed APIMart model IDs, resolution, concurrency, and gate controls live
in the **Advanced Settings** panel. Saved non-secret settings apply to subsequent
jobs. API keys must come from environment variables or the session-only API Key
field; the field remains in browser memory for the current session and is never
written to app or project configuration.

## Run the app

Open the control console:

```powershell
.\open_app.cmd
```

Or start the server manually:

```powershell
python app.py
```

Then open [http://127.0.0.1:8765/ui/](http://127.0.0.1:8765/ui/).

## CLI workflow

Create a project:

```powershell
python scripts\video_pipeline.py init-project .\projects\my_project
```

Put `storyboard.json` and `asset_prompts.md` into `input/`, then run:

```powershell
python scripts\video_pipeline.py prepare-assets .\projects\my_project
python scripts\video_pipeline.py generate-assets .\projects\my_project --download
python scripts\video_pipeline.py prepare-videos .\projects\my_project
python scripts\video_pipeline.py generate-videos .\projects\my_project --download
python scripts\video_pipeline.py check .\projects\my_project --strict
```

## Layout

- `app.py`: standalone application entrypoint
- `config/app_config.json`: application-wide defaults for the local server and UI
- `scripts/local_server.py`: local HTTP server for the browser UI and job execution
- `scripts/video_pipeline.py`: batch pipeline CLI
- `ui/index.html`: browser control console
- `projects/`: local project workspace folders

## Preferred entrypoints

- Start the app UI: `.\open_app.cmd`
- Start the app server directly: `python app.py`

## Configuration Layers

- `config/app_config.json`: app-wide defaults used by the server and control console
- `projects/<name>/config/config.json`: project-specific pipeline settings
- Environment variables: per-run overrides for API keys, models, and endpoints

New projects created from the control console inherit their initial pipeline config
from `config/app_config.json`.

Local `projects/` content, generated runtime state and logs, and `dist/` archives are
working data, not release source data. They are intentionally omitted from source
release packages, along with caches and `.env` files.

## Package

Source releases are published from
[https://github.com/jqydhjft-create/2-Video](https://github.com/jqydhjft-create/2-Video).

Build the versioned source release:

```powershell
python scripts\package_release.py --version 0.1.0
```

The builder writes and structurally verifies a temporary archive in `dist/`, then
atomically replaces any previous archive at the destination only after verification
succeeds. The generated release ZIP remains ignored and is attached to GitHub
Releases; it is not committed to the repository.

Structurally verify an existing archive without rebuilding or extracting it:

```powershell
python scripts\package_release.py --verify-only dist\2-video-v0.1.0.zip
```

Structural verification checks archive identity, paths, entry types, resource limits,
and the approved runtime contents. The separate release process performs temporary
extraction, Python compilation, and runtime smoke checks for `/api/health` and `/ui`;
those startup checks are intentionally not part of `--verify-only`.
