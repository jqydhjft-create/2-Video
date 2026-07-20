# Core Workflow Pruning Design

## Context

The app should stay focused on one APIMart workflow:

1. Create or select a local project.
2. Save `storyboard.json` and `asset_prompts.md`.
3. Prepare and generate image assets with `gpt-image-2`.
4. Prepare and generate videos with `doubao-seedance-2.0`.
5. Check outputs, view logs, resume failed jobs, and preview generated media.

Features outside this path increase maintenance cost and can make API failures harder
to diagnose.

## Keep

- Project creation and selection.
- Input save/import for storyboard and asset prompt text.
- Async job execution and persisted job state.
- Gate/concurrency settings for CPU, asset, and video stages.
- Resume failed or interrupted jobs.
- Output listing, preview media URLs, and job logs.
- APIMart `gpt-image-2` image generation.
- APIMart `doubao-seedance-2.0` video generation.
- APIMart task polling.

## Remove

- Non-APIMart provider branches, including `soullens` and generic fallback payloads.
- Dynamic model discovery heuristics:
  - candidate model URL guessing
  - APIMart website scraping
  - model slug normalization
  - metadata-based model classification
  - catalog merging
- Model refresh as a network-dependent feature. The local `/api/models` endpoint
  should return fixed workflow models.
- CLI `clear-errors`.
- CLI `stitch`.
- CLI `--dry-run` for generation commands.

## UI

Advanced Settings remains available for the few settings that affect the core
workflow: base URL, session-only API key, fixed model IDs, resolution, concurrency,
and gates.

The model refresh control should no longer be a network fetch. It can either be
removed or kept as a local reset/check action. The safer minimal change is to keep
the control but make `/api/models` return fixed values without network access.

## Compatibility

Existing project configs may still contain `api.provider`; the pipeline treats
anything other than `apimart` as unsupported. The default app and project templates
remain APIMart-only.

Removing `dry-run`, `clear-errors`, and `stitch` changes CLI behavior. Those commands
are intentionally outside the web app's core workflow.

## Testing

Regression tests should prove:

- `/api/models` returns fixed APIMart workflow models without network access.
- Removed model-discovery helpers are no longer part of the local server module.
- `build_payload` rejects unsupported providers.
- CLI help no longer exposes `clear-errors`, `stitch`, or `--dry-run`.
- Existing core project, job, UI, and pipeline tests still pass.
