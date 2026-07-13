"""Build and verify portable source release archives."""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
import tempfile
import unicodedata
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
VERSION_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
WINDOWS_FORBIDDEN_CHARACTERS = set('<>"|?*')
WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{number}" for number in range(1, 10)),
    *(f"LPT{number}" for number in range(1, 10)),
}

FIXED_ZIP_DATETIME = (1980, 1, 1, 0, 0, 0)
MAX_MEMBER_COUNT = 2048
MAX_MEMBER_SIZE = 256 * 1024 * 1024
MAX_TOTAL_SIZE = 1024 * 1024 * 1024
MAX_RELEASE_SIZE = 64 * 1024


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
    root = Path(root).absolute()
    resolved_root = root.resolve()
    candidates = [root / name for name in ROOT_FILES]
    candidates.extend(root / name for name in ("config/app_config.json", "ui/index.html"))
    for directory_name in ALLOWED_TREE_SUFFIXES:
        directory = root / directory_name
        if directory.is_symlink():
            raise ValueError(f"symlink source path: {directory}")
        if directory.is_dir():
            for path in directory.rglob("*"):
                if path.is_symlink():
                    raise ValueError(f"symlink source path: {path}")
                if path.is_file():
                    candidates.append(path)

    files = set()
    for path in candidates:
        if path.is_symlink():
            raise ValueError(f"symlink source path: {path}")
        if not path.is_file():
            continue
        resolved = path.resolve(strict=True)
        try:
            resolved.relative_to(resolved_root)
        except ValueError as exc:
            raise ValueError(f"source path escapes root: {path}") from exc
        if _is_allowed_member(path.relative_to(root).as_posix()):
            files.add(path)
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

    components = name.split("/")
    if any(
        component in {"", "."}
        or component.endswith((".", " "))
        or ":" in component
        or any(character in WINDOWS_FORBIDDEN_CHARACTERS for character in component)
        or any(ord(character) < 32 for character in component)
        or component.split(".", 1)[0].upper() in WINDOWS_RESERVED_NAMES
        for component in components
    ):
        raise ValueError(f"non-portable archive member: {name}")


def _validate_version(version: object) -> str:
    if not isinstance(version, str) or VERSION_TOKEN.fullmatch(version) is None:
        raise ValueError("invalid release version")
    return version


def _validate_zip_info(info: zipfile.ZipInfo) -> None:
    if info.is_dir() or info.external_attr & 0x10:
        raise ValueError(f"non-regular archive member: {info.filename}")
    if info.create_system == 3:
        file_type = stat.S_IFMT(info.external_attr >> 16)
        if file_type not in {0, stat.S_IFREG}:
            raise ValueError(f"non-regular archive member: {info.filename}")


def _zip_info(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, FIXED_ZIP_DATETIME)
    info.create_system = 3
    info.external_attr = (stat.S_IFREG | 0o644) << 16
    info.compress_type = zipfile.ZIP_DEFLATED
    return info


def _required_missing(names: set[str]) -> list[str]:
    return sorted(set(REQUIRED_FILES) - names)


def build_archive(root: Path, destination: Path, version: str) -> Path:
    """Build a compressed release archive and verify the result."""
    version = _validate_version(version)
    root = Path(root).resolve()
    destination = Path(destination).absolute()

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
        {"name": "2-video", "version": version},
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    members = [(path.relative_to(root).as_posix(), path) for path in files]
    members.append(("RELEASE.json", metadata))
    members.sort(key=lambda item: item[0])

    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.",
        suffix=".tmp",
        dir=destination.parent,
    )
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        with zipfile.ZipFile(
            temporary,
            "w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=9,
        ) as archive:
            for name, source in members:
                _validate_member(name)
                data = source.read_bytes() if isinstance(source, Path) else source
                archive.writestr(_zip_info(name), data, compresslevel=9)

        report = verify_archive(temporary)
        if report["version"] != version:
            raise ValueError(
                f"release version mismatch: expected {version}, got {report['version']}"
            )
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination


def verify_archive(path: Path) -> dict[str, object]:
    """Validate an archive and return its release report."""
    path = Path(path).resolve()
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        names = [info.filename for info in infos]
        duplicates = sorted(name for name, count in Counter(names).items() if count > 1)
        if duplicates:
            raise ValueError(f"duplicate archive member: {', '.join(duplicates)}")
        if len(infos) > MAX_MEMBER_COUNT:
            raise ValueError("too many archive members")

        canonical_names = {}
        total_size = 0
        for info in infos:
            _validate_zip_info(info)
            _validate_member(info.filename)
            canonical = unicodedata.normalize("NFC", info.filename).casefold()
            previous = canonical_names.get(canonical)
            if previous is not None:
                raise ValueError(
                    f"archive member collision: {previous}, {info.filename}"
                )
            canonical_names[canonical] = info.filename
            if info.file_size > MAX_MEMBER_SIZE:
                raise ValueError(f"archive member too large: {info.filename}")
            total_size += info.file_size
            if total_size > MAX_TOTAL_SIZE:
                raise ValueError("archive total size too large")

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

        release_info = archive.getinfo("RELEASE.json")
        if release_info.file_size > MAX_RELEASE_SIZE:
            raise ValueError("RELEASE.json too large")

        try:
            metadata = json.loads(archive.read("RELEASE.json"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValueError("malformed RELEASE.json") from exc

    if not isinstance(metadata, dict):
        raise ValueError("malformed RELEASE.json")
    if metadata.get("name") != "2-video":
        raise ValueError("invalid RELEASE.json identity")
    version = _validate_version(metadata.get("version"))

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
    if args.verify_only:
        conflicts = [
            option
            for option, value in (
                ("--version", args.version),
                ("--output", args.output),
                ("--root", args.root),
            )
            if value is not None
        ]
        if conflicts:
            parser.error(f"{', '.join(conflicts)} not allowed with --verify-only")
    try:
        if args.verify_only:
            report = verify_archive(args.verify_only)
        else:
            if args.version is None:
                parser.error("--version is required unless --verify-only is used")
            version = _validate_version(args.version)
            root = (args.root or Path(__file__).resolve().parents[1]).resolve()
            output = args.output or root / "dist" / f"2-video-v{version}.zip"
            report = verify_archive(build_archive(root, output, version))
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        parser.exit(1, f"error: {exc}\n")

    print(json.dumps(report, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
