# Desktop UX and Release Design

## Objective

Prepare Image2 Video Pipeline for its first GitHub release by improving the desktop control-console experience, producing a clean source ZIP, and publishing the verified source to `https://github.com/jqydhjft-create/2-Video.git`.

The release targets Windows desktop browsers at widths from 1024px upward. Mobile layouts and standalone executables are explicitly out of scope.

## Product Experience

The console will use a project overview plus partitioned workspace layout. The first screen must answer three questions without scrolling:

1. Which project is active?
2. What is its current state?
3. What should the user do next?

The existing warm visual language remains. The work reorganizes information and feedback without introducing a frontend framework, client-side router, or new backend architecture.

### Header

The desktop header contains:

- Product identity.
- Current-project selector.
- Local-server health indicator.
- Advanced-settings entry.

The current project and service state remain visible while the user moves between workspace sections.

### Project Overview

When no project exists, the overview presents one primary action: create a project and import its inputs.

When a project exists, the overview presents:

- Project name and path.
- Input readiness for `storyboard.json` and `asset_prompts.md`.
- Global progress.
- Running, failed/interrupted, and output counts.
- One primary next action derived from project and job state.

The next action changes between importing inputs, generating assets, resuming an interrupted job, generating videos, and viewing outputs. Advanced actions remain available but must not compete visually with the primary action.

### Workspace Sections

The main workspace uses four desktop tabs:

- Jobs: async state, stage progress, recovery controls, and selected-job logs.
- Storyboard: multi-column storyboard cards and referenced assets.
- Outputs: generated image and video previews.
- Project Inputs: project creation, input import, raw input editing, and persistence.

Model, provider, API, concurrency, and gate controls move into an Advanced Settings panel opened from the header. API keys remain session-only and are never written to application configuration.

### Feedback and Errors

- Short successful operations use concise transient feedback.
- Long-running operations retain visible status and progress.
- Failed and interrupted jobs appear both in the overview and in the Jobs workspace.
- Recovery actions state that execution resumes from the last incomplete stage.
- Empty, loading, unavailable, and error states use distinct copy and appearance.
- The current `not found` runtime display is treated as a release-blocking defect.
- Buttons are disabled while their request is pending to prevent duplicate submissions.

### Desktop Layout

- Optimize for 1280px to 1920px desktop widths.
- Maintain basic usability at 1024px.
- Keep overview statistics in one horizontal row where space permits.
- Use multi-column storyboard and output grids.
- Use a split layout for job list and selected-job logs where practical.
- Do not add mobile navigation, mobile breakpoints, or touch-specific behavior.

## Backend Scope

Reuse the existing local HTTP APIs, async state machine, persisted manifests, resume behavior, and runtime summary. Backend changes are limited to defects or small response additions required by the approved console behavior.

No model-routing feature is included in this release. Model configuration remains global for new jobs.

## Repository Safety

Initialize `D:\WebApp\image2-video-pipeline` as the Git repository root. Do not use or delete the empty parent directory `D:\WebApp\.git`.

The repository ignore policy must exclude:

- `.env` and local secret files.
- Python bytecode and test caches.
- Runtime state and runtime error logs.
- Local project workspaces and generated downloads.
- Build output under `dist/`.
- Brainstorm and temporary design artifacts.
- Editor and operating-system metadata.

The repository retains source files, tests, documentation, non-secret default configuration, templates, integration assets, and a small deterministic example where useful.

Before release, scan tracked candidates for API keys, bearer tokens, private keys, credentials, and machine-specific runtime data. A suspicious match stops publishing until reviewed.

## Release Package

Create a Python standard-library packaging command that builds a versioned archive such as:

```text
dist/2-video-v0.1.0.zip
```

The archive uses an explicit inclusion policy rather than compressing the working directory blindly. It includes everything required to run `open_app.cmd`, and excludes Git metadata, tests and caches not required at runtime, local projects, generated outputs, logs, secrets, temporary design files, and `dist/` itself.

Package verification must:

1. Inspect the archive member list for required and forbidden paths.
2. Extract into a temporary directory.
3. Compile the packaged Python entrypoints.
4. Run the packaged unit tests if tests are included, or run an equivalent smoke test against the extracted runtime if they are excluded.
5. Start the packaged server and verify the health endpoint and UI entrypoint.

The ZIP is a release artifact, not a Git-tracked binary.

## GitHub Publication

The target remote is `https://github.com/jqydhjft-create/2-Video.git`. It was confirmed empty on 2026-07-13.

Publication proceeds in this order:

1. Run all unit tests and Python compilation checks.
2. Perform desktop browser acceptance testing.
3. Run the release-candidate secret scan.
4. Build and verify the ZIP.
5. Review the final Git diff and tracked-file list.
6. Commit the verified source.
7. Push the initial branch to the target remote.
8. If GitHub release authentication is available, create tag and release `v0.1.0` and attach the ZIP.

If release-asset authentication is unavailable, source publication may complete while the verified ZIP remains local under `dist/`. The ZIP must not be committed as a fallback.

Any failed test, secret-scan finding, package verification failure, authentication failure, or unexpected non-empty remote state stops the affected publication step.

## Testing and Acceptance

Automated coverage must include any new state-derivation logic, package inclusion/exclusion rules, required archive members, and release metadata parsing. Existing backend tests must remain green.

Desktop browser acceptance covers:

- Empty-project guidance.
- Project selection and input loading.
- Input save feedback.
- Full, asset-only, and video-only run entrypoints.
- Runtime summary without `not found` placeholders.
- Job progress and log selection.
- Interrupted/failed job recovery controls.
- Storyboard rendering.
- Output preview rendering.
- Advanced settings open, save, refresh, and error behavior.
- Layout at representative 1024px, 1280px, and 1920px desktop widths.

## Non-Goals

- Mobile or tablet optimization.
- A frontend framework migration.
- A multi-page client router.
- Per-storyboard model routing.
- A database.
- A Windows executable or installer.
- Committing generated media or release ZIP files to Git.

