---
name: image2-video-pipeline
description: Generate AI short-drama video batches from this workspace's storyboard and asset prompt outputs. Use when the user wants to turn storyboard.json, asset_prompts.md, image2-generated project assets, or Seedance prompts into batch image/video generation tasks, manifests, retries, downloads, or a reusable project folder.
---

# Image2 Video Pipeline

Use this skill to convert short-drama pipeline outputs into a resumable local generation project.

## Core Workflow

1. Initialize a project folder:

```powershell
python scripts/video_pipeline.py init-project my_video_project
```

2. Put upstream outputs in the project:

```text
my_video_project/input/storyboard.json
my_video_project/input/asset_prompts.md
```

3. Prepare image2 asset tasks:

```powershell
python scripts/video_pipeline.py prepare-assets my_video_project
```

4. Generate image2 assets or dry-run payloads:

```powershell
python scripts/video_pipeline.py generate-assets my_video_project --dry-run
python scripts/video_pipeline.py generate-assets my_video_project --download --concurrency 4
```

5. Prepare Seedance video tasks after assets exist:

```powershell
python scripts/video_pipeline.py prepare-videos my_video_project
python scripts/video_pipeline.py prepare-videos my_video_project --resolution 720p
```

6. Generate Seedance videos or dry-run payloads:

```powershell
python scripts/video_pipeline.py generate-videos my_video_project --dry-run
python scripts/video_pipeline.py generate-videos my_video_project --download --concurrency 2
```

7. Check outputs:

```powershell
python scripts/video_pipeline.py check my_video_project
python scripts/video_pipeline.py check my_video_project --strict
python scripts/video_pipeline.py clear-errors my_video_project
python scripts/video_pipeline.py stitch my_video_project
```

## Expected Project Shape

```text
my_video_project/
|-- config/config.json
|-- input/storyboard.json
|-- input/asset_prompts.md
|-- work/asset_tasks.json
|-- work/asset_manifest.json
|-- work/video_tasks.json
|-- work/video_manifest.json
`-- output/
    |-- assets/
    |-- videos/
    |-- logs/
    `-- errors.jsonl
```

## Environment

Use environment variables or `config/config.json`.

```text
APIMART_API_KEY
APIMART_BASE_URL
IMAGE2_API_KEY
IMAGE2_BASE_URL
IMAGE2_MODEL
SEEDANCE_API_KEY
SEEDANCE_BASE_URL
SEEDANCE_MODEL
```

The scripts default to APIMart endpoints:

```text
POST https://api.apimart.ai/v1/images/generations
POST https://api.apimart.ai/v1/videos/generations
GET  https://api.apimart.ai/v1/tasks/{task_id}
```

Override paths in `config/config.json` if the provider's official documentation changes.
The default APIMart video model is `doubao-seedance-2.0` with `480p` output. Override per run with `prepare-videos --resolution 720p` or another supported resolution.

## Operating Rules

- Prefer `--dry-run` before spending API credits.
- Do not regenerate completed tasks unless the user explicitly asks; use manifests for resume.
- A task is regenerated automatically when its prompt/model/resolution/duration/reference URLs change.
- Attach only assets referenced by the current storyboard group, not every asset in the project.
- Treat `work/*_manifest.json` as the source of truth for remote task IDs and downloaded files.
- Keep generated assets in `output/assets/` and generated videos in `output/videos/`.
- Keep inputs immutable. If storyboard or prompts need edits, write a revised copy rather than changing the original unless the user asks.
