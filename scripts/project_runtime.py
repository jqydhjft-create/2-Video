#!/usr/bin/env python3
"""Shared project/runtime helpers for the local pipeline scripts."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "video_pipeline.py"
UI_DIR = ROOT / "ui"
PROJECTS_DIR = ROOT / "projects"

DEFAULT_PROJECT_README = (
    "# Image2 Video Project\n\n"
    "Put `storyboard.json` and `asset_prompts.md` in `input/`, then run:\n\n"
    "```powershell\n"
    "python scripts/video_pipeline.py prepare-assets .\n"
    "python scripts/video_pipeline.py generate-assets . --dry-run\n"
    "python scripts/video_pipeline.py prepare-videos .\n"
    "python scripts/video_pipeline.py generate-videos . --dry-run\n"
    "```\n"
)


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        if default is not None:
            return default
        raise FileNotFoundError(f"missing file: {path}")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def append_jsonl(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(data, ensure_ascii=False) + "\n")


def safe_name(value: str, *, max_length: int = 96, fallback: str = "item") -> str:
    cleaned = re.sub(r"[^\w.-]+", "_", str(value or "").strip(), flags=re.UNICODE).strip("._")
    return cleaned[:max_length] or fallback


def project_paths(project: Path) -> dict[str, Path]:
    return {
        "config": project / "config" / "config.json",
        "storyboard": project / "input" / "storyboard.json",
        "asset_prompts": project / "input" / "asset_prompts.md",
        "input_asset_tasks": project / "input" / "asset_tasks.json",
        "input_video_tasks": project / "input" / "video_tasks.json",
        "asset_tasks": project / "work" / "asset_tasks.json",
        "asset_manifest": project / "work" / "asset_manifest.json",
        "video_tasks": project / "work" / "video_tasks.json",
        "video_manifest": project / "work" / "video_manifest.json",
        "assets": project / "output" / "assets",
        "videos": project / "output" / "videos",
        "logs": project / "output" / "logs",
        "errors": project / "output" / "errors.jsonl",
    }


def is_within(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def ensure_project_readme(project: Path) -> None:
    readme = project / "README.md"
    if not readme.exists():
        readme.write_text(DEFAULT_PROJECT_README, encoding="utf-8")
