#!/usr/bin/env python3
"""Application-level configuration for the standalone web app."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from project_runtime import ROOT, read_json, write_json


APP_CONFIG_PATH = ROOT / "config" / "app_config.json"

DEFAULT_APP_CONFIG: dict[str, Any] = {
    "server": {
        "host": "127.0.0.1",
        "port": 8765,
    },
    "runtime": {
        "max_cpu_jobs": 1,
        "max_asset_jobs": 1,
        "max_video_jobs": 1,
    },
    "projects": {
        "default_name": "active_project",
        "default_root": "projects",
    },
    "pipeline": {
        "api": {
            "provider": "apimart",
            "image2_base_url": "https://api.apimart.ai/v1",
            "seedance_base_url": "https://api.apimart.ai/v1",
            "image2_create_path": "/images/generations",
            "image2_get_path": "/tasks/{task_id}",
            "seedance_create_path": "/videos/generations",
            "seedance_get_path": "/tasks/{task_id}",
            "user_agent": "image2-video-pipeline/0.1",
            "poll_interval_seconds": 10,
            "timeout_seconds": 1800,
        },
        "models": {
            "image2": "gpt-image-2",
            "seedance": "doubao-seedance-2.0",
        },
        "defaults": {
            "ratio": "9:16",
            "duration": 10,
            "resolution": "480p",
            "asset_size": "9:16",
            "asset_resolution": "2k",
            "video_size": "9:16",
            "generate_audio": False,
            "n": 1,
            "asset_concurrency": 4,
            "video_concurrency": 2,
        },
    },
}


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = deepcopy(value)
    return merged


def load_app_config(path: Path = APP_CONFIG_PATH) -> dict[str, Any]:
    config = deepcopy(DEFAULT_APP_CONFIG)
    if path.exists():
        config = deep_merge(config, read_json(path, default={}))
    return config


def save_app_config(config: dict[str, Any], path: Path = APP_CONFIG_PATH) -> dict[str, Any]:
    merged = deep_merge(DEFAULT_APP_CONFIG, config or {})
    write_json(path, merged)
    return merged


def ensure_app_config(path: Path = APP_CONFIG_PATH) -> dict[str, Any]:
    config = load_app_config(path)
    if not path.exists():
        write_json(path, config)
    return config
