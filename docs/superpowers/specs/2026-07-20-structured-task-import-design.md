# Structured Task Import Design

## Context

The app is now an APIMart workflow executor. Another tool will generate two
structured JSON files that match the APIMart request fields:

- image task JSON for `gpt-image-2`
- video task JSON for `doubao-seedance-2.0`

This app should import those files, run image generation first, let the user inspect
image outputs, and only then run video generation.

## Goals

- Replace `storyboard.json` and `asset_prompts.md` UI inputs with two structured
  task JSON inputs.
- Save imported image task JSON to `work/asset_tasks.json`.
- Save imported video task JSON to `work/video_tasks.json`.
- Remove prepare stages from the web workflow.
- Keep image and video generation as explicit separate actions.
- Keep per-task `size` and `resolution` from the imported JSON; app defaults are
  fallback values only.

## Non-Goals

- No UI task editor.
- No Markdown prompt parsing in the web workflow.
- No automatic video task creation from storyboard data.
- No full-flow button that generates images and videos in one click.

## Input Files

Image task file content is a JSON array:

```json
[
  {
    "id": "character_001",
    "type": "character",
    "name": "Lin Wan",
    "model": "gpt-image-2",
    "prompt": "Image prompt...",
    "n": 1,
    "size": "9:16",
    "resolution": "2k",
    "image_urls": []
  }
]
```

Video task file content is a JSON array:

```json
[
  {
    "id": "group_001",
    "model": "doubao-seedance-2.0",
    "prompt": "Video prompt...",
    "image_urls": ["https://example.test/generated.png"],
    "size": "9:16",
    "resolution": "720p",
    "duration": 5,
    "generate_audio": true
  }
]
```

Each task must be an object with a non-empty `id` and `prompt`.

## UI

The Project Inputs panel becomes:

- project name
- project selector
- project path
- image task JSON file input
- video task JSON file input
- image task JSON textarea for paste fallback
- video task JSON textarea for paste fallback
- create project
- save imported task files
- refresh projects
- generate images
- generate videos

The UI removes:

- storyboard file and textarea
- asset prompt file and textarea
- full-flow run button
- storyboard board tab and panel
- dynamic model refresh output box

## Server

`POST /api/project/inputs` accepts:

- `asset_tasks_text`
- `video_tasks_text`

It validates each provided text as a JSON array of task objects, then writes them to
the current project `work/asset_tasks.json` and `work/video_tasks.json`.

`GET /api/project-state` reports whether the task files exist and how many tasks
they contain.

## Job Execution

The web workflow uses existing modes:

- `assets`: `generate-assets`
- `videos`: `generate-videos`, then `check`

The web workflow no longer schedules:

- `prepare-assets`
- `prepare-videos`
- `full`

The CLI can keep prepare commands temporarily for backward compatibility, but the
web app no longer exposes or depends on them.

## Testing

Tests cover:

- saving valid imported asset/video task arrays to project work files
- rejecting malformed task JSON
- web commands for assets and videos exclude prepare stages
- UI no longer exposes storyboard or asset prompt inputs
- UI still exposes asset/video task import controls and split generate actions
