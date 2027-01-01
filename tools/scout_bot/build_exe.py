"""Build tools/scout_bot/dist/ScoutBot.exe (one file, windowed, asks for administrator rights).

Run with any Python 3 that has tkinter:

    python tools/scout_bot/build_exe.py

The script makes a small build environment in %TEMP%/gem_scout_build/venv with
PyInstaller and Pillow, then writes tools/scout_bot/dist/ScoutBot.exe. It does
not touch the project .venv and it does not touch GEM Index.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS_DIR = HERE.parent
ROOT = TOOLS_DIR.parent
BUILD_DIR = Path(tempfile.gettempdir()) / "gem_scout_build"
VENV_DIR = BUILD_DIR / "venv"
DIST_DIR = HERE / "dist"
EXE_NAME = "ScoutBot"
PYINSTALLER_VERSION = "6.22.3"
PILLOW_VERSION = "13.0.0"


def run(cmd, **kwargs):
    print(">", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kwargs)


def venv_python() -> Path:
    return VENV_DIR / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def main() -> int:
    if os.name != "nt":
        print("error: the exe build runs on Windows only")
        return 2
    if not venv_python().exists():
        BUILD_DIR.mkdir(parents=True, exist_ok=True)
        run([sys.executable, "-m", "venv", VENV_DIR])
    python = venv_python()
    run(
        [
            python,
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "-q",
            f"pyinstaller=={PYINSTALLER_VERSION}",
            f"pillow=={PILLOW_VERSION}",
        ]
    )
    work = BUILD_DIR / "work"
    spec = BUILD_DIR / "spec"
    shutil.rmtree(work, ignore_errors=True)
    shutil.rmtree(spec, ignore_errors=True)
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    data = os.pathsep.join([str(HERE / "templates"), "scout_bot/templates"])
    run(
        [
            python,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--onefile",
            "--windowed",
            "--uac-admin",
            "--name",
            EXE_NAME,
            "--paths",
            TOOLS_DIR,
            "--add-data",
            data,
            "--distpath",
            DIST_DIR,
            "--workpath",
            work,
            "--specpath",
            spec,
            HERE / "gui.py",
        ],
        cwd=ROOT,
    )
    exe = DIST_DIR / f"{EXE_NAME}.exe"
    if not exe.exists():
        print("error: the exe was not created")
        return 1
    print(f"built {exe} ({exe.stat().st_size / (1024 * 1024):.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
