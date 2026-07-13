#!/usr/bin/env python3
"""Local image2 -> Seedance batch pipeline.

Only Python stdlib is used. API defaults follow common async task APIs:
POST /contents/generations/tasks and GET /contents/generations/tasks/{task_id}.
Override model/base URL/paths in config/config.json or environment variables.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from project_runtime import append_jsonl, ensure_project_readme, project_paths, read_json, safe_name, write_json


DEFAULT_CONFIG = {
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
        "video_concurrency": 4,
    },
}

DONE = {"succeeded", "success", "completed", "done"}
FAILED = {"failed", "error", "cancelled", "canceled", "expired"}
PLACEHOLDER_API_KEYS = {
    "PASTE_YOUR_KEY_HERE",
    "YOUR_API_KEY",
    "YOUR_API_KEY_HERE",
    "sk-...",
    "<YOUR_API_KEY>",
}


def die(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(1)


def is_placeholder_api_key(value: str) -> bool:
    key = str(value or "").strip()
    if not key:
        return False
    return key in PLACEHOLDER_API_KEYS or "PASTE" in key.upper() or "YOUR_" in key.upper()

def compact(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: compact(v) for k, v in value.items() if v not in (None, "", [], {})}
    if isinstance(value, list):
        return [compact(v) for v in value if v not in (None, "", [], {})]
    return value

def normalized(value: Any) -> str:
    return str(value or "").strip().casefold()


def load_config(project: Path) -> dict[str, Any]:
    cfg = DEFAULT_CONFIG | {}
    path = project_paths(project)["config"]
    if path.exists():
        try:
            user_cfg = read_json(path)
        except FileNotFoundError:
            user_cfg = {}
        for section, values in user_cfg.items():
            if isinstance(values, dict) and isinstance(cfg.get(section), dict):
                cfg[section].update(values)
            else:
                cfg[section] = values
    return cfg


def init_project(args: argparse.Namespace) -> None:
    project = args.project
    paths = project_paths(project)
    for folder in [
        project / "config",
        project / "input",
        project / "work",
        paths["assets"] / "characters",
        paths["assets"] / "scenes",
        paths["assets"] / "props",
        paths["assets"] / "crowds",
        paths["videos"],
        paths["logs"],
    ]:
        folder.mkdir(parents=True, exist_ok=True)
    if not paths["config"].exists():
        write_json(paths["config"], DEFAULT_CONFIG)
    ensure_project_readme(project)
    print(f"initialized {project}")




def asset_task(asset_type: str, name: str, prompt: str, index: int) -> dict[str, Any]:
    asset_type = asset_type or "asset"
    name = name or f"{asset_type}_{index:03d}"
    return {
        "id": f"{asset_type}_{index:03d}",
        "type": asset_type,
        "name": name,
        "prompt": prompt,
    }


def parse_asset_prompts(text: str) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    current_type = "asset"
    current_name = ""
    in_fence = False
    fence_lines: list[str] = []

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            heading = line.lstrip("#").strip()
            if any(word in heading for word in ("角色", "character", "Character")):
                current_type = "character"
            elif any(word in heading for word in ("场景", "scene", "Scene")):
                current_type = "scene"
            elif any(word in heading for word in ("道具", "prop", "Prop")):
                current_type = "prop"
            elif any(word in heading for word in ("群像", "crowd", "Crowd")):
                current_type = "crowd"
            current_name = heading
            continue
        if line.startswith("```"):
            if in_fence:
                prompt = "\n".join(fence_lines).strip()
                if prompt:
                    tasks.append(asset_task(current_type, current_name, prompt, len(tasks) + 1))
                fence_lines = []
            in_fence = not in_fence
            continue
        if in_fence:
            fence_lines.append(raw)
            continue
        if "Prompt" in line or "prompt" in line or "提示词" in line:
            prompt = re.sub(r"^[-*\s]*[^:：]{0,30}[:：]", "", line).strip()
            if prompt:
                tasks.append(asset_task(current_type, current_name, prompt, len(tasks) + 1))
    return tasks


def prepare_assets(args: argparse.Namespace) -> None:
    paths = project_paths(args.project)
    text = paths["asset_prompts"].read_text(encoding="utf-8-sig")
    tasks = parse_asset_prompts(text)
    if not tasks:
        die("no asset prompts found; use fenced code blocks or lines containing Prompt/提示词")
    write_json(paths["asset_tasks"], tasks)
    print(f"wrote {paths['asset_tasks']} ({len(tasks)} tasks)")


def asset_urls(asset_manifest: dict[str, Any]) -> list[str]:
    urls: list[str] = []
    if not isinstance(asset_manifest, dict):
        return urls
    for item in asset_manifest.values():
        if isinstance(item, dict):
            if item.get("url"):
                urls.append(str(item["url"]))
            for url in item.get("urls") or []:
                if isinstance(url, str):
                    urls.append(url)
    return list(dict.fromkeys(urls))


def asset_urls_for_group(asset_manifest: dict[str, Any], group: dict[str, Any]) -> list[str]:
    refs = group.get("references") or {}
    wanted = {
        "character": {normalized(v) for v in refs.get("characters") or []},
        "crowd": {normalized(v) for v in refs.get("crowds") or []},
        "scene": {normalized(v) for v in refs.get("scenes") or []},
        "prop": {normalized(v) for v in refs.get("props") or []},
    }
    urls: list[str] = []
    for asset_id, item in asset_manifest.items():
        if not isinstance(item, dict):
            continue
        asset_type = normalized(item.get("type"))
        names = {normalized(asset_id), normalized(item.get("id")), normalized(item.get("name"))}
        if not any(name in wanted.get(asset_type, set()) for name in names):
            continue
        if item.get("url"):
            urls.append(str(item["url"]))
        for url in item.get("urls") or []:
            if isinstance(url, str):
                urls.append(url)
    return list(dict.fromkeys(urls))


def task_signature(task: dict[str, Any], model: str, defaults: dict[str, Any]) -> str:
    payload = {
        "model": task.get("model") or model,
        "prompt": task.get("prompt"),
        "image_urls": task.get("image_urls") or [],
        "size": (
            task.get("size")
            or task.get("ratio")
            or defaults.get("asset_size")
            or defaults.get("video_size")
            or defaults.get("ratio")
        ),
        "resolution": task.get("resolution") or defaults.get("asset_resolution") or defaults.get("resolution"),
        "n": task.get("n") or defaults.get("n"),
        "duration": task.get("duration") or defaults.get("duration"),
        "generate_audio": task.get("generate_audio", defaults.get("generate_audio", False)),
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def storyboard_prompt(group: dict[str, Any], asset_manifest: dict[str, Any]) -> str:
    parts: list[str] = []
    group_id = group.get("group_id") or group.get("id")
    parts.append(f"Storyboard group {group_id}.")
    if group.get("duration"):
        parts.append(f"Duration: {group['duration']} seconds.")
    refs = group.get("references") or {}
    for key in ("characters", "crowds", "scenes", "props"):
        values = refs.get(key) or []
        if values:
            parts.append(f"{key}: {', '.join(map(str, values))}.")
    rhythm = group.get("rhythm") or {}
    if rhythm:
        for key in ("theme", "axis", "strategy"):
            if rhythm.get(key):
                parts.append(f"{key}: {rhythm[key]}.")
    if group.get("camera_track"):
        parts.append(f"camera_track: {group['camera_track']}.")
    blocking = group.get("blocking") or {}
    for phase in ("entry", "exit"):
        state = blocking.get(phase)
        if isinstance(state, dict):
            details = " ".join(
                f"{key}: {value}"
                for key, value in state.items()
                if value not in (None, "", [], {})
            )
            if details:
                parts.append(f"{phase}: {details}.")
    if blocking.get("beats"):
        parts.append("beats: " + "; ".join(map(str, blocking["beats"])) + ".")
    for segment in group.get("segments") or []:
        if segment.get("time_range"):
            parts.append(f"Time range: {segment['time_range']}.")
        for shot in segment.get("slices") or []:
            line = " ".join(
                str(shot.get(k, "")).strip()
                for k in ("time", "action", "camera", "lighting", "sound", "dialogue")
                if shot.get(k)
            )
            if line:
                parts.append(line)
        line = " ".join(
            str(segment.get(k, "")).strip()
            for k in ("time", "type", "action", "lens", "lighting", "audio", "dialogue")
            if segment.get(k)
        )
        if line:
            parts.append(line)

    urls = asset_urls_for_group(asset_manifest, group)
    if urls:
        parts.append("Use the attached references to preserve character, scene, and prop consistency.")
    return "\n".join(parts)


def prepare_videos(args: argparse.Namespace) -> None:
    paths = project_paths(args.project)
    cfg = load_config(args.project)
    storyboard = read_json(paths["storyboard"])
    asset_manifest = read_json(paths["asset_manifest"], default={})
    groups = storyboard.get("groups") if isinstance(storyboard, dict) else None
    if not isinstance(groups, list):
        die("storyboard.json must contain a groups array")
    tasks = []
    resolution = args.resolution or cfg["defaults"].get("resolution")
    for group in groups:
        group_id = group.get("group_id") or len(tasks) + 1
        tasks.append(
            {
                "id": f"group_{int(group_id):03d}" if str(group_id).isdigit() else safe_name(str(group_id)),
                "prompt": storyboard_prompt(group, asset_manifest),
                "image_urls": asset_urls_for_group(asset_manifest, group),
                "ratio": cfg["defaults"].get("ratio"),
                "duration": group.get("duration") or cfg["defaults"].get("duration"),
                "resolution": resolution,
                "metadata": {"group_id": group_id},
            }
        )
    write_json(paths["video_tasks"], tasks)
    print(f"wrote {paths['video_tasks']} ({len(tasks)} tasks)")


def request_json(
    method: str,
    url: str,
    api_key: str,
    payload: dict[str, Any] | None = None,
    *,
    user_agent: str = "image2-video-pipeline/0.1",
) -> dict[str, Any]:
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": user_agent,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{method} {url} -> HTTP {exc.code}: {detail}") from exc


def find_urls(value: Any) -> list[str]:
    urls: list[str] = []
    if isinstance(value, dict):
        for child in value.values():
            urls.extend(find_urls(child))
    elif isinstance(value, list):
        for child in value:
            urls.extend(find_urls(child))
    elif isinstance(value, str) and value.startswith(("http://", "https://")):
        urls.append(value)
    return urls


def response_id(response: dict[str, Any]) -> str:
    for root in (response, response.get("data") if isinstance(response.get("data"), dict) else {}):
        for key in ("id", "task_id", "taskId"):
            if root.get(key):
                return str(root[key])
    data = response.get("data")
    if isinstance(data, list) and data and isinstance(data[0], dict):
        for key in ("id", "task_id", "taskId"):
            if data[0].get(key):
                return str(data[0][key])
    die(f"cannot find task id in response: {response}")


def response_status(response: dict[str, Any]) -> str:
    for root in (response, response.get("data") if isinstance(response.get("data"), dict) else {}):
        for key in ("status", "task_status", "taskStatus"):
            if root.get(key):
                return str(root[key]).lower()
    data = response.get("data")
    if isinstance(data, list) and data and isinstance(data[0], dict):
        for key in ("status", "task_status", "taskStatus"):
            if data[0].get(key):
                return str(data[0][key]).lower()
    return "unknown"


def ratio_to_size(ratio: str, resolution: str | None = None) -> str:
    if resolution == "1080p":
        return "1080x1920" if ratio == "9:16" else "1920x1080"
    if resolution == "720p":
        return "720x1280" if ratio == "9:16" else "1280x720"
    return "720x1280" if ratio == "9:16" else "1280x720"


def build_payload(
    task: dict[str, Any],
    model: str,
    defaults: dict[str, Any],
    *,
    kind: str,
    provider: str,
) -> dict[str, Any]:
    prompt = str(task.get("prompt") or "").strip()
    if not prompt:
        die(f"task {task.get('id')} has no prompt")

    if provider == "apimart":
        if kind == "asset":
            return compact(
                {
                    "model": task.get("model") or model,
                    "prompt": prompt,
                    "n": task.get("n") or defaults.get("n", 1),
                    "size": task.get("size") or task.get("ratio") or defaults.get("asset_size") or defaults.get("ratio"),
                    "resolution": task.get("resolution") or defaults.get("asset_resolution", "2k"),
                    "image_urls": task.get("image_urls") or None,
                }
            )

        return compact(
            {
                "model": task.get("model") or model,
                "prompt": prompt,
                "image_urls": task.get("image_urls") or None,
                "image_with_roles": task.get("image_with_roles") or None,
                "video_urls": task.get("video_urls") or None,
                "audio_urls": task.get("audio_urls") or None,
                "size": task.get("size") or task.get("ratio") or defaults.get("video_size") or defaults.get("ratio"),
                "resolution": task.get("resolution") or defaults.get("resolution", "720p"),
                "duration": int(task.get("duration") or defaults.get("duration", 5)),
                "generate_audio": task.get("generate_audio", defaults.get("generate_audio", False)),
                "return_last_frame": task.get("return_last_frame"),
            }
        )

    if provider == "soullens":
        if kind == "asset":
            return compact(
                {
                    "model": task.get("model") or model,
                    "prompt": prompt,
                    "size": task.get("size") or defaults.get("asset_size", "1024x1024"),
                    "n": task.get("n") or defaults.get("n", 1),
                }
            )

        ratio = str(task.get("ratio") or defaults.get("ratio", "9:16"))
        resolution = str(task.get("resolution") or defaults.get("resolution", "720p"))
        return compact(
            {
                "model": task.get("model") or model,
                "prompt": prompt,
                "image_urls": task.get("image_urls") or None,
                "size": task.get("size") or defaults.get("video_size") or ratio_to_size(ratio, resolution),
                "duration": int(task.get("duration") or defaults.get("duration", 5)),
            }
        )

    suffixes = []
    for key in ("ratio", "duration", "resolution"):
        value = task.get(key)
        if value:
            suffixes.append(f"--{key} {value}")
    if defaults.get("ratio") and "--ratio" not in " ".join(suffixes):
        suffixes.append(f"--ratio {defaults['ratio']}")
    if suffixes:
        prompt = f"{prompt}\n\n{' '.join(suffixes)}"
    content = [{"type": "text", "text": prompt}]
    for url in task.get("image_urls") or []:
        content.append({"type": "image_url", "image_url": {"url": url}})
    return compact({"model": task.get("model") or model, "content": content, "metadata": task.get("metadata")})


def poll(
    remote_id: str,
    cfg: dict[str, Any],
    base_url: str,
    api_key: str,
    user_agent: str,
    get_path: str,
) -> dict[str, Any]:
    api = cfg["api"]
    deadline = time.time() + int(api.get("timeout_seconds", 1800))
    path_template = get_path or api.get("get_path")
    if not path_template:
        die("missing video get path for async polling")
    path = path_template.format(task_id=urllib.parse.quote(remote_id, safe=""))
    url = urllib.parse.urljoin(base_url.rstrip("/") + "/", path.lstrip("/"))
    last = {}
    while time.time() < deadline:
        last = request_json("GET", url, api_key, user_agent=user_agent)
        status = response_status(last)
        if status in DONE:
            return last
        if status in FAILED:
            raise RuntimeError(f"task {remote_id} failed: {last}")
        time.sleep(float(api.get("poll_interval_seconds", 10)))
    raise TimeoutError(f"task {remote_id} timed out: {last}")


def download(url: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=300) as resp:
        path.write_bytes(resp.read())


def run_batch(args: argparse.Namespace, kind: str) -> None:
    project = args.project
    paths = project_paths(project)
    cfg = load_config(project)
    if kind == "asset":
        tasks_path, manifest_path = paths["asset_tasks"], paths["asset_manifest"]
        base_url = os.getenv("IMAGE2_BASE_URL", os.getenv("APIMART_BASE_URL", cfg["api"]["image2_base_url"]))
        api_key = os.getenv("IMAGE2_API_KEY") or os.getenv("APIMART_API_KEY", "")
        model = os.getenv("IMAGE2_MODEL", cfg["models"]["image2"])
        output_dir = paths["assets"]
        concurrency = int(args.concurrency or cfg["defaults"].get("asset_concurrency", 4))
        create_path = cfg["api"].get("image2_create_path") or cfg["api"].get("create_path")
        get_path = cfg["api"].get("image2_get_path") or cfg["api"].get("get_path")
        async_task = bool(get_path)
    else:
        tasks_path, manifest_path = paths["video_tasks"], paths["video_manifest"]
        base_url = os.getenv("SEEDANCE_BASE_URL", os.getenv("APIMART_BASE_URL", cfg["api"]["seedance_base_url"]))
        api_key = os.getenv("SEEDANCE_API_KEY") or os.getenv("APIMART_API_KEY", "")
        model = os.getenv("SEEDANCE_MODEL", cfg["models"]["seedance"])
        output_dir = paths["videos"]
        concurrency = int(args.concurrency or cfg["defaults"].get("video_concurrency", 4))
        create_path = cfg["api"].get("seedance_create_path") or cfg["api"].get("create_path")
        get_path = cfg["api"].get("seedance_get_path") or cfg["api"].get("get_path")
        async_task = True

    tasks = read_json(tasks_path)
    manifest = read_json(manifest_path, default={})
    provider = cfg["api"].get("provider", "ark")
    pending = [
        task
        for task in tasks
        if args.force
        or task["id"] not in manifest
        or manifest[task["id"]].get("task_signature") != task_signature(task, model, cfg["defaults"])
    ]
    user_agent = (
        os.getenv("APIMART_USER_AGENT")
        or os.getenv("SOULLENS_USER_AGENT")
        or cfg["api"].get("user_agent", "image2-video-pipeline/0.1")
    )
    if args.dry_run:
        dry = {
            task["id"]: build_payload(task, model, cfg["defaults"], kind=kind, provider=provider)
            for task in pending
        }
        write_json(project / "work" / f"{kind}_dry_run_payloads.json", dry)
        print(f"wrote dry-run payloads ({len(dry)} tasks)")
        return
    if not api_key:
        die(f"missing API key for {kind}; set IMAGE2_API_KEY or SEEDANCE_API_KEY")
    if is_placeholder_api_key(api_key):
        die(
            f"placeholder API key for {kind}; replace PASTE_YOUR_KEY_HERE with a real key "
            "or uncheck 'include key' and set the environment variable manually"
        )

    create_url = urllib.parse.urljoin(base_url.rstrip("/") + "/", str(create_path).lstrip("/"))

    def submit_and_poll(task: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        payload = build_payload(task, model, cfg["defaults"], kind=kind, provider=provider)
        created = request_json("POST", create_url, api_key, payload, user_agent=user_agent)
        if async_task:
            remote_id = response_id(created)
            final = poll(remote_id, cfg, base_url, api_key, user_agent, str(get_path))
        else:
            remote_id = str(created.get("id") or created.get("task_id") or created.get("taskId") or "")
            final = created
        urls = find_urls(final)
        record = {
            "id": task["id"],
            "name": task.get("name"),
            "type": task.get("type"),
            "model": task.get("model") or model,
            "remote_id": remote_id,
            "status": response_status(final),
            "urls": urls,
            "task_signature": task_signature(task, model, cfg["defaults"]),
        }
        if args.download:
            files = []
            for index, url in enumerate(urls, start=1):
                suffix = Path(urllib.parse.urlparse(url).path).suffix or (".png" if kind == "asset" else ".mp4")
                target = output_dir / f"{safe_name(task['id'])}_{index}{suffix}"
                download(url, target)
                files.append(str(target))
            record["files"] = files
            if urls:
                record["url"] = urls[0]
        return task["id"], record

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        futures = [pool.submit(submit_and_poll, task) for task in pending]
        for future in concurrent.futures.as_completed(futures):
            try:
                task_id, record = future.result()
                manifest[task_id] = record
                write_json(manifest_path, manifest)
                print(f"completed {task_id}")
            except Exception as exc:
                append_jsonl(paths["errors"], {"stage": kind, "error": str(exc), "time": time.time()})
                print(f"failed: {exc}", file=sys.stderr)
    print(f"wrote {manifest_path}")


def project_report(project: Path, strict: bool = False) -> dict[str, Any]:
    paths = project_paths(project)
    video_manifest = read_json(paths["video_manifest"], default={})
    missing_output_files = 0
    if strict:
        for item in video_manifest.values() if isinstance(video_manifest, dict) else []:
            if isinstance(item, dict):
                for file_path in item.get("files") or []:
                    if not Path(file_path).exists():
                        missing_output_files += 1
    report = {
        "storyboard": paths["storyboard"].exists(),
        "asset_prompts": paths["asset_prompts"].exists(),
        "asset_tasks": len(read_json(paths["asset_tasks"], default=[])),
        "asset_manifest": len(read_json(paths["asset_manifest"], default={})),
        "video_tasks": len(read_json(paths["video_tasks"], default=[])),
        "video_manifest": len(video_manifest),
        "errors": paths["errors"].exists(),
    }
    if strict:
        report["missing_output_files"] = missing_output_files
        report["ok"] = (
            report["storyboard"]
            and report["asset_prompts"]
            and missing_output_files == 0
        )
    return report


def check_project(args: argparse.Namespace) -> None:
    report = project_report(args.project, strict=args.strict)
    print(json.dumps(report, ensure_ascii=False, indent=2))


def clear_errors(args: argparse.Namespace) -> None:
    errors = project_paths(args.project)["errors"]
    if errors.exists():
        errors.unlink()
        print(f"removed {errors}")
    else:
        print("no errors file")


def stitch_videos(args: argparse.Namespace) -> None:
    paths = project_paths(args.project)
    manifest = read_json(paths["video_manifest"], default={})
    files: list[Path] = []
    for key in sorted(manifest):
        item = manifest[key]
        if isinstance(item, dict):
            files.extend(Path(path) for path in item.get("files") or [])
    files = [path for path in files if path.exists()]
    if not files:
        die("no downloaded video files found in video_manifest.json")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        die("ffmpeg not found; install ffmpeg or stitch videos manually")
    concat_path = args.project / "work" / "concat.txt"
    concat_path.write_text(
        "\n".join(f"file '{str(path).replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'" for path in files),
        encoding="utf-8",
    )
    output = args.output or (args.project / "output" / "final" / "episode_001.mp4")
    output.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_path), "-c", "copy", str(output)],
        check=True,
    )
    print(f"wrote {output}")


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    for name in (
        "init-project",
        "prepare-assets",
        "prepare-videos",
        "generate-assets",
        "generate-videos",
        "check",
        "clear-errors",
        "stitch",
    ):
        p = sub.add_parser(name)
        p.add_argument("project", type=Path)
        if name == "prepare-videos":
            p.add_argument("--resolution", choices=["480p", "720p", "1080p", "4k"])
        if name in ("generate-assets", "generate-videos"):
            p.add_argument("--dry-run", action="store_true")
            p.add_argument("--download", action="store_true")
            p.add_argument("--force", action="store_true")
            p.add_argument("--concurrency", type=int)
        if name == "check":
            p.add_argument("--strict", action="store_true")
        if name == "stitch":
            p.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.command == "init-project":
        init_project(args)
    elif args.command == "prepare-assets":
        prepare_assets(args)
    elif args.command == "prepare-videos":
        prepare_videos(args)
    elif args.command == "generate-assets":
        run_batch(args, "asset")
    elif args.command == "generate-videos":
        run_batch(args, "video")
    elif args.command == "check":
        check_project(args)
    elif args.command == "clear-errors":
        clear_errors(args)
    elif args.command == "stitch":
        stitch_videos(args)


if __name__ == "__main__":
    main()
