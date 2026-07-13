"""Build and verify portable source release archives."""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import Iterator


REQUIRED_FILES = (
    "app.py",
    "open_app.cmd",
    "README.md",
    "ui/index.html",
    "scripts/local_server.py",
    "scripts/project_runtime.py",
    "scripts/video_pipeline.py",
)

ROOT_FILES = (
    "app.py",
    "open_app.cmd",
    "open_control_panel.cmd",
    "README.md",
    ".mcp.json",
)

ALLOWED_EXACT_MEMBERS = set(ROOT_FILES) | {
    "config/app_config.json",
    "ui/index.html",
}

ALLOWED_TREE_SUFFIXES = {
    ".codex-plugin": {".json", ".md"},
    "integrations": {".json", ".md", ".py"},
    "scripts": {".ps1", ".py"},
    "skills": {".json", ".md", ".py", ".txt", ".yaml", ".yml"},
    "templates": {".example", ".json", ".md", ".txt"},
}

EXCLUDED_PARTS = {
    ".git",
    ".superpowers",
    "__pycache__",
    ".pytest_cache",
    "dist",
}

EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".log"}
DRIVE_PATH = re.compile(r"^[A-Za-z]:")


def _is_allowed_member(name: str) -> bool:
    path = PurePosixPath(name)
    if any(part in EXCLUDED_PARTS for part in path.parts):
        return False
    if path.suffix.lower() in EXCLUDED_SUFFIXES:
        return False
    if path.name == ".env" or path.name.startswith(".env."):
        return False
    if name in ALLOWED_EXACT_MEMBERS:
        return True
    return (
        len(path.parts) > 1
        and path.parts[0] in ALLOWED_TREE_SUFFIXES
        and path.suffix.lower() in ALLOWED_TREE_SUFFIXES[path.parts[0]]
    )


def release_files(root: Path) -> Iterator[Path]:
    """Yield sorted files from the explicit release-source allowlist."""
    root = Path(root)
    candidates = [root / name for name in ROOT_FILES]
    candidates.extend(root / name for name in ("config/app_config.json", "ui/index.html"))
    for directory_name in ALLOWED_TREE_SUFFIXES:
        directory = root / directory_name
        if directory.is_dir():
            candidates.extend(path for path in directory.rglob("*") if path.is_file())

    files = {
        path
        for path in candidates
        if path.is_file() and _is_allowed_member(path.relative_to(root).as_posix())
    }
    yield from sorted(files, key=lambda path: path.relative_to(root).as_posix())


def _validate_member(name: str) -> None:
    if (
        not name
        or name.startswith(("/", "\\"))
        or "\\" in name
        or DRIVE_PATH.match(name)
        or ".." in name.split("/")
    ):
        raise ValueError(f"unsafe archive member: {name}")


def _required_missing(names: set[str]) -> list[str]:
    return sorted(set(REQUIRED_FILES) - names)


def build_archive(root: Path, destination: Path, version: str) -> Path:
    """Build a compressed release archive and verify the result."""
    root = Path(root).resolve()
    destination = Path(destination).resolve()
    if not isinstance(version, str) or not version.strip():
        raise ValueError("version must not be empty")

    files = [
        path
        for path in release_files(root)
        if path.resolve() != destination
    ]
    names = {path.relative_to(root).as_posix() for path in files}
    missing = _required_missing(names)
    if missing:
        raise ValueError(f"source missing required files: {', '.join(missing)}")

    metadata = json.dumps(
        {"name": "2-video", "version": version.strip()},
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    members = [(path.relative_to(root).as_posix(), path) for path in files]
    members.append(("RELEASE.json", metadata))
    members.sort(key=lambda item: item[0])

    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(
        destination,
        "w",
        compression=zipfile.ZIP_DEFLATED,
        compresslevel=9,
    ) as archive:
        for name, source in members:
            _validate_member(name)
            if isinstance(source, Path):
                archive.write(source, name)
            else:
                archive.writestr(name, source)

    report = verify_archive(destination)
    if report["version"] != version.strip():
        raise ValueError(
            f"release version mismatch: expected {version.strip()}, got {report['version']}"
        )
    return destination


def verify_archive(path: Path) -> dict[str, object]:
    """Validate an archive and return its release report."""
    path = Path(path).resolve()
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        duplicates = sorted(name for name, count in Counter(names).items() if count > 1)
        if duplicates:
            raise ValueError(f"duplicate archive member: {', '.join(duplicates)}")
        for name in names:
            _validate_member(name)
        unexpected = sorted(
            name
            for name in names
            if name != "RELEASE.json" and not _is_allowed_member(name)
        )
        if unexpected:
            raise ValueError(f"unexpected archive member: {', '.join(unexpected)}")

        name_set = set(names)
        if "RELEASE.json" not in name_set:
            raise ValueError("archive missing RELEASE.json")
        missing = _required_missing(name_set)
        if missing:
            raise ValueError(f"archive missing required files: {', '.join(missing)}")

        try:
            metadata = json.loads(archive.read("RELEASE.json"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValueError("malformed RELEASE.json") from exc

    if not isinstance(metadata, dict):
        raise ValueError("malformed RELEASE.json")
    if metadata.get("name") != "2-video":
        raise ValueError("invalid RELEASE.json identity")
    version = metadata.get("version")
    if not isinstance(version, str) or not version.strip():
        raise ValueError("RELEASE.json version must not be empty")

    return {"version": version, "file_count": len(names), "path": str(path)}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", help="release version to package")
    parser.add_argument("--root", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--output", type=Path, help="archive destination")
    parser.add_argument("--verify-only", type=Path, metavar="ARCHIVE")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if args.verify_only:
            report = verify_archive(args.verify_only)
        else:
            if not args.version:
                parser.error("--version is required unless --verify-only is used")
            root = (args.root or Path(__file__).resolve().parents[1]).resolve()
            output = args.output or root / "dist" / f"2-video-v{args.version}.zip"
            report = verify_archive(build_archive(root, output, args.version))
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        parser.exit(1, f"error: {exc}\n")

    print(json.dumps(report, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
