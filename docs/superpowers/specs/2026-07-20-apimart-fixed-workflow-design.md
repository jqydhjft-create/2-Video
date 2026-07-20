# APIMart Fixed Workflow Design

## Context

This local app is designed around one production workflow:

- Generate images with APIMart `gpt-image-2`.
- Generate videos with APIMart `doubao-seedance-2.0`.
- Poll APIMart task status until outputs are available.

The app should not become a generic provider or arbitrary model runner. Other models
can have incompatible request fields, response shapes, task semantics, and output
formats, which would make failures harder to diagnose.

## Goals

- Keep the Advanced Settings panel focused on the APIMart workflow.
- Keep API keys session-only in the browser and runtime process.
- Make model catalog refresh optional instead of required for normal operation.
- Align create and poll request handling with the current APIMart docs.
- Add regression tests for APIMart request and response shapes.

## Non-Goals

- No custom request-template engine.
- No arbitrary model/provider support.
- No persisted API key storage.
- No script execution from user-provided settings.

## UX

Advanced Settings keeps the existing APIMart fields:

- Provider defaults to `apimart`.
- Base URL defaults to `https://api.apimart.ai/v1`.
- API Key remains a password field and is never written to app or project config.
- Image model defaults to `gpt-image-2`.
- Video model defaults to `doubao-seedance-2.0`.

The model refresh button becomes a diagnostic helper. Failure to refresh the catalog
must not block saving settings or running jobs, because the workflow has known model
IDs.

## Server Behavior

`/api/models` continues to accept POST bodies so the browser can provide a session
API key without placing it in a query string. The handler should prefer APIMart's
known image and video model IDs as fallbacks whenever the remote catalog cannot be
retrieved or parsed.

The app config endpoint must continue saving only non-sensitive pipeline settings.
API key values are accepted only by job and model-refresh requests.

## Pipeline Behavior

For APIMart asset generation, the create request is:

- `POST {{base_url}}/images/generations`
- JSON fields include `model`, `prompt`, `n`, `size`, `resolution`, and optional
  `image_urls`.

For APIMart video generation, the create request is:

- `POST {{base_url}}/videos/generations`
- JSON fields include `model`, `prompt`, optional `image_urls`, `size`,
  `resolution`, `duration`, `generate_audio`, and other currently supported optional
  media fields.

Create responses can return task IDs at `data[].task_id` or equivalent existing
locations. Polling uses:

- `GET {{base_url}}/tasks/{task_id}?language=zh`

Status and output extraction should tolerate nested APIMart responses. Existing
recursive URL extraction is retained so image and video output URLs are discovered
from documented and near-documented response variants.

## Testing

Tests should cover:

- APIMart image payload shape for `gpt-image-2`.
- APIMart video payload shape for `doubao-seedance-2.0`.
- Task ID extraction from `data[].task_id`.
- Poll URL construction including `language=zh`.
- Model catalog fallback to known APIMart model IDs when remote catalog lookup fails.
- Existing default behavior when settings are saved without an API key.
