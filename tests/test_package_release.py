import contextlib
import io
import json
import os
import stat
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path, PurePosixPath
from unittest import mock

from scripts import package_release
from scripts.package_release import build_archive, release_files, verify_archive


REQUIRED_RUNTIME_FILES = (
    "app.py",
    "open_app.cmd",
    "README.md",
    "ui/index.html",
    "scripts/local_server.py",
    "scripts/project_runtime.py",
    "scripts/video_pipeline.py",
)


class PackageReleaseTests(unittest.TestCase):
    def write_files(self, root, names, contents="fixture"):
        for name in names:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(contents, encoding="utf-8")

    def write_valid_archive(self, archive, extra_members=(), metadata=None):
        release = metadata if metadata is not None else {"name": "2-video", "version": "0.1.0"}
        with zipfile.ZipFile(archive, "w") as handle:
            for name in REQUIRED_RUNTIME_FILES:
                handle.writestr(name, "fixture")
            for name in extra_members:
                handle.writestr(name, "unexpected")
            handle.writestr("RELEASE.json", json.dumps(release))

    def write_archive_with_info(self, archive, overrides=None, extra_infos=()):
        overrides = overrides or {}
        with zipfile.ZipFile(archive, "w") as handle:
            for name in REQUIRED_RUNTIME_FILES:
                handle.writestr(overrides.get(name, name), "fixture")
            for info in extra_infos:
                handle.writestr(info, "unexpected")
            handle.writestr(
                "RELEASE.json",
                json.dumps({"name": "2-video", "version": "0.1.0"}),
            )

    def unix_info(self, name, file_type):
        info = zipfile.ZipInfo(name)
        info.create_system = 3
        info.external_attr = (file_type | 0o644) << 16
        return info

    def test_release_files_include_runtime_and_exclude_local_data(self):
        excluded = (
            ".env",
            "config/runtime_state.json",
            "config/runtime_errors.jsonl",
            "projects/private/output/video.mp4",
            "projects/another-project/storyboard.json",
            "__pycache__/app.pyc",
            "scripts/nested/__pycache__/helper.pyc",
            "tests/__pycache__/test_package_release.pyc",
            ".superpowers/temp.html",
            ".superpowers/plans/draft.md",
            "dist/old.zip",
            "dist/nightly/release.zip",
            ".pytest_cache/v/cache/nodeids",
            ".pytest_cache/unrelated/state.json",
            "ui/ui-smoke.png",
            "ui/generated-preview.webp",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_files(root, REQUIRED_RUNTIME_FILES)
            self.write_files(root, excluded, contents="local data")

            files = {path.relative_to(root).as_posix() for path in release_files(root)}

        missing_runtime = set(REQUIRED_RUNTIME_FILES) - files
        leaked_fixtures = set(excluded) & files
        self.assertSetEqual(missing_runtime, set(), "release omitted required runtime files")
        self.assertSetEqual(leaked_fixtures, set(), "release included forbidden fixture files")

        for prefix in ("projects/", "dist/", ".superpowers/", ".pytest_cache/"):
            leaked = {name for name in files if name.startswith(prefix)}
            self.assertSetEqual(leaked, set(), f"release included forbidden {prefix} descendants")

        forbidden_components = {"__pycache__"}
        leaked = {
            name
            for name in files
            if forbidden_components.intersection(PurePosixPath(name).parts)
        }
        self.assertSetEqual(leaked, set(), "release included files from __pycache__ directories")

        runtime_state_files = {
            "config/runtime_state.json",
            "config/runtime_errors.jsonl",
        }
        self.assertSetEqual(
            files & runtime_state_files,
            set(),
            "release included generated config runtime state",
        )

    def test_build_and_verify_complete_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            self.write_files(root, REQUIRED_RUNTIME_FILES)

            archive = build_archive(root, Path(tmp) / "2-video-v0.1.0.zip", "0.1.0")
            report = verify_archive(archive)
            with zipfile.ZipFile(archive) as handle:
                names = handle.namelist()

        expected_members = set(REQUIRED_RUNTIME_FILES) | {"RELEASE.json"}
        self.assertEqual(report["version"], "0.1.0")
        self.assertSetEqual(set(names), expected_members, "archive member set does not match runtime policy")
        self.assertEqual(report["file_count"], len(expected_members))

    def test_release_files_rejects_file_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            target = Path(tmp) / "outside.py"
            target.write_text("outside", encoding="utf-8")
            link = root / "scripts" / "linked.py"
            link.parent.mkdir(parents=True)
            try:
                link.symlink_to(target)
            except OSError as exc:
                self.skipTest(f"file symlinks unavailable: {exc}")

            with self.assertRaisesRegex(ValueError, "symlink source path"):
                list(release_files(root))

    def test_release_files_rejects_directory_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            target = Path(tmp) / "outside"
            target.mkdir()
            (target / "module.py").write_text("outside", encoding="utf-8")
            link = root / "integrations"
            root.mkdir()
            try:
                link.symlink_to(target, target_is_directory=True)
            except OSError as exc:
                self.skipTest(f"directory symlinks unavailable: {exc}")

            with self.assertRaisesRegex(ValueError, "symlink source path"):
                list(release_files(root))

    def test_verify_rejects_unsafe_members(self):
        unsafe_members = (
            "../secret.txt",
            "dir/../secret.txt",
            "dir/subdir/../../secret.txt",
            r"..\secret.txt",
            r"dir\..\secret.txt",
            "C:/secret.txt",
            "C:secret.txt",
            r"C:\secret.txt",
            "/rooted.txt",
            r"\\server\share\secret.txt",
            "//server/share/secret.txt",
        )
        with tempfile.TemporaryDirectory() as tmp:
            for index, member in enumerate(unsafe_members):
                with self.subTest(member=member):
                    archive = Path(tmp) / f"unsafe-{index}.zip"
                    with zipfile.ZipFile(archive, "w") as handle:
                        handle.writestr(member, "secret")

                    with self.assertRaisesRegex(ValueError, "unsafe archive member"):
                        verify_archive(archive)

    def test_verify_rejects_duplicate_archive_member(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "duplicate.zip"
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                with zipfile.ZipFile(archive, "w") as handle:
                    handle.writestr("RELEASE.json", json.dumps({"version": "0.1.0"}))
                    handle.writestr("RELEASE.json", json.dumps({"version": "0.1.0"}))

            with self.assertRaisesRegex(ValueError, "duplicate archive member"):
                verify_archive(archive)

    def test_verify_rejects_non_regular_zip_entries(self):
        invalid_entries = (
            ("directory", None, zipfile.ZipInfo("scripts/")),
            ("symlink", "app.py", self.unix_info("app.py", stat.S_IFLNK)),
            ("fifo", "app.py", self.unix_info("app.py", stat.S_IFIFO)),
        )
        invalid_entries[0][2].external_attr = 0x10
        with tempfile.TemporaryDirectory() as tmp:
            for index, (kind, required_name, info) in enumerate(invalid_entries):
                with self.subTest(kind=kind):
                    archive = Path(tmp) / f"non-regular-{index}.zip"
                    overrides = {required_name: info} if required_name else None
                    extras = (info,) if required_name is None else ()
                    self.write_archive_with_info(archive, overrides, extras)

                    with self.assertRaisesRegex(ValueError, "non-regular archive member"):
                        verify_archive(archive)

    def test_verify_rejects_casefold_member_collisions(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "casefold.zip"
            self.write_valid_archive(archive, ("scripts/a.py", "scripts/A.py"))

            with self.assertRaisesRegex(ValueError, "archive member collision"):
                verify_archive(archive)

    def test_verify_rejects_non_portable_member_components(self):
        invalid_members = (
            "scripts/./a.py",
            "scripts//a.py",
            "scripts/name./a.py",
            "scripts/name /a.py",
            "scripts/CON.py",
            "scripts/NUL.py",
            "scripts/com1.py",
            "scripts/a.py:stream",
            "scripts/a<.py",
            "scripts/a>.py",
            'scripts/a".py',
            "scripts/a|.py",
            "scripts/a?.py",
            "scripts/a*.py",
            "scripts/a\x01.py",
            "scripts/a\x1f.py",
        )
        with tempfile.TemporaryDirectory() as tmp:
            for index, member in enumerate(invalid_members):
                with self.subTest(member=member):
                    archive = Path(tmp) / f"non-portable-{index}.zip"
                    self.write_valid_archive(archive, (member,))

                    with self.assertRaisesRegex(ValueError, "non-portable archive member"):
                        verify_archive(archive)

    def test_member_validation_rejects_nul_character(self):
        with self.assertRaisesRegex(ValueError, "non-portable archive member"):
            package_release._validate_member("scripts/a\x00.py")

    def test_verify_rejects_unexpected_archive_members(self):
        unexpected_members = (
            "projects/private/storyboard.json",
            "tests/test_release.py",
            "config/secrets.json",
            "ui/generated-smoke.png",
            "scripts/runtime_errors.jsonl",
        )
        with tempfile.TemporaryDirectory() as tmp:
            for index, member in enumerate(unexpected_members):
                with self.subTest(member=member):
                    archive = Path(tmp) / f"unexpected-{index}.zip"
                    self.write_valid_archive(archive, (member,))

                    with self.assertRaisesRegex(ValueError, "unexpected archive member"):
                        verify_archive(archive)

    def test_verify_rejects_wrong_or_missing_release_name(self):
        invalid_metadata = (
            {"name": "another-app", "version": "0.1.0"},
            {"version": "0.1.0"},
        )
        with tempfile.TemporaryDirectory() as tmp:
            for index, metadata in enumerate(invalid_metadata):
                with self.subTest(metadata=metadata):
                    archive = Path(tmp) / f"identity-{index}.zip"
                    self.write_valid_archive(archive, metadata=metadata)

                    with self.assertRaisesRegex(ValueError, "invalid RELEASE.json identity"):
                        verify_archive(archive)

    def test_build_rejects_verified_version_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            self.write_files(root, REQUIRED_RUNTIME_FILES)

            with mock.patch(
                "scripts.package_release.verify_archive",
                return_value={"version": "9.9.9"},
            ):
                with self.assertRaisesRegex(ValueError, "release version mismatch"):
                    build_archive(root, Path(tmp) / "release.zip", "0.1.0")

    def test_build_rejects_non_portable_versions_before_writing(self):
        invalid_versions = (
            "../../escaped",
            "path/version",
            r"path\version",
            ".hidden",
            "",
            " ",
            "bad\x01version",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            self.write_files(root, REQUIRED_RUNTIME_FILES)
            for index, version in enumerate(invalid_versions):
                with self.subTest(version=repr(version)):
                    destination = Path(tmp) / f"invalid-{index}.zip"
                    with self.assertRaisesRegex(ValueError, "invalid release version"):
                        build_archive(root, destination, version)
                    self.assertFalse(destination.exists())
                    self.assertEqual(list(destination.parent.glob(f".{destination.name}.*.tmp")), [])

    def test_build_accepts_portable_versions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            self.write_files(root, REQUIRED_RUNTIME_FILES)
            for version in ("0.1.0", "v1_rc-1"):
                with self.subTest(version=version):
                    archive = build_archive(root, Path(tmp) / f"{version}.zip", version)
                    self.assertEqual(verify_archive(archive)["version"], version)

    def test_verify_rejects_non_portable_metadata_versions(self):
        invalid_versions = ("../../escaped", "path/version", r"path\version", ".hidden", "", " ", "bad\x1f")
        with tempfile.TemporaryDirectory() as tmp:
            for index, version in enumerate(invalid_versions):
                with self.subTest(version=repr(version)):
                    archive = Path(tmp) / f"metadata-version-{index}.zip"
                    self.write_valid_archive(
                        archive,
                        metadata={"name": "2-video", "version": version},
                    )

                    with self.assertRaisesRegex(ValueError, "invalid release version"):
                        verify_archive(archive)

    def test_build_preserves_destination_and_removes_temp_on_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            destination = Path(tmp) / "release.zip"
            original = b"existing valid archive bytes"
            self.write_files(root, REQUIRED_RUNTIME_FILES)
            destination.write_bytes(original)

            with mock.patch.object(Path, "read_bytes", side_effect=OSError("simulated read failure")):
                with self.assertRaisesRegex(OSError, "simulated read failure"):
                    build_archive(root, destination, "0.1.0")

            self.assertEqual(destination.read_bytes(), original)
            self.assertEqual(list(destination.parent.glob(f".{destination.name}.*.tmp")), [])

    def test_build_is_byte_deterministic_across_source_mtime_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            first = Path(tmp) / "first.zip"
            second = Path(tmp) / "second.zip"
            self.write_files(root, REQUIRED_RUNTIME_FILES)

            build_archive(root, first, "0.1.0")
            for path in root.rglob("*"):
                if path.is_file():
                    os.utime(path, (2_000_000_000, 2_000_000_000))
            build_archive(root, second, "0.1.0")

            self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_verify_enforces_archive_resource_limits(self):
        cases = (
            ("member count", "MAX_MEMBER_COUNT", 8, ("scripts/a.py",), "too many archive members"),
            ("member size", "MAX_MEMBER_SIZE", 64, (("scripts/a.py", b"x" * 65),), "archive member too large"),
            ("total size", "MAX_TOTAL_SIZE", 60, (("scripts/a.py", b"x" * 20),), "archive total size too large"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            for index, (kind, limit_name, limit, extras, message) in enumerate(cases):
                with self.subTest(kind=kind):
                    archive = Path(tmp) / f"limit-{index}.zip"
                    with zipfile.ZipFile(archive, "w") as handle:
                        for name in REQUIRED_RUNTIME_FILES:
                            handle.writestr(name, b"x")
                        for extra in extras:
                            if isinstance(extra, tuple):
                                handle.writestr(*extra)
                            else:
                                handle.writestr(extra, b"x")
                        handle.writestr(
                            "RELEASE.json",
                            json.dumps({"name": "2-video", "version": "0.1.0"}),
                        )

                    with mock.patch.object(package_release, limit_name, limit, create=True):
                        with self.assertRaisesRegex(ValueError, message):
                            verify_archive(archive)

    def test_verify_rejects_oversized_release_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "metadata-limit.zip"
            metadata = {"name": "2-video", "version": "0.1.0", "padding": "x" * 65536}
            self.write_valid_archive(archive, metadata=metadata)

            with self.assertRaisesRegex(ValueError, "RELEASE.json too large"):
                verify_archive(archive)

    def test_cli_rejects_verify_only_build_arguments(self):
        conflicts = (
            ("--version", "0.1.0"),
            ("--output", "output.zip"),
            ("--root", "repo"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "valid.zip"
            self.write_valid_archive(archive)
            for option in conflicts:
                with self.subTest(option=option[0]):
                    stderr = io.StringIO()
                    stdout = io.StringIO()
                    with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(stdout):
                        with self.assertRaises(SystemExit) as raised:
                            package_release.main(["--verify-only", str(archive), *option])

                    self.assertEqual(raised.exception.code, 2)
                    self.assertIn("not allowed with --verify-only", stderr.getvalue())

    def test_cli_rejects_non_portable_default_output_versions(self):
        invalid_versions = ("../../escaped", "path/version", r"path\version", ".hidden", "", " ", "bad\x01")
        with tempfile.TemporaryDirectory() as tmp:
            for index, version in enumerate(invalid_versions):
                with self.subTest(version=repr(version)):
                    root = Path(tmp) / f"repo-{index}"
                    self.write_files(root, REQUIRED_RUNTIME_FILES)
                    stderr = io.StringIO()
                    with contextlib.redirect_stderr(stderr):
                        with self.assertRaises(SystemExit) as raised:
                            package_release.main(["--root", str(root), "--version", version])

                    self.assertEqual(raised.exception.code, 1)
                    self.assertIn("invalid release version", stderr.getvalue())
                    self.assertFalse((root / "dist").exists())

    def test_cli_allows_explicit_output_with_portable_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            output = Path(tmp) / "custom" / "release.zip"
            self.write_files(root, REQUIRED_RUNTIME_FILES)
            stdout = io.StringIO()

            with contextlib.redirect_stdout(stdout):
                result = package_release.main(
                    ["--root", str(root), "--version", "v1_rc-1", "--output", str(output)]
                )

            self.assertEqual(result, 0)
            self.assertTrue(output.is_file())
            self.assertEqual(json.loads(stdout.getvalue())["version"], "v1_rc-1")

    def test_verify_rejects_missing_required_runtime_members(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "incomplete.zip"
            with zipfile.ZipFile(archive, "w") as handle:
                handle.writestr("RELEASE.json", json.dumps({"version": "0.1.0"}))

            with self.assertRaises(ValueError) as raised:
                verify_archive(archive)

        missing = ", ".join(sorted(REQUIRED_RUNTIME_FILES))
        self.assertEqual(str(raised.exception), f"archive missing required files: {missing}")

    def test_build_archive_uses_sorted_portable_member_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            self.write_files(root, reversed(REQUIRED_RUNTIME_FILES))

            archive = build_archive(root, Path(tmp) / "release.zip", "0.1.0")
            with zipfile.ZipFile(archive) as handle:
                names = handle.namelist()

        self.assertEqual(names, sorted(names))
        self.assertTrue(all("\\" not in name for name in names))
        self.assertTrue(all(not PurePosixPath(name).is_absolute() for name in names))


if __name__ == "__main__":
    unittest.main()
