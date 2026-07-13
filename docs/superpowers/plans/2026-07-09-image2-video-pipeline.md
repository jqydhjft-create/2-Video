# Image2 Video Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a local Codex plugin that turns short-drama storyboard and asset prompt outputs into image2 asset tasks, Seedance video tasks, manifests, dry-run payloads, and downloaded outputs.

**Architecture:** Keep the plugin small: one Codex plugin manifest, one triggering skill, and one stdlib Python CLI script with resumable manifest files. Project state lives in `work/`; user inputs stay in `input/`; generated files go to `output/`.

**Tech Stack:** Codex plugin manifest, Codex Skill markdown, Python standard library, JSON config/manifests.

---

### Task 1: Plugin Manifest and Skill

**Files:**
- Modify: `.codex-plugin/plugin.json`
- Create: `skills/image2-video-pipeline/SKILL.md`

- [x] Replace scaffold metadata with image2/Seedance-specific metadata.
- [x] Add a concise skill workflow covering project init, asset preparation, asset generation, video preparation, video generation, and checks.

### Task 2: Pipeline CLI

**Files:**
- Create: `scripts/video_pipeline.py`

- [x] Add `init-project` to create project folders and config.
- [x] Add `prepare-assets` to parse `asset_prompts.md` into `work/asset_tasks.json`.
- [x] Add `generate-assets` to dry-run or submit image2 tasks and update `work/asset_manifest.json`.
- [x] Add `prepare-videos` to convert `storyboard.json` groups into `work/video_tasks.json`.
- [x] Add `generate-videos` to dry-run or submit Seedance tasks and update `work/video_manifest.json`.
- [x] Add `check` to summarize missing/present project state.

### Task 3: Templates and Verification

**Files:**
- Create: `templates/config.json`
- Create: `templates/env.example`

- [x] Add editable config and environment examples.
- [x] Run Python syntax verification.
- [x] Run dry-run lifecycle against a small sample project.
- [x] Run plugin manifest validation.
