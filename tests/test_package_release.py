import json
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path, PurePosixPath
from unittest import mock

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
