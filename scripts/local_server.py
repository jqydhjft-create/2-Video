#!/usr/bin/env python3
"""Local HTTP controller for the image2 video pipeline.

The server stays stdlib-only and now includes:
- persisted async job state
- resumable stage execution
- global gate/semaphore controls
- exception logging hooks
- runtime and progress summary endpoints
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from app_config import APP_CONFIG_PATH, ensure_app_config, load_app_config, save_app_config
from project_runtime import (
    PROJECTS_DIR,
    ROOT,
    SCRIPT,
    UI_DIR,
    append_jsonl,
    is_within,
    project_paths,
    read_json,
    safe_name,
)


RUNTIME_STATE_PATH = ROOT / "config" / "runtime_state.json"
RUNTIME_ERROR_LOG = ROOT / "config" / "runtime_errors.jsonl"
RUNTIME_LOCK = threading.RLock()
JOBS: dict[str, dict[str, Any]] = {}
JOB_THREADS: dict[str, threading.Thread] = {}
GATES: dict[str, threading.BoundedSemaphore] = {}
GATE_SIZES: dict[str, int] = {}
RUNTIME_META: dict[str, Any] = {"started_at": time.time()}
TERMINAL_STATES = {"succeeded", "failed", "cancelled", "interrupted"}
LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}
APIMART_IMAGE_MODEL = "gpt-image-2"
APIMART_VIDEO_MODEL = "doubao-seedance-2.0"


def utc_ts() -> float:
    return time.time()


def read_json_body(handler: BaseHTTPRequestHandler) -> dict[str, Any]:
    length = int(handler.headers.get("content-length") or 0)
    if not length:
        return {}
    raw = handler.rfile.read(length).decode("utf-8")
    return json.loads(raw or "{}")


def resolve_ui_asset(request_path: str, ui_root: Path = UI_DIR) -> Path:
    decoded = urllib.parse.unquote(request_path)
    if not decoded or "\x00" in decoded or "\\" in decoded:
        raise ValueError("invalid UI asset path")
    member = PurePosixPath(decoded)
    if member.is_absolute() or ".." in member.parts:
        raise ValueError("UI asset path is outside the UI directory")
    if any(":" in part for part in member.parts):
        raise ValueError("invalid UI asset path")
    resolved_root = ui_root.resolve()
    resolved = resolved_root.joinpath(*member.parts).resolve()
    if not is_within(resolved, resolved_root):
        raise ValueError("UI asset path is outside the UI directory")
    return resolved


def browser_origin_allowed(origin: str | None, host_header: str) -> bool:
    if not origin:
        return True
    try:
        parsed_origin = urllib.parse.urlsplit(origin)
        parsed_host = urllib.parse.urlsplit(f"//{host_header}")
        origin_port = parsed_origin.port or (80 if parsed_origin.scheme == "http" else None)
        host_port = parsed_host.port or 80
    except ValueError:
        return False
    origin_host = (parsed_origin.hostname or "").lower()
    request_host = (parsed_host.hostname or "").lower()
    return (
        parsed_origin.scheme == "http"
        and not parsed_origin.username
        and not parsed_origin.password
        and not parsed_origin.path
        and not parsed_origin.query
        and not parsed_origin.fragment
        and origin_host in LOOPBACK_HOSTS
        and origin_host == request_host
        and origin_port == host_port
    )


def json_bytes(data: Any) -> bytes:
    return json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")


def runtime_state_payload() -> dict[str, Any]:
    return {
        "meta": dict(RUNTIME_META),
        "jobs": list(JOBS.values()),
    }


def persist_runtime_state() -> None:
    RUNTIME_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    RUNTIME_STATE_PATH.write_text(
        json.dumps(runtime_state_payload(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def record_runtime_exception(source: str, exc: BaseException) -> None:
    payload = {
        "time": utc_ts(),
        "source": source,
        "type": exc.__class__.__name__,
        "error": str(exc),
        "traceback": "".join(traceback.format_exception(exc)),
    }
    append_jsonl(RUNTIME_ERROR_LOG, payload)


def install_exception_hooks() -> None:
    def handle_sys_exception(exc_type: type[BaseException], exc: BaseException, tb: Any) -> None:
        payload = {
            "time": utc_ts(),
            "source": "sys.excepthook",
            "type": exc_type.__name__,
            "error": str(exc),
            "traceback": "".join(traceback.format_exception(exc_type, exc, tb)),
        }
        append_jsonl(RUNTIME_ERROR_LOG, payload)
        sys.__excepthook__(exc_type, exc, tb)

    def handle_thread_exception(args: threading.ExceptHookArgs) -> None:
        payload = {
            "time": utc_ts(),
            "source": f"thread:{getattr(args.thread, 'name', 'unknown')}",
            "type": args.exc_type.__name__ if args.exc_type else "Exception",
            "error": str(args.exc_value),
            "traceback": "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)),
        }
        append_jsonl(RUNTIME_ERROR_LOG, payload)
        threading.__excepthook__(args)

    sys.excepthook = handle_sys_exception
    if hasattr(threading, "excepthook"):
        threading.excepthook = handle_thread_exception


def safe_project(value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = (ROOT / path).resolve()
    return path.resolve()


def app_project(name: str) -> Path:
    slug = safe_name(name, max_length=80, fallback=time.strftime("project_%Y%m%d_%H%M%S"))
    return (PROJECTS_DIR / slug).resolve()


def run_pipeline_command(args: list[str]) -> dict[str, Any]:
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=str(ROOT),
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    return {"returncode": proc.returncode, "output": proc.stdout.strip()}


def project_summary(project: Path) -> dict[str, Any]:
    paths = project_paths(project)
    return {
        "name": project.name,
        "path": str(project),
        "storyboard": paths["storyboard"].exists(),
        "asset_prompts": paths["asset_prompts"].exists(),
        "assets": len(list(paths["assets"].glob("*"))) if paths["assets"].exists() else 0,
        "videos": len(list(paths["videos"].glob("*"))) if paths["videos"].exists() else 0,
        "updated_at": project.stat().st_mtime if project.exists() else None,
    }


def list_projects() -> list[dict[str, Any]]:
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    projects = [project_summary(path) for path in sorted(PROJECTS_DIR.iterdir()) if path.is_dir()]
    return sorted(projects, key=lambda item: item.get("updated_at") or 0, reverse=True)


def init_project_folder(project: Path) -> None:
    result = run_pipeline_command(["init-project", str(project)])
    if result["returncode"]:
        raise RuntimeError(result["output"])
    apply_app_defaults_to_project(project)


def apply_app_defaults_to_project(project: Path) -> None:
    pipeline_config = load_app_config().get("pipeline") or {}
    if pipeline_config:
        write_project_config(project, pipeline_config)


def save_input_texts(project: Path, data: dict[str, Any]) -> dict[str, str]:
    paths = project_paths(project)
    paths["asset_tasks"].parent.mkdir(parents=True, exist_ok=True)
    input_dir = project / "input"
    input_dir.mkdir(parents=True, exist_ok=True)
    saved: dict[str, str] = {}
    if data.get("asset_tasks_text") is not None:
        tasks = parse_task_array(str(data.get("asset_tasks_text") or ""), "asset_tasks_text")
        target = paths["asset_tasks"]
        target.write_text(json.dumps(tasks, ensure_ascii=False, indent=2), encoding="utf-8")
        input_target = paths["input_asset_tasks"]
        input_target.write_text(json.dumps(tasks, ensure_ascii=False, indent=2), encoding="utf-8")
        saved["asset_tasks.json"] = str(target)
        saved["input/asset_tasks.json"] = str(input_target)
    if data.get("video_tasks_text") is not None:
        tasks = parse_task_array(str(data.get("video_tasks_text") or ""), "video_tasks_text")
        target = paths["video_tasks"]
        target.write_text(json.dumps(tasks, ensure_ascii=False, indent=2), encoding="utf-8")
        input_target = paths["input_video_tasks"]
        input_target.write_text(json.dumps(tasks, ensure_ascii=False, indent=2), encoding="utf-8")
        saved["video_tasks.json"] = str(target)
        saved["input/video_tasks.json"] = str(input_target)
    for key in ("asset_tasks_file", "video_tasks_file"):
        source = data.get(key)
        if not isinstance(source, dict):
            continue
        text = source.get("text")
        if text is None:
            continue
        filename = safe_name(Path(str(source.get("name") or key)).name, max_length=128, fallback=f"{key}.json")
        if filename in {"asset_tasks.json", "video_tasks.json"}:
            continue
        target = input_dir / filename
        target.write_text(str(text), encoding="utf-8")
        saved[f"input/{filename}"] = str(target)
    return saved


def parse_task_array(text: str, field_name: str) -> list[dict[str, Any]]:
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{field_name} must be valid JSON: {exc}") from exc
    if isinstance(value, dict):
        if value.get("$schema"):
            raise ValueError(f"{field_name} looks like a JSON schema; import the generated task JSON file instead")
        for key in ("tasks", "asset_tasks", "video_tasks"):
            if isinstance(value.get(key), list):
                value = value[key]
                break
    if not isinstance(value, list):
        raise ValueError(f"{field_name} must be a JSON array")
    tasks: list[dict[str, Any]] = []
    for index, item in enumerate(value, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"{field_name}[{index}] must be an object")
        if not str(item.get("id") or "").strip():
            raise ValueError(f"{field_name}[{index}] missing id")
        if not str(item.get("prompt") or "").strip():
            raise ValueError(f"{field_name}[{index}] missing prompt")
        tasks.append(item)
    return tasks


def write_project_config(project: Path, config: dict[str, Any]) -> None:
    if not config:
        return
    target = project_paths(project)["config"]
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")


def import_inputs(project: Path, data: dict[str, Any]) -> list[str]:
    copied: list[str] = []
    if not data.get("copy_inputs", True):
        return copied
    paths = project_paths(project)
    paths["storyboard"].parent.mkdir(parents=True, exist_ok=True)
    mapping = [
        ("storyboard_path", paths["storyboard"]),
        ("asset_prompts_path", paths["asset_prompts"]),
    ]
    for key, destination in mapping:
        source_value = str(data.get(key) or "").strip()
        if not source_value:
            continue
        source = Path(source_value).expanduser()
        if not source.exists():
            raise FileNotFoundError(f"missing input file: {source}")
        shutil.copyfile(source, destination)
        copied.append(str(destination))
    return copied


def env_for_run(data: dict[str, Any]) -> dict[str, str]:
    env = os.environ.copy()
    values = {
        "APIMART_BASE_URL": data.get("base_url"),
        "IMAGE2_BASE_URL": data.get("base_url"),
        "SEEDANCE_BASE_URL": data.get("base_url"),
        "IMAGE2_MODEL": data.get("image_model"),
        "SEEDANCE_MODEL": data.get("video_model"),
        "APIMART_API_KEY": data.get("api_key"),
    }
    for key, value in values.items():
        if value is not None and str(value).strip():
            env[key] = str(value).strip()
    return env


def fixed_apimart_model_catalog() -> dict[str, Any]:
    return {
        "models": [APIMART_IMAGE_MODEL, APIMART_VIDEO_MODEL],
        "image_models": [APIMART_IMAGE_MODEL],
        "video_models": [APIMART_VIDEO_MODEL],
        "source_url": "fixed-apimart-workflow",
        "source_kind": "fixed_apimart_workflow",
        "attempts": [],
        "raw_payload": None,
    }


def fetch_model_catalog(base_url: str, api_key: str = "", model_hints: list[str] | None = None) -> dict[str, Any]:
    return fixed_apimart_model_catalog()


def model_catalog_request(data: dict[str, Any]) -> dict[str, Any]:
    return fetch_model_catalog(
        str(data.get("base_url") or ""),
        str(data.get("api_key") or ""),
        model_hints=[
            str(data.get("image_model") or ""),
            str(data.get("video_model") or ""),
        ],
    )


def model_catalog_query(query: dict[str, list[str]]) -> dict[str, Any]:
    if "api_key" in query:
        raise ValueError("API key is not accepted in GET /api/models; use POST")

    def query_value(name: str) -> str:
        values = query.get(name) or [""]
        return str(values[0] or "")

    return fetch_model_catalog(
        query_value("base_url"),
        "",
        model_hints=[query_value("image_model"), query_value("video_model")],
    )


def commands_for_mode(project: Path, data: dict[str, Any]) -> list[dict[str, Any]]:
    mode = str(data.get("mode") or "")
    resolution = str(data.get("resolution") or "480p")
    asset_concurrency = str(data.get("asset_concurrency") or 4)
    video_concurrency = str(data.get("video_concurrency") or 2)
    force = bool(data.get("force"))
    commands: list[dict[str, Any]] = []
    if mode == "assets":
        generate = [
            sys.executable,
            str(SCRIPT),
            "generate-assets",
            str(project),
            "--download",
            "--concurrency",
            asset_concurrency,
        ]
        if force:
            generate.append("--force")
        commands.append(
            {
                "id": "generate-assets",
                "label": "Generate assets",
                "gate": "asset",
                "command": generate,
            }
        )
    if mode == "videos":
        generate = [
            sys.executable,
            str(SCRIPT),
            "generate-videos",
            str(project),
            "--download",
            "--concurrency",
            video_concurrency,
        ]
        if force:
            generate.append("--force")
        commands.append(
            {
                "id": "generate-videos",
                "label": "Generate videos",
                "gate": "video",
                "command": generate,
            }
        )
    if mode in {"videos", "check"}:
        commands.append(
            {
                "id": "check",
                "label": "Check outputs",
                "gate": "cpu",
                "command": [sys.executable, str(SCRIPT), "check", str(project), "--strict"],
            }
        )
    if not commands:
        raise ValueError(f"unsupported mode: {mode}")
    return commands


def step_progress(steps: list[dict[str, Any]]) -> int:
    total = len(steps)
    if not total:
        return 0
    done = sum(1 for step in steps if step.get("status") == "succeeded")
    return int((done / total) * 100)


def update_gate_config() -> None:
    config = ensure_app_config()
    runtime_cfg = config.get("runtime") or {}
    desired = {
        "cpu": int(runtime_cfg.get("max_cpu_jobs") or 1),
        "asset": int(runtime_cfg.get("max_asset_jobs") or 1),
        "video": int(runtime_cfg.get("max_video_jobs") or 1),
    }
    for name, size in desired.items():
        size = max(1, size)
        if GATE_SIZES.get(name) != size:
            GATES[name] = threading.BoundedSemaphore(size)
            GATE_SIZES[name] = size
    RUNTIME_META["gate_sizes"] = dict(GATE_SIZES)
    RUNTIME_META["config_mtime"] = APP_CONFIG_PATH.stat().st_mtime if APP_CONFIG_PATH.exists() else None


def mark_interrupted_jobs() -> None:
    changed = False
    for job in JOBS.values():
        if job.get("status") in {"queued", "running"}:
            job["status"] = "interrupted"
            job["finished_at"] = utc_ts()
            job["error"] = "server restarted before job finished"
            for step in job.get("steps", []):
                if step.get("status") in {"queued", "running"}:
                    step["status"] = "interrupted"
            changed = True
    if changed:
        persist_runtime_state()


def load_runtime_state() -> None:
    if not RUNTIME_STATE_PATH.exists():
        return
    payload = json.loads(RUNTIME_STATE_PATH.read_text(encoding="utf-8"))
    meta = payload.get("meta") if isinstance(payload, dict) else {}
    jobs = payload.get("jobs") if isinstance(payload, dict) else []
    if isinstance(meta, dict):
        RUNTIME_META.update(meta)
    if isinstance(jobs, list):
        for job in jobs:
            if isinstance(job, dict) and job.get("id"):
                JOBS[str(job["id"])] = job
    mark_interrupted_jobs()


def append_log(job_id: str, line: str) -> None:
    with RUNTIME_LOCK:
        job = JOBS[job_id]
        job.setdefault("logs", []).append(line)
        job["last_log_at"] = utc_ts()
        persist_runtime_state()


def update_job(job_id: str, **changes: Any) -> dict[str, Any]:
    with RUNTIME_LOCK:
        job = JOBS[job_id]
        job.update(changes)
        job["progress"] = step_progress(job.get("steps", []))
        persist_runtime_state()
        return deepcopy(job)


def set_step_status(job_id: str, step_id: str, status: str, **changes: Any) -> None:
    with RUNTIME_LOCK:
        job = JOBS[job_id]
        for step in job.get("steps", []):
            if step.get("id") == step_id:
                step["status"] = status
                step.update(changes)
                break
        job["progress"] = step_progress(job.get("steps", []))
        persist_runtime_state()


def job_public_view(job: dict[str, Any], *, include_logs: bool = False) -> dict[str, Any]:
    if include_logs:
        return deepcopy(job)
    return {key: value for key, value in job.items() if key != "logs"}


def build_job(job_id: str, data: dict[str, Any]) -> dict[str, Any]:
    project = safe_project(str(data.get("project") or ""))
    steps = []
    for item in commands_for_mode(project, data):
        steps.append(
            {
                "id": item["id"],
                "label": item["label"],
                "gate": item["gate"],
                "command": item["command"],
                "status": "queued",
            }
        )
    return {
        "id": job_id,
        "mode": data.get("mode") or "full",
        "project": str(project),
        "status": "queued",
        "resume_count": 0,
        "logs": [],
        "created_at": utc_ts(),
        "progress": 0,
        "steps": steps,
        "config_snapshot": {
            "base_url": data.get("base_url"),
            "image_model": data.get("image_model"),
            "video_model": data.get("video_model"),
            "resolution": data.get("resolution"),
            "asset_concurrency": data.get("asset_concurrency"),
            "video_concurrency": data.get("video_concurrency"),
        },
    }


def next_runnable_steps(job: dict[str, Any]) -> list[dict[str, Any]]:
    return [step for step in job.get("steps", []) if step.get("status") not in {"succeeded", "skipped"}]


def resume_job(job_id: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
    with RUNTIME_LOCK:
        job = JOBS[job_id]
        if job.get("status") == "running":
            raise RuntimeError("job is already running")
        resume_data = {
            "project": job.get("project"),
            "mode": job.get("mode"),
            **(data or {}),
        }
        current_steps = build_job(job_id, resume_data)["steps"]
        current_step_ids = [step.get("id") for step in current_steps]
        existing_step_ids = [step.get("id") for step in job.get("steps", [])]
        if existing_step_ids != current_step_ids:
            job["steps"] = current_steps
            job["progress"] = 0
        if not next_runnable_steps(job):
            raise RuntimeError("job has no remaining steps to resume")
        if data:
            job["config_snapshot"] = {
                **(job.get("config_snapshot") or {}),
                **{k: v for k, v in data.items() if k in {"base_url", "image_model", "video_model", "resolution", "asset_concurrency", "video_concurrency"}},
            }
        job["status"] = "queued"
        job["resume_count"] = int(job.get("resume_count") or 0) + 1
        job["error"] = ""
        for step in job.get("steps", []):
            if step.get("status") in {"failed", "interrupted", "running"}:
                step["status"] = "queued"
                step.pop("started_at", None)
                step.pop("finished_at", None)
        persist_runtime_state()
        return deepcopy(job)


def delete_job(job_id: str) -> dict[str, Any]:
    with RUNTIME_LOCK:
        job = JOBS.get(job_id)
        if not job:
            raise KeyError(job_id)
        if job.get("status") == "running":
            raise RuntimeError("cannot delete running job")
        deleted = deepcopy(job)
        JOBS.pop(job_id, None)
        JOB_THREADS.pop(job_id, None)
        persist_runtime_state()
        return deleted


def active_gate_counts() -> dict[str, int]:
    counts = {name: 0 for name in GATES}
    for job in JOBS.values():
        if job.get("status") != "running":
            continue
        for step in job.get("steps", []):
            if step.get("status") == "running":
                counts[step.get("gate") or "cpu"] = counts.get(step.get("gate") or "cpu", 0) + 1
    return counts


def runtime_summary() -> dict[str, Any]:
    jobs = list(JOBS.values())
    counts = {
        "queued": 0,
        "running": 0,
        "succeeded": 0,
        "failed": 0,
        "interrupted": 0,
    }
    for job in jobs:
        status = str(job.get("status") or "")
        if status in counts:
            counts[status] += 1
    progress_values = [int(job.get("progress") or 0) for job in jobs if job.get("status") not in TERMINAL_STATES]
    average_progress = int(sum(progress_values) / len(progress_values)) if progress_values else 0
    return {
        "counts": counts,
        "total_jobs": len(jobs),
        "average_progress": average_progress,
        "gates": {
            "sizes": dict(GATE_SIZES),
            "active": active_gate_counts(),
        },
        "config": {
            "path": str(APP_CONFIG_PATH),
            "mtime": APP_CONFIG_PATH.stat().st_mtime if APP_CONFIG_PATH.exists() else None,
            "revision": int(APP_CONFIG_PATH.stat().st_mtime_ns) if APP_CONFIG_PATH.exists() else 0,
        },
        "runtime": {
            "state_path": str(RUNTIME_STATE_PATH),
            "error_log": str(RUNTIME_ERROR_LOG),
            "started_at": RUNTIME_META.get("started_at"),
        },
    }


def run_job(job_id: str, data: dict[str, Any]) -> None:
    with RUNTIME_LOCK:
        if job_id not in JOBS:
            JOBS[job_id] = build_job(job_id, data)
        job = JOBS[job_id]
        job["status"] = "running"
        job["started_at"] = job.get("started_at") or utc_ts()
        job["finished_at"] = None
        persist_runtime_state()
    try:
        update_gate_config()
        project = safe_project(str(data.get("project") or job.get("project") or ""))
        append_log(job_id, f"project: {project}")
        write_project_config(project, data.get("config") or {})
        copied = import_inputs(project, data)
        for item in copied:
            append_log(job_id, f"copied input: {item}")
        env = env_for_run(data)
        for step in JOBS[job_id]["steps"]:
            if step.get("status") == "succeeded":
                append_log(job_id, f"skip {step['id']} (already succeeded)")
                continue
            gate_name = step.get("gate") or "cpu"
            gate = GATES.get(gate_name) or threading.BoundedSemaphore(1)
            append_log(job_id, f"waiting for gate [{gate_name}]")
            with gate:
                set_step_status(job_id, step["id"], "running", started_at=utc_ts())
                append_log(job_id, "> " + subprocess.list2cmdline(step["command"]))
                proc = subprocess.Popen(
                    step["command"],
                    cwd=str(ROOT),
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                assert proc.stdout is not None
                for line in proc.stdout:
                    append_log(job_id, line.rstrip())
                code = proc.wait()
                if code:
                    set_step_status(job_id, step["id"], "failed", finished_at=utc_ts(), returncode=code)
                    raise RuntimeError(f"command failed with exit code {code}: {step['id']}")
                set_step_status(job_id, step["id"], "succeeded", finished_at=utc_ts(), returncode=code)
        update_job(job_id, status="succeeded", finished_at=utc_ts(), error="")
    except Exception as exc:
        append_log(job_id, f"error: {exc}")
        record_runtime_exception(f"job:{job_id}", exc)
        update_job(job_id, status="failed", error=str(exc), finished_at=utc_ts())
    finally:
        with RUNTIME_LOCK:
            JOB_THREADS.pop(job_id, None)


def queue_job(data: dict[str, Any], *, existing_job_id: str | None = None) -> dict[str, Any]:
    with RUNTIME_LOCK:
        job_id = existing_job_id or str(int(utc_ts() * 1000))
        if existing_job_id is None:
            JOBS[job_id] = build_job(job_id, data)
        persist_runtime_state()
    thread = threading.Thread(target=run_job, args=(job_id, data), daemon=True, name=f"job-{job_id}")
    JOB_THREADS[job_id] = thread
    thread.start()
    return JOBS[job_id]


def list_outputs(project: Path) -> dict[str, Any]:
    paths = project_paths(project)
    result: dict[str, Any] = {"assets": [], "videos": [], "errors": paths["errors"].exists()}
    for kind, folder in (("assets", paths["assets"]), ("videos", paths["videos"])):
        if not folder.exists():
            continue
        for path in sorted(folder.glob("*")):
            if path.is_file():
                rel = path.relative_to(project)
                result[kind].append(
                    {
                        "name": path.name,
                        "path": str(path),
                        "size": path.stat().st_size,
                        "mtime": path.stat().st_mtime,
                        "url": "/api/media?" + urllib.parse.urlencode({"project": str(project), "path": str(path)}),
                        "relative": str(rel),
                    }
                )
    return result


def server_storyboard_view(project: Path) -> dict[str, Any]:
    paths = project_paths(project)
    asset_tasks_path = paths["asset_tasks"] if paths["asset_tasks"].exists() else paths["input_asset_tasks"]
    video_tasks_path = paths["video_tasks"] if paths["video_tasks"].exists() else paths["input_video_tasks"]
    asset_tasks = read_json(asset_tasks_path, default=[]) if asset_tasks_path.exists() else []
    video_tasks = read_json(video_tasks_path, default=[]) if video_tasks_path.exists() else []
    return {
        "asset_tasks": len(asset_tasks) if isinstance(asset_tasks, list) else 0,
        "video_tasks": len(video_tasks) if isinstance(video_tasks, list) else 0,
        "asset_tasks_exists": paths["asset_tasks"].exists() or paths["input_asset_tasks"].exists(),
        "video_tasks_exists": paths["video_tasks"].exists() or paths["input_video_tasks"].exists(),
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "Image2VideoLocal/0.2"

    def log_message(self, fmt: str, *args: Any) -> None:
        print("[%s] %s" % (self.log_date_time_string(), fmt % args))

    def send_bytes(self, data: bytes, *, status: int = 200, content_type: str = "application/json; charset=utf-8") -> None:
        self.send_response(status)
        self.send_header("content-type", content_type)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, data: Any, *, status: int = 200) -> None:
        self.send_bytes(json_bytes(data), status=status)

    def send_error_json(self, status: int, message: str) -> None:
        self.send_json({"error": message}, status=status)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        query = urllib.parse.parse_qs(parsed.query)
        try:
            if parsed.path in {"/", "/ui", "/ui/"}:
                self.serve_file(UI_DIR / "index.html")
                return
            if parsed.path.startswith("/ui/"):
                self.serve_file(resolve_ui_asset(parsed.path.removeprefix("/ui/")))
                return
            if parsed.path == "/api/health":
                config = ensure_app_config()
                self.send_json(
                    {
                        "ok": True,
                        "root": str(ROOT),
                        "app_config_path": str(APP_CONFIG_PATH),
                        "server": config.get("server", {}),
                    }
                )
                return
            if parsed.path == "/api/runtime":
                update_gate_config()
                self.send_json(runtime_summary())
                return
            if parsed.path == "/api/app-config":
                config = ensure_app_config()
                self.send_json(
                    {
                        "config": config,
                        "path": str(APP_CONFIG_PATH),
                        "revision": int(APP_CONFIG_PATH.stat().st_mtime_ns) if APP_CONFIG_PATH.exists() else 0,
                    }
                )
                return
            if parsed.path == "/api/models":
                self.send_json(model_catalog_query(query))
                return
            if parsed.path == "/api/jobs":
                with RUNTIME_LOCK:
                    jobs = [job_public_view(job) for job in JOBS.values()]
                jobs = sorted(jobs, key=lambda item: item.get("created_at") or 0, reverse=True)
                self.send_json({"jobs": jobs})
                return
            if parsed.path.startswith("/api/jobs/"):
                job_id = parsed.path.rsplit("/", 1)[-1]
                with RUNTIME_LOCK:
                    job = JOBS.get(job_id)
                    if not job:
                        self.send_error_json(404, "job not found")
                        return
                    self.send_json(job_public_view(job, include_logs=True))
                return
            if parsed.path == "/api/outputs":
                project = safe_project(query.get("project", [""])[0])
                self.send_json(list_outputs(project))
                return
            if parsed.path == "/api/project-state":
                project = safe_project(query.get("project", [""])[0])
                self.send_json(server_storyboard_view(project))
                return
            if parsed.path == "/api/projects":
                self.send_json({"projects": list_projects(), "root": str(PROJECTS_DIR)})
                return
            if parsed.path == "/api/media":
                project = safe_project(query.get("project", [""])[0])
                path = Path(query.get("path", [""])[0]).resolve()
                output_root = (project / "output").resolve()
                if not is_within(path, output_root) or not path.is_file():
                    self.send_error_json(403, "media path is outside project output")
                    return
                self.serve_file(path)
                return
            self.send_error_json(404, "not found")
        except ValueError as exc:
            self.send_error_json(400, str(exc))
        except Exception as exc:
            self.send_error_json(500, str(exc))

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        try:
            if not browser_origin_allowed(self.headers.get("origin"), self.headers.get("host") or ""):
                self.send_error_json(403, "cross-origin request denied")
                return
            data = read_json_body(self)
            if parsed.path == "/api/models":
                self.send_json(model_catalog_request(data))
                return
            if parsed.path == "/api/run":
                job = queue_job(data)
                self.send_json({"job_id": job["id"], "job": job_public_view(job)})
                return
            if parsed.path.startswith("/api/jobs/") and parsed.path.endswith("/resume"):
                parts = parsed.path.split("/")
                job_id = parts[-2]
                job = resume_job(job_id, data)
                queued = queue_job(data or {"project": job["project"], "mode": job["mode"]}, existing_job_id=job_id)
                self.send_json({"job_id": job_id, "job": job_public_view(queued)})
                return
            if parsed.path == "/api/app-config":
                saved = save_app_config(data.get("config") or {})
                update_gate_config()
                self.send_json(
                    {
                        "config": saved,
                        "path": str(APP_CONFIG_PATH),
                        "revision": int(APP_CONFIG_PATH.stat().st_mtime_ns) if APP_CONFIG_PATH.exists() else 0,
                    }
                )
                return
            if parsed.path == "/api/projects":
                project = app_project(str(data.get("name") or ""))
                init_project_folder(project)
                self.send_json({"project": project_summary(project)})
                return
            if parsed.path == "/api/project/inputs":
                project = safe_project(str(data.get("project") or ""))
                project.mkdir(parents=True, exist_ok=True)
                if not (project / "config").exists():
                    init_project_folder(project)
                saved = save_input_texts(project, data)
                self.send_json({"project": project_summary(project), "saved": saved})
                return
            self.send_error_json(404, "not found")
        except Exception as exc:
            self.send_error_json(500, str(exc))

    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        try:
            if not browser_origin_allowed(self.headers.get("origin"), self.headers.get("host") or ""):
                self.send_error_json(403, "cross-origin request denied")
                return
            if parsed.path.startswith("/api/jobs/"):
                job_id = urllib.parse.unquote(parsed.path.rsplit("/", 1)[-1])
                try:
                    deleted = delete_job(job_id)
                except KeyError:
                    self.send_error_json(404, "job not found")
                    return
                except RuntimeError as exc:
                    self.send_error_json(409, str(exc))
                    return
                self.send_json({"job_id": job_id, "job": job_public_view(deleted)})
                return
            self.send_error_json(404, "not found")
        except Exception as exc:
            self.send_error_json(500, str(exc))

    def do_OPTIONS(self) -> None:
        if not browser_origin_allowed(self.headers.get("origin"), self.headers.get("host") or ""):
            self.send_error_json(403, "cross-origin request denied")
            return
        self.send_bytes(b"", status=204, content_type="text/plain")

    def serve_file(self, path: Path) -> None:
        path = path.resolve()
        if not path.exists() or not path.is_file():
            self.send_error_json(404, "file not found")
            return
        content_type = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        self.send_bytes(path.read_bytes(), content_type=content_type)


def main(*, default_host: str = "127.0.0.1", default_port: int = 8765) -> None:
    install_exception_hooks()
    ensure_app_config()
    load_runtime_state()
    update_gate_config()
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default=default_host)
    parser.add_argument("--port", default=default_port, type=int)
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"serving image2 video pipeline UI at http://{args.host}:{args.port}/ui/")
    server.serve_forever()


if __name__ == "__main__":
    main()
