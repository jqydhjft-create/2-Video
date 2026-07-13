import json
import tempfile
import unittest
import zipfile
from pathlib import Path, PurePosixPath

from scripts.package_release import build_archive, release_files, verify_archive


REQUIRED_RUNTIME_FILES = (
    "app.py",
    "open_app.cmd",
    "README.md",
    "ui/index.html",
    "scripts/local_server.py",
    "scripts/video_pipeline.py",
)


class PackageReleaseTests(unittest.TestCase):
    def write_files(self, root, names, contents="fixture"):
        for name in names:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(contents, encoding="utf-8")

    def test_release_files_include_runtime_and_exclude_local_data(self):
        excluded = (
            ".env",
            "config/runtime_state.json",
            "config/runtime_errors.jsonl",
            "projects/private/output/video.mp4",
            "__pycache__/app.pyc",
            ".superpowers/temp.html",
            "dist/old.zip",
            ".pytest_cache/v/cache/nodeids",
            "tests/__pycache__/test_package_release.pyc",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_files(root, REQUIRED_RUNTIME_FILES)
            self.write_files(root, excluded, contents="local data")

            files = {path.relative_to(root).as_posix() for path in release_files(root)}

        self.assertTrue(set(REQUIRED_RUNTIME_FILES).issubset(files))
        self.assertTrue(set(excluded).isdisjoint(files))

    def test_build_and_verify_complete_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            self.write_files(root, REQUIRED_RUNTIME_FILES)

            archive = build_archive(root, Path(tmp) / "2-video-v0.1.0.zip", "0.1.0")
            report = verify_archive(archive)
            with zipfile.ZipFile(archive) as handle:
                names = handle.namelist()

        self.assertEqual(report["version"], "0.1.0")
        self.assertEqual(report["file_count"], len(names))
        self.assertIn("RELEASE.json", names)

    def test_verify_rejects_traversal_member(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "unsafe.zip"
            with zipfile.ZipFile(archive, "w") as handle:
                handle.writestr("../secret.txt", "secret")

            with self.assertRaisesRegex(ValueError, "unsafe archive member"):
                verify_archive(archive)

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
