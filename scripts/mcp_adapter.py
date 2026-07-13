#!/usr/bin/env python3
"""Shared MCP adapter logic for optional Codex integration."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable


ROOT = Path(__file__).resolve().parents[1]
PIPELINE = ROOT / "scripts" / "video_pipeline.py"


def project_path(value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = (ROOT / path).resolve()
    return path.resolve()


def run_command(args: list[str], env: dict[str, str] | None = None) -> dict[str, Any]:
    merged_env = os.environ.copy()
    if env:
        merged_env.update({k: v for k, v in env.items() if v})
    proc = subprocess.run(
        [sys.executable, str(PIPELINE), *args],
        cwd=str(ROOT),
        env=merged_env,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    return {"returncode": proc.returncode, "output": proc.stdout.strip()}


def env_from_args(args: dict[str, Any], *, kind: str | None = None) -> dict[str, str]:
    env: dict[str, str] = {}
    base_url = str(args.get("base_url") or "").strip()
    if base_url:
        env["APIMART_BASE_URL"] = base_url
        env["IMAGE2_BASE_URL"] = base_url
        env["SEEDANCE_BASE_URL"] = base_url
    api_key = str(args.get("api_key") or "").strip()
    if api_key:
        env["APIMART_API_KEY"] = api_key
        if kind == "asset":
            env["IMAGE2_API_KEY"] = api_key
        if kind == "video":
            env["SEEDANCE_API_KEY"] = api_key
    image_model = str(args.get("image_model") or "").strip()
    if image_model:
        env["IMAGE2_MODEL"] = image_model
    video_model = str(args.get("video_model") or "").strip()
    if video_model:
        env["SEEDANCE_MODEL"] = video_model
    return env


def text_result(payload: Any, *, error: bool = False) -> dict[str, Any]:
    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False, indent=2)
    return {"content": [{"type": "text", "text": text}], "isError": error}


def command_result(result: dict[str, Any]) -> dict[str, Any]:
    return text_result(result, error=bool(result["returncode"]))


def tool_init_project(args: dict[str, Any]) -> dict[str, Any]:
    project = project_path(str(args["project"]))
    return command_result(run_command(["init-project", str(project)]))


def tool_import_inputs(args: dict[str, Any]) -> dict[str, Any]:
    project = project_path(str(args["project"]))
    input_dir = project / "input"
    input_dir.mkdir(parents=True, exist_ok=True)
    copied: dict[str, str] = {}
    for key, filename in (("storyboard_path", "storyboard.json"), ("asset_prompts_path", "asset_prompts.md")):
        source_value = str(args.get(key) or "").strip()
        if not source_value:
            continue
        source = Path(source_value).expanduser()
        if not source.exists():
            return text_result(f"missing input file: {source}", error=True)
        destination = input_dir / filename
        shutil.copyfile(source, destination)
        copied[filename] = str(destination)
    return text_result({"project": str(project), "copied": copied})


def tool_prepare_assets(args: dict[str, Any]) -> dict[str, Any]:
    project = project_path(str(args["project"]))
    return command_result(run_command(["prepare-assets", str(project)]))


def tool_generate_assets(args: dict[str, Any]) -> dict[str, Any]:
    project = project_path(str(args["project"]))
    command = ["generate-assets", str(project), "--concurrency", str(args.get("concurrency") or 4)]
    if args.get("download", True):
        command.append("--download")
    if args.get("dry_run"):
        command.append("--dry-run")
    if args.get("force"):
        command.append("--force")
    return command_result(run_command(command, env_from_args(args, kind="asset")))


def tool_prepare_videos(args: dict[str, Any]) -> dict[str, Any]:
    project = project_path(str(args["project"]))
    resolution = str(args.get("resolution") or "480p")
    return command_result(run_command(["prepare-videos", str(project), "--resolution", resolution]))


def tool_generate_videos(args: dict[str, Any]) -> dict[str, Any]:
    project = project_path(str(args["project"]))
    command = ["generate-videos", str(project), "--concurrency", str(args.get("concurrency") or 2)]
    if args.get("download", True):
        command.append("--download")
    if args.get("dry_run"):
        command.append("--dry-run")
    if args.get("force"):
        command.append("--force")
    return command_result(run_command(command, env_from_args(args, kind="video")))


def tool_check_project(args: dict[str, Any]) -> dict[str, Any]:
    project = project_path(str(args["project"]))
    command = ["check", str(project)]
    if args.get("strict", True):
        command.append("--strict")
    return command_result(run_command(command))


def output_items(folder: Path, project: Path) -> list[dict[str, Any]]:
    if not folder.exists():
        return []
    items = []
    for path in sorted(folder.glob("*")):
        if path.is_file():
            items.append(
                {
                    "name": path.name,
                    "path": str(path),
                    "relative": str(path.relative_to(project)),
                    "size": path.stat().st_size,
                    "mtime": path.stat().st_mtime,
                }
            )
    return items


def tool_list_outputs(args: dict[str, Any]) -> dict[str, Any]:
    project = project_path(str(args["project"]))
    payload = {
        "project": str(project),
        "assets": output_items(project / "output" / "assets", project),
        "videos": output_items(project / "output" / "videos", project),
        "errors": str(project / "output" / "errors.jsonl")
        if (project / "output" / "errors.jsonl").exists()
        else None,
    }
    return text_result(payload)


def tool_clear_errors(args: dict[str, Any]) -> dict[str, Any]:
    project = project_path(str(args["project"]))
    return command_result(run_command(["clear-errors", str(project)]))


def tool_get_control_panel(args: dict[str, Any]) -> dict[str, Any]:
    port = int(args.get("port") or 8765)
    url = f"http://127.0.0.1:{port}/ui/"
    return text_result(
        {
            "url": url,
            "app_root": str(ROOT),
            "open_script": str(ROOT / "open_app.cmd"),
            "powershell": "powershell -ExecutionPolicy Bypass -File " + str(ROOT / "scripts" / "open_app.ps1"),
            "manual_start": "python app.py",
        }
    )


def tool_run_pipeline(args: dict[str, Any]) -> dict[str, Any]:
    mode = str(args.get("mode") or "full")
    results: list[dict[str, Any]] = []
    steps: list[Callable[[dict[str, Any]], dict[str, Any]]] = []
    if args.get("storyboard_path") or args.get("asset_prompts_path"):
        steps.append(tool_import_inputs)
    if mode in {"full", "assets"}:
        steps.extend([tool_prepare_assets, tool_generate_assets])
    if mode in {"full", "videos"}:
        steps.extend([tool_prepare_videos, tool_generate_videos, tool_check_project])
    if mode == "check":
        steps.append(tool_check_project)
    if not steps:
        return text_result(f"unsupported mode: {mode}", error=True)
    for step in steps:
        result = step(args)
        results.append({"step": step.__name__.removeprefix("tool_"), "result": result})
        if result.get("isError"):
            return text_result({"mode": mode, "steps": results}, error=True)
    outputs = tool_list_outputs(args)
    results.append({"step": "list_outputs", "result": outputs})
    return text_result({"mode": mode, "steps": results})


TOOLS: dict[str, dict[str, Any]] = {
    "init_project": {
        "description": "Create a resumable local video project folder.",
        "inputSchema": {
            "type": "object",
            "properties": {"project": {"type": "string"}},
            "required": ["project"],
        },
        "handler": tool_init_project,
    },
    "import_inputs": {
        "description": "Copy storyboard.json and asset_prompts.md into project/input.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "storyboard_path": {"type": "string"},
                "asset_prompts_path": {"type": "string"},
            },
            "required": ["project"],
        },
        "handler": tool_import_inputs,
    },
    "prepare_assets": {
        "description": "Parse input/asset_prompts.md into work/asset_tasks.json.",
        "inputSchema": {"type": "object", "properties": {"project": {"type": "string"}}, "required": ["project"]},
        "handler": tool_prepare_assets,
    },
    "generate_assets": {
        "description": "Generate image assets from work/asset_tasks.json.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "api_key": {"type": "string"},
                "base_url": {"type": "string"},
                "image_model": {"type": "string"},
                "concurrency": {"type": "integer"},
                "download": {"type": "boolean"},
                "dry_run": {"type": "boolean"},
                "force": {"type": "boolean"},
            },
            "required": ["project"],
        },
        "handler": tool_generate_assets,
    },
    "prepare_videos": {
        "description": "Create work/video_tasks.json from storyboard and generated asset manifest.",
        "inputSchema": {
            "type": "object",
            "properties": {"project": {"type": "string"}, "resolution": {"type": "string"}},
            "required": ["project"],
        },
        "handler": tool_prepare_videos,
    },
    "generate_videos": {
        "description": "Generate videos from work/video_tasks.json.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "api_key": {"type": "string"},
                "base_url": {"type": "string"},
                "video_model": {"type": "string"},
                "concurrency": {"type": "integer"},
                "download": {"type": "boolean"},
                "dry_run": {"type": "boolean"},
                "force": {"type": "boolean"},
            },
            "required": ["project"],
        },
        "handler": tool_generate_videos,
    },
    "check_project": {
        "description": "Check project manifests and missing output files.",
        "inputSchema": {
            "type": "object",
            "properties": {"project": {"type": "string"}, "strict": {"type": "boolean"}},
            "required": ["project"],
        },
        "handler": tool_check_project,
    },
    "list_outputs": {
        "description": "List generated image and video output files.",
        "inputSchema": {"type": "object", "properties": {"project": {"type": "string"}}, "required": ["project"]},
        "handler": tool_list_outputs,
    },
    "clear_errors": {
        "description": "Delete output/errors.jsonl for a project.",
        "inputSchema": {"type": "object", "properties": {"project": {"type": "string"}}, "required": ["project"]},
        "handler": tool_clear_errors,
    },
    "get_control_panel": {
        "description": "Return the standalone app launcher and local UI URL.",
        "inputSchema": {
            "type": "object",
            "properties": {"port": {"type": "integer"}},
        },
        "handler": tool_get_control_panel,
    },
    "run_pipeline": {
        "description": "Run import plus assets/videos/check steps for mode full, assets, videos, or check.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "mode": {"type": "string", "enum": ["full", "assets", "videos", "check"]},
                "storyboard_path": {"type": "string"},
                "asset_prompts_path": {"type": "string"},
                "api_key": {"type": "string"},
                "base_url": {"type": "string"},
                "image_model": {"type": "string"},
                "video_model": {"type": "string"},
                "resolution": {"type": "string"},
                "concurrency": {"type": "integer"},
                "download": {"type": "boolean"},
                "dry_run": {"type": "boolean"},
                "force": {"type": "boolean"},
            },
            "required": ["project"],
        },
        "handler": tool_run_pipeline,
    },
}


def public_tool(name: str, spec: dict[str, Any]) -> dict[str, Any]:
    return {"name": name, "description": spec["description"], "inputSchema": spec["inputSchema"]}


def handle(message: dict[str, Any]) -> dict[str, Any] | None:
    method = message.get("method")
    msg_id = message.get("id")
    try:
        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "image2-video-pipeline", "version": "0.1.0"},
                },
            }
        if method == "notifications/initialized":
            return None
        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {"tools": [public_tool(name, spec) for name, spec in TOOLS.items()]},
            }
        if method == "tools/call":
            params = message.get("params") or {}
            name = params.get("name")
            arguments = params.get("arguments") or {}
            if name not in TOOLS:
                raise ValueError(f"unknown tool: {name}")
            result = TOOLS[name]["handler"](arguments)
            return {"jsonrpc": "2.0", "id": msg_id, "result": result}
        if msg_id is None:
            return None
        raise ValueError(f"unsupported method: {method}")
    except Exception as exc:
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32000, "message": str(exc)}}


def main() -> None:
    for line in sys.stdin:
        if not line.strip():
            continue
        response = handle(json.loads(line))
        if response is None:
            continue
        sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
        sys.stdout.flush()
