#!/usr/bin/env python3
"""Prepare the Python runtime that ships in the Windows installer.

The Windows app starts the local FastAPI backend (server.py) with its own
CPython runtime, so users do not need Python installed. This script:

1. Downloads the pinned python-build-standalone CPython 3.12.16 archive for
   Windows x64 (install_only_stripped).
2. Checks the archive SHA-256.
3. Extracts it to build/python-runtime.
4. Installs the pinned packages from tools/requirements_windows.txt (checked
   against requirements.txt) into that runtime.
5. Removes Tk/tcl, pip, headers and other build-only files the server never
   uses, to keep the installer smaller.
6. Checks the installed package versions and that fastapi, uvicorn and
   multipart import with the new runtime.

electron-builder copies build/python-runtime to resources/python in the
installed app (see package.json extraResources). npm run dist runs this script
before packaging. The folder is ignored by git.

Usage:
    python tools/prepare_windows_python.py [--force]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNTIME_DIR = ROOT / "build" / "python-runtime"
STAMP_NAME = "gem_python_runtime.json"
REQUIREMENTS_FILE = ROOT / "requirements.txt"
LOCK_FILE = ROOT / "tools" / "requirements_windows.txt"
RUNTIME_RELEASE = "20261215"
RUNTIME_ASSET = "cpython-3.12.16+20261215-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
RUNTIME_URL = (
    "https://github.com/astral-sh/python-build-standalone/releases/download/"
    f"{RUNTIME_RELEASE}/cpython-3.12.16%2B20261215-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
)
RUNTIME_SHA256 = "51ce1061f62891598a63d3adefd55d4e6381ac82f2d2dbc7fe352511789831da"
REQUIRED_IMPORTS = "import fastapi, uvicorn, multipart"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def requirements_sha256(requirements: Path = REQUIREMENTS_FILE) -> str:
    return sha256_file(requirements)


def runtime_python(runtime_dir: Path = RUNTIME_DIR) -> Path:
    return runtime_dir / "python.exe"


def parse_pins(path: Path) -> dict:
    pins = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        if "==" not in line:
            raise RuntimeError(f"Requirement must be pinned with ==: {line}")
        raw_name, version = line.split("==", 1)
        name = raw_name.split("[", 1)[0].strip().lower().replace("_", "-")
        pins[name] = version.strip()
    return pins


def verify_lock(requirements: Path = REQUIREMENTS_FILE, lock: Path = LOCK_FILE) -> dict:
    required = parse_pins(requirements)
    locked = parse_pins(lock)
    missing = [
        f"{name}=={version}"
        for name, version in required.items()
        if locked.get(name) != version
    ]
    if missing:
        raise RuntimeError(
            f"{lock.name} does not match {requirements.name}; update these pins: " + ", ".join(missing)
        )
    return locked


def runtime_env() -> dict:
    """Return an environment that ignores any Python or pip install on the host."""
    env = os.environ.copy()
    for key in ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PIP_REQUIRE_VIRTUALENV"):
        env.pop(key, None)
    env["PYTHONNOUSERSITE"] = "1"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    env["PIP_NO_INPUT"] = "1"
    return env


def read_stamp(runtime_dir: Path = RUNTIME_DIR) -> dict:
    try:
        return json.loads((runtime_dir / STAMP_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def runtime_imports_ok(python: Path) -> bool:
    if not python.is_file():
        return False
    try:
        result = subprocess.run(
            [str(python), "-c", REQUIRED_IMPORTS],
            cwd=str(python.parent),
            env=runtime_env(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def verify_installed_packages(python: Path, lock: Path = LOCK_FILE) -> None:
    code = (
        "import importlib.metadata as m, json; "
        "print(json.dumps({d.metadata['Name'].lower().replace('_', '-'): d.version "
        "for d in m.distributions()}))"
    )
    result = subprocess.run(
        [str(python), "-c", code],
        cwd=str(python.parent),
        env=runtime_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Cannot list bundled Python packages: {result.stderr.strip()}")
    installed = json.loads(result.stdout or "{}")
    wrong = [
        f"{name}=={version} (have {installed.get(name, 'missing')})"
        for name, version in parse_pins(lock).items()
        if installed.get(name) != version
    ]
    if wrong:
        raise RuntimeError(f"Bundled Python packages do not match {lock.name}: " + ", ".join(wrong))


def runtime_is_current(
    runtime_dir: Path = RUNTIME_DIR,
    requirements: Path = REQUIREMENTS_FILE,
    lock: Path = LOCK_FILE,
) -> bool:
    stamp = read_stamp(runtime_dir)
    return (
        stamp.get("release") == RUNTIME_RELEASE
        and stamp.get("archive_sha256") == RUNTIME_SHA256
        and stamp.get("requirements_sha256") == requirements_sha256(requirements)
        and stamp.get("lock_sha256") == sha256_file(lock)
        and runtime_imports_ok(runtime_python(runtime_dir))
    )


def download_archive(dest: Path, url: str = RUNTIME_URL, expected_sha256: str = RUNTIME_SHA256) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "GEM-Index-Windows-Build"})
    print(f"Downloading {RUNTIME_ASSET} ...")
    with urllib.request.urlopen(request, timeout=120) as response, dest.open("wb") as handle:
        shutil.copyfileobj(response, handle, length=1024 * 1024)
    actual = sha256_file(dest)
    if actual != expected_sha256:
        raise RuntimeError(
            f"Python runtime archive hash mismatch: expected {expected_sha256}, got {actual}"
        )


def extract_archive(archive: Path, dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    root = dest.resolve()
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar.getmembers():
            target = (dest / member.name).resolve()
            if target != root and root not in target.parents:
                raise RuntimeError(f"Unsafe path in Python runtime archive: {member.name}")
            if member.issym() or member.islnk():
                raise RuntimeError(f"Links are not allowed in the Python runtime archive: {member.name}")
        try:
            tar.extractall(dest, filter="data")
        except TypeError:
            # Python before 3.12 has no extraction filters; the archive hash is
            # checked before this call and each member path is checked above.
            tar.extractall(dest)
    if (dest / "python.exe").is_file():
        return dest
    for candidate in dest.iterdir():
        if candidate.is_dir() and (candidate / "python.exe").is_file():
            return candidate
    raise RuntimeError("Python runtime archive did not contain python.exe")


TRIM_PATHS = (
    "tcl",
    "include",
    "libs",
    "Scripts",
    "Lib/tkinter",
    "Lib/idlelib",
    "Lib/turtledemo",
    "Lib/ensurepip",
    "Lib/pydoc_data",
    "DLLs/tcl86t.dll",
    "DLLs/tk86t.dll",
    "DLLs/_tkinter.pyd",
    "DLLs/_testcapi.pyd",
)


def _remove_readonly(func, path, _exc_info):
    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    func(path)


def remove_tree(path: Path) -> None:
    """Remove a folder tree, retrying short Windows locks and read-only files."""
    if not path.exists():
        return
    last_error = None
    for attempt in range(5):
        try:
            shutil.rmtree(path, onerror=_remove_readonly)
            return
        except OSError as error:
            last_error = error
            time.sleep(0.5 * (attempt + 1))
    raise RuntimeError(
        f"Could not replace {path}: {last_error}. "
        "Close any app that uses the bundled Python runtime and run again."
    )


def trim_runtime(runtime_dir: Path) -> None:
    """Remove standalone Python parts that the backend server never uses."""
    targets = [runtime_dir / rel for rel in TRIM_PATHS]
    site_packages = runtime_dir / "Lib" / "site-packages"
    if site_packages.is_dir():
        targets += [p for p in site_packages.glob("pip*")]
    for target in targets:
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()


def build_runtime(
    force: bool = False,
    runtime_dir: Path = RUNTIME_DIR,
    requirements: Path = REQUIREMENTS_FILE,
    lock: Path = LOCK_FILE,
    log=print,
) -> bool:
    if os.name != "nt":
        raise RuntimeError(
            "Run this script on Windows: it prepares the python.exe runtime for the Windows installer."
        )
    verify_lock(requirements, lock)
    if not force and runtime_is_current(runtime_dir, requirements, lock):
        log(f"Bundled Python runtime is up to date: {runtime_dir}")
        return False

    build_dir = runtime_dir.parent
    build_dir.mkdir(parents=True, exist_ok=True)
    temp_root = Path(tempfile.mkdtemp(prefix=".python-runtime-", dir=build_dir))
    try:
        archive = temp_root / RUNTIME_ASSET
        download_archive(archive)
        extracted = extract_archive(archive, temp_root / "extract")
        python = runtime_python(extracted)

        log(f"Installing pinned packages from {lock.name} ...")
        install = subprocess.run(
            [
                str(python),
                "-m",
                "pip",
                "install",
                "--no-cache-dir",
                "--disable-pip-version-check",
                "--no-warn-script-location",
                "--only-binary=:all:",
                "--no-deps",
                "-r",
                str(lock),
            ],
            cwd=str(extracted),
            env=runtime_env(),
        )
        if install.returncode != 0:
            raise RuntimeError(f"pip install failed with exit code {install.returncode}")
        verify_installed_packages(python, lock)
        trim_runtime(extracted)
        if not runtime_imports_ok(python):
            raise RuntimeError("Bundled Python runtime cannot import fastapi, uvicorn and multipart")

        version_result = subprocess.run(
            [str(python), "--version"],
            cwd=str(extracted),
            env=runtime_env(),
            capture_output=True,
            text=True,
            check=False,
        )
        version = (version_result.stdout or version_result.stderr).strip()

        remove_tree(runtime_dir)
        shutil.move(str(extracted), str(runtime_dir))
        stamp = {
            "release": RUNTIME_RELEASE,
            "asset": RUNTIME_ASSET,
            "archive_sha256": RUNTIME_SHA256,
            "requirements_sha256": requirements_sha256(requirements),
            "lock_sha256": sha256_file(lock),
            "python_version": version,
        }
        (runtime_dir / STAMP_NAME).write_text(json.dumps(stamp, indent=2) + "\n", encoding="utf-8")
        log(f"Prepared bundled Python runtime: {runtime_dir}")
        return True
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Prepare the bundled Windows Python runtime.")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Rebuild the runtime even when it is already up to date.",
    )
    args = parser.parse_args(argv)
    try:
        build_runtime(force=args.force)
    except Exception as error:  # noqa: BLE001 - report build failures clearly
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
