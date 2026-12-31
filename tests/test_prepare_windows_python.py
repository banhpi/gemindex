#!/usr/bin/env python3
"""Tests for tools/prepare_windows_python.py (bundled Windows Python runtime)."""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import stat
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools" / "prepare_windows_python.py"
spec = importlib.util.spec_from_file_location("prepare_windows_python", SCRIPT)
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)


class PinnedRuntimeTests(unittest.TestCase):
    def test_pinned_release_url_and_hash(self):
        self.assertEqual(prepare.RUNTIME_RELEASE, "20261215")
        self.assertEqual(
            prepare.RUNTIME_ASSET,
            "cpython-3.12.16+20261215-x86_64-pc-windows-msvc-install_only_stripped.tar.gz",
        )
        self.assertIn("/download/20261215/", prepare.RUNTIME_URL)
        self.assertIn("cpython-3.12.16%2B20261215-x86_64-pc-windows-msvc-install_only_stripped.tar.gz", prepare.RUNTIME_URL)
        self.assertEqual(len(prepare.RUNTIME_SHA256), 64)
        int(prepare.RUNTIME_SHA256, 16)

    def test_verify_lock_requires_matching_direct_pins(self):
        locked = prepare.verify_lock()
        self.assertEqual(locked["fastapi"], "0.163.2")
        self.assertEqual(locked["uvicorn"], "0.54.0")
        self.assertEqual(locked["python-multipart"], "0.0.34")
        self.assertIn("pydantic-core", locked)
        with tempfile.TemporaryDirectory() as td:
            requirements = Path(td) / "requirements.txt"
            requirements.write_bytes(b"fastapi==9.9.9\nuvicorn[standard]==0.54.0\n")
            with self.assertRaises(RuntimeError) as caught:
                prepare.verify_lock(requirements, prepare.LOCK_FILE)
            self.assertIn("fastapi==9.9.9", str(caught.exception))
            requirements.write_bytes(b"fastapi==0.163.2\nuvicorn[standard]==0.54.0\nnewpkg==1.0.0\n")
            with self.assertRaises(RuntimeError) as caught:
                prepare.verify_lock(requirements, prepare.LOCK_FILE)
            self.assertIn("newpkg==1.0.0", str(caught.exception))

    def test_requirements_hash_tracks_file_content(self):
        with tempfile.TemporaryDirectory() as td:
            requirements = Path(td) / "requirements.txt"
            requirements.write_bytes(b"fastapi==1\n")
            self.assertEqual(
                prepare.requirements_sha256(requirements),
                hashlib.sha256(b"fastapi==1\n").hexdigest(),
            )
            self.assertNotEqual(prepare.requirements_sha256(requirements), prepare.requirements_sha256())


class RuntimeCheckTests(unittest.TestCase):
    def test_missing_or_stale_stamp_is_not_current(self):
        with tempfile.TemporaryDirectory() as td:
            runtime = Path(td)
            self.assertFalse(prepare.runtime_is_current(runtime))
            (runtime / prepare.STAMP_NAME).write_text(
                json.dumps(
                    {
                        "release": prepare.RUNTIME_RELEASE,
                        "archive_sha256": "0" * 64,
                        "requirements_sha256": prepare.requirements_sha256(),
                    }
                ),
                encoding="utf-8",
            )
            self.assertFalse(prepare.runtime_is_current(runtime))
            (runtime / "python.exe").write_bytes(b"")
            self.assertFalse(prepare.runtime_is_current(runtime))

    def test_remove_tree_clears_read_only_files(self):
        with tempfile.TemporaryDirectory() as td:
            runtime = Path(td) / "runtime"
            target = runtime / "Lib" / "readonly.txt"
            target.parent.mkdir(parents=True)
            target.write_text("x", encoding="utf-8")
            os.chmod(target, stat.S_IREAD)
            prepare.remove_tree(runtime)
            self.assertFalse(runtime.exists())
            prepare.remove_tree(runtime)

    def test_trim_runtime_removes_unused_parts_and_keeps_server_files(self):
        with tempfile.TemporaryDirectory() as td:
            runtime = Path(td)
            for rel in (
                "tcl",
                "include",
                "Scripts",
                "Lib/tkinter",
                "Lib/site-packages/pip",
                "Lib/site-packages/pip-26.3.1.dist-info",
            ):
                target = runtime / rel
                target.mkdir(parents=True, exist_ok=True)
                (target / "x.txt").write_text("x", encoding="utf-8")
            for rel in (
                "python.exe",
                "DLLs/tcl86t.dll",
                "Lib/site-packages/fastapi/__init__.py",
            ):
                target = runtime / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("keep", encoding="utf-8")

            prepare.trim_runtime(runtime)

            self.assertFalse((runtime / "tcl").exists())
            self.assertFalse((runtime / "include").exists())
            self.assertFalse((runtime / "Scripts").exists())
            self.assertFalse((runtime / "Lib" / "tkinter").exists())
            self.assertFalse((runtime / "Lib" / "site-packages" / "pip").exists())
            self.assertFalse(any(p.name.startswith("pip-") for p in (runtime / "Lib" / "site-packages").iterdir()))
            self.assertFalse((runtime / "DLLs" / "tcl86t.dll").exists())
            self.assertTrue((runtime / "python.exe").is_file())
            self.assertTrue((runtime / "Lib" / "site-packages" / "fastapi" / "__init__.py").is_file())


class ArchiveTests(unittest.TestCase):
    @staticmethod
    def make_archive(path: Path, files: dict) -> Path:
        with tarfile.open(path, "w:gz") as tar:
            for name, text in files.items():
                raw = text.encode("utf-8")
                info = tarfile.TarInfo(name)
                info.size = len(raw)
                tar.addfile(info, io.BytesIO(raw))
        return path

    def test_extract_finds_python_exe_in_top_folder(self):
        with tempfile.TemporaryDirectory() as td:
            archive = self.make_archive(
                Path(td) / "runtime.tar.gz",
                {"python/python.exe": "x", "python/Lib/os.py": "x"},
            )
            root = prepare.extract_archive(archive, Path(td) / "out")
            self.assertEqual(root, Path(td) / "out" / "python")
            self.assertTrue((root / "python.exe").is_file())
            self.assertTrue((root / "Lib" / "os.py").is_file())

    def test_extract_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as td:
            archive = self.make_archive(Path(td) / "bad.tar.gz", {"../escape.txt": "x"})
            with self.assertRaises(RuntimeError):
                prepare.extract_archive(archive, Path(td) / "out")
            self.assertFalse((Path(td) / "escape.txt").exists())

    def test_extract_requires_python_exe(self):
        with tempfile.TemporaryDirectory() as td:
            archive = self.make_archive(Path(td) / "empty.tar.gz", {"python/README.txt": "x"})
            with self.assertRaises(RuntimeError):
                prepare.extract_archive(archive, Path(td) / "out")


if __name__ == "__main__":
    unittest.main()
