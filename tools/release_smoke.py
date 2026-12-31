#!/usr/bin/env python3
"""Release smoke checks for the packaged Windows app and the Android APK.

Usage:
    python tools/release_smoke.py windows [--app-dir PATH] [--installer PATH]
    python tools/release_smoke.py android [--apk PATH]
    python tools/release_smoke.py android-device [--apk PATH] [--serial SERIAL]

Windows: inspects the installer payload and app files, starts the packaged app
with a PATH that has no Python install, and verifies the bundled backend path,
HTTP routes, saved collection state and app window title.
Android: checks the APK manifest values, signature, alignment, bundled web
assets, and runs the Android bridge flows (state, collection, update, Back)
with the bridge script extracted from the APK.
Android device: installs the APK on a connected device or emulator, checks the
real WebView page load, and checks the Back flows from a section and from Home.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"
OPENED_APP_ID = 4010610010
APP_PACKAGE = "com.ian.gemindex"
APP_COMPONENT = "com.ian.gemindex/.MainActivity"
APP_START_URL = "https://gemindex.local/index.html"
APP_LOG_TAG = "GemIndexWeb"

INSTALLER_PAYLOAD_REQUIRED = (
    "GemMiner Companion.exe",
    "resources/python/python.exe",
    "resources/python/Lib/site-packages/fastapi/__init__.py",
    "resources/python/Lib/site-packages/uvicorn/__init__.py",
    "resources/app/server.py",
    "resources/app/static/index.html",
    "resources/app/static/js/app.js",
)
INSTALLER_SOURCE_FILES = (
    ("resources/app/server.py", ROOT / "server.py"),
    ("resources/app/static/index.html", ROOT / "static" / "index.html"),
    ("resources/app/static/js/app.js", ROOT / "static" / "js" / "app.js"),
)

WINDOWS_ENV_KEEP = (
    "SYSTEMROOT",
    "WINDIR",
    "TEMP",
    "TMP",
    "USERPROFILE",
    "APPDATA",
    "LOCALAPPDATA",
    "HOMEDRIVE",
    "HOMEPATH",
    "PROGRAMDATA",
    "PROCESSOR_ARCHITECTURE",
    "OS",
    "COMSPEC",
    "NUMBER_OF_PROCESSORS",
)

WINDOWS_ROUTES = (
    ("/api/stats", "json"),
    ("/api/state", "json"),
    ("/data/gem_loot_finder.json", "json"),
    ("/data/collection_data.json", "json"),
    ("/data/k78_heroes.json", "json"),
    ("/data/k84_hero_details.json", "json"),
    ("/data/k90_reference.json", "json"),
    ("/data/k91_hero_costumes.json", "json"),
    ("/static/js/app.js", "text"),
    ("/static/css/styles.css", "text"),
)

FETCH_URL_RE = re.compile(r"fetch\(\s*['\"](/[^'\"?]+)")


class Reporter:
    def __init__(self) -> None:
        self.passed = 0
        self.failed = 0

    def check(self, condition: bool, message: str, detail: str = "") -> bool:
        if condition:
            self.passed += 1
            print(f"PASS: {message}", flush=True)
            return True
        self.failed += 1
        suffix = f" ({detail})" if detail else ""
        print(f"FAIL: {message}{suffix}", flush=True)
        return False


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def fetch_urls(app_js: str) -> list[str]:
    return sorted(set(FETCH_URL_RE.findall(app_js)))


# ---------------------------------------------------------------------------
# Windows package smoke
# ---------------------------------------------------------------------------

def build_windows_smoke_env(base_env: dict[str, str], port: int, state_file: Path | str) -> dict[str, str]:
    """Return a launch environment with no Python on PATH or in PYTHON* vars."""
    upper = {key.upper(): value for key, value in base_env.items()}
    env = {name: upper[name] for name in WINDOWS_ENV_KEEP if name in upper}
    system_root = env.get("SYSTEMROOT") or env.get("WINDIR") or r"C:\Windows"
    env["SYSTEMROOT"] = system_root
    env["PATH"] = os.pathsep.join([os.path.join(system_root, "System32"), system_root])
    env["GEM_INDEX_PORT"] = str(port)
    env["GEM_INDEX_STATE_FILE"] = str(state_file)
    return env


def parse_netstat_pid(output: str, port: int):
    pattern = re.compile(r"^\s*TCP\s+\S+:(\d+)\s+\S+\s+LISTENING\s+(\d+)\s*$")
    for line in output.splitlines():
        match = pattern.match(line)
        if match and int(match.group(1)) == port:
            return int(match.group(2))
    return None


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def listening_pid(port: int):
    result = subprocess.run(
        ["netstat", "-ano"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return parse_netstat_pid(result.stdout or "", port)


def port_is_closed(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.3):
            return False
    except OSError:
        return True


def wait_port_closed(port: int, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if port_is_closed(port):
            return True
        time.sleep(0.2)
    return port_is_closed(port)


def process_executable(pid: int) -> str:
    script = f"[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; (Get-Process -Id {pid}).Path"
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        return ""
    return (result.stdout or "").strip().splitlines()[0] if (result.stdout or "").strip() else ""


def app_window_titles() -> list[tuple[str, str]]:
    script = (
        "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; "
        "Get-Process -Name 'GemMiner Companion' -ErrorAction SilentlyContinue | ForEach-Object { "
        "$p = ''; try { $p = $_.Path } catch {}; "
        "if ($p) { Write-Output ($p + '|' + $_.MainWindowTitle) } }"
    )
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    pairs: list[tuple[str, str]] = []
    for line in (result.stdout or "").splitlines():
        if "|" in line:
            process_path, title = line.split("|", 1)
            pairs.append((process_path.strip(), title.strip()))
    return pairs


def path_is_under(child: str, parent: Path) -> bool:
    if not child:
        return False
    try:
        child_norm = os.path.normcase(os.path.normpath(str(Path(child).resolve())))
        parent_norm = os.path.normcase(os.path.normpath(str(parent.resolve())))
    except OSError:
        return False
    return child_norm == parent_norm or child_norm.startswith(parent_norm + os.sep)


def wait_for_window_title(app_dir: Path, timeout: float = 15.0) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for process_path, title in app_window_titles():
            if path_is_under(process_path, app_dir) and "GEM Index" in title:
                return title
        time.sleep(0.5)
    return ""


def http_request(url: str, method: str = "GET", timeout: float = 8.0) -> tuple[int, bytes]:
    data = b"" if method == "POST" else None
    request = urllib.request.Request(url, method=method, data=data)
    # Local app checks must not go through a proxy configured on the machine.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            return int(response.status), response.read()
    except urllib.error.HTTPError as exc:
        return int(exc.code), exc.read()
    except (urllib.error.URLError, OSError, TimeoutError):
        return 0, b""


def _log_tail(path: Path, limit: int = 1200) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    tail = text.strip()[-limit:]
    return tail.replace("\n", " | ")


def find_7zip() -> str | None:
    candidates = [ROOT / "node_modules" / "7zip-bin" / "win" / "x64" / "7za.exe"]
    if os.name == "nt":
        candidates.extend([
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "7-Zip" / "7z.exe",
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "7-Zip" / "7z.exe",
        ])
    for name in ("7z", "7za", "7zz"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def _run_tool_bytes(cmd: list[str], timeout: float = 120.0) -> tuple[int, bytes, bytes]:
    result = subprocess.run(cmd, capture_output=True, timeout=timeout, check=False)
    return result.returncode, result.stdout, result.stderr


def inspect_installer(installer: Path, reporter: Reporter) -> None:
    seven_zip = find_7zip()
    if not reporter.check(bool(seven_zip), "7-Zip is available to inspect the installer"):
        return
    listing = _run_tool([seven_zip, "l", "-slt", str(installer)], timeout=120.0)
    paths = {
        line.split(" = ", 1)[1].strip().replace("\\", "/")
        for line in (listing.stdout or "").splitlines()
        if line.startswith("Path = ")
    }
    missing = [name for name in INSTALLER_PAYLOAD_REQUIRED if name not in paths]
    reporter.check(
        listing.returncode == 0 and not missing,
        "Installer payload contains the app files and bundled Python runtime",
        ("missing: " + ", ".join(missing)) if missing else (listing.stderr or "")[-300:],
    )
    if listing.returncode != 0:
        return
    updater_payload = sorted(
        path for path in paths
        if path == "start_updater.bat"
        or path.endswith("/start_updater.bat")
        or path.startswith("updater/")
        or "/updater/" in path
    )
    reporter.check(
        not updater_payload,
        "Installer payload does not include the standalone PatchTable content updater",
        ", ".join(updater_payload[:4]),
    )
    stale = []
    for entry, source in INSTALLER_SOURCE_FILES:
        if entry not in paths:
            continue
        code, data, _err = _run_tool_bytes(
            [seven_zip, "e", "-so", str(installer), entry.replace("/", "\\")],
            timeout=60.0,
        )
        if code != 0 or not source.is_file() or data != source.read_bytes():
            stale.append(entry)
    reporter.check(
        not stale,
        "Installer embeds the current server.py, index.html and app.js",
        ", ".join(stale),
    )


def run_windows_stage(args, reporter: Reporter) -> None:
    if os.name != "nt":
        reporter.check(False, "Windows package smoke must run on Windows")
        return
    version = load_json(ROOT / "package.json")["version"]
    app_dir = Path(args.app_dir).resolve() if args.app_dir else (ROOT / "dist" / "win-unpacked")
    installer = (
        Path(args.installer).resolve()
        if args.installer
        else (ROOT / "dist" / f"GEM-Index-Setup-{version}.exe")
    )
    exe = app_dir / "GemMiner Companion.exe"
    runtime_python = app_dir / "resources" / "python" / "python.exe"
    site_packages = app_dir / "resources" / "python" / "Lib" / "site-packages"

    reporter.check(exe.is_file(), f"Packaged app exists: {exe}", str(exe))
    reporter.check(
        installer.is_file() and installer.stat().st_size > 1_000_000,
        f"Windows installer exists: {installer}",
        f"{installer.stat().st_size if installer.is_file() else 'missing'} bytes",
    )
    reporter.check(runtime_python.is_file(), "Packaged app includes the bundled Python runtime")
    reporter.check((site_packages / "fastapi" / "__init__.py").is_file(), "Bundled runtime has FastAPI")
    reporter.check((site_packages / "uvicorn" / "__init__.py").is_file(), "Bundled runtime has Uvicorn")
    reporter.check((app_dir / "resources" / "app" / "server.py").is_file(), "Packaged app has server.py")
    reporter.check(
        (app_dir / "resources" / "app" / "static" / "index.html").is_file(),
        "Packaged app has the web UI",
    )
    packaged_app = app_dir / "resources" / "app"
    reporter.check(
        not (packaged_app / "updater").exists()
        and not (packaged_app / "start_updater.bat").exists(),
        "Packaged app does not include the standalone PatchTable content updater",
    )
    if installer.is_file() and installer.stat().st_size > 1_000_000:
        inspect_installer(installer, reporter)
    if not exe.is_file() or not runtime_python.is_file():
        return

    port = args.port or find_free_port()
    with tempfile.TemporaryDirectory(prefix="gem_index_smoke_", ignore_cleanup_errors=True) as tmp:
        state_file = Path(tmp) / "user_state.json"
        log_path = Path(tmp) / "app.log"
        env = build_windows_smoke_env(os.environ, port, state_file)
        proc = None
        listener_pid = None
        try:
            with open(log_path, "wb") as log_handle:
                proc = subprocess.Popen(
                    [str(exe)],
                    cwd=str(app_dir),
                    env=env,
                    stdout=log_handle,
                    stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
                )
            deadline = time.monotonic() + args.timeout
            home_body = b""
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    break
                status, body = http_request(f"http://127.0.0.1:{port}/", timeout=2)
                if status == 200:
                    home_body = body
                    break
                time.sleep(0.5)
            if not reporter.check(
                bool(home_body),
                f"Packaged app serves the UI on port {port}",
                _log_tail(log_path),
            ):
                return
            reporter.check(b"GEM Index" in home_body, "Home page identifies GEM Index")
            reporter.check(
                f"data-app-version>{version}<".encode("utf-8") in home_body,
                "Packaged app shows the current version",
                f"version={version}",
            )

            for route, kind in WINDOWS_ROUTES:
                status, body = http_request(f"http://127.0.0.1:{port}{route}")
                ok = status == 200 and len(body) > 0
                label = f"Route {route} returns 200"
                if ok and kind == "json":
                    try:
                        json.loads(body)
                        label += " JSON"
                    except ValueError:
                        ok = False
                reporter.check(ok, label, f"status={status}, bytes={len(body)}")

            packaged_root = app_dir / "resources" / "app"
            alias_path = packaged_root / "image_aliases.json"
            alias_ok = False
            alias_note = "missing image_aliases.json"
            if alias_path.is_file():
                try:
                    aliases = json.loads(alias_path.read_text(encoding="utf-8"))
                except ValueError as exc:
                    aliases = {}
                    alias_note = str(exc)
                if isinstance(aliases, dict) and aliases:
                    alias_key = sorted(aliases)[0]
                    status, body = http_request(f"http://127.0.0.1:{port}/{alias_key}")
                    alias_ok = (
                        status == 200
                        and body[:4] == b"RIFF"
                        and body[8:12] == b"WEBP"
                        and (packaged_root / aliases[alias_key]).is_file()
                        and not (packaged_root / alias_key).exists()
                    )
                    alias_note = f"/{alias_key}: status={status}, bytes={len(body)}"
                elif not alias_note.startswith("missing") and not alias_note:
                    alias_note = "empty alias map"
                else:
                    alias_note = alias_note or "empty alias map"
            reporter.check(
                alias_ok,
                "Packaged app serves a duplicate-image alias as WebP",
                alias_note,
            )

            toggle_url = f"http://127.0.0.1:{port}/api/state/owned/{OPENED_APP_ID}/toggle"
            status, body = http_request(toggle_url, method="POST")
            toggled = False
            if status == 200:
                try:
                    toggled = OPENED_APP_ID in json.loads(body).get("owned", [])
                except ValueError:
                    toggled = False
            reporter.check(toggled, "Owned item toggle saves through the backend")

            status, body = http_request(f"http://127.0.0.1:{port}/api/state")
            state_saved = False
            if status == 200:
                try:
                    state_saved = OPENED_APP_ID in json.loads(body).get("owned", [])
                except ValueError:
                    state_saved = False
            reporter.check(state_saved, "GET /api/state returns the saved item")

            file_saved = False
            if state_file.is_file():
                file_saved = str(OPENED_APP_ID) in state_file.read_text(encoding="utf-8", errors="replace")
            reporter.check(file_saved, "State is written to GEM_INDEX_STATE_FILE")

            listener_pid = listening_pid(port)
            backend_path = process_executable(listener_pid) if listener_pid else ""
            expected = os.path.normcase(os.path.normpath(str(runtime_python.resolve())))
            actual = os.path.normcase(os.path.normpath(backend_path)) if backend_path else ""
            reporter.check(
                bool(actual) and actual == expected,
                "Backend listens from the bundled Python runtime",
                f"listener pid={listener_pid}, path={backend_path!r}",
            )

            title = wait_for_window_title(app_dir, timeout=min(15.0, max(5.0, args.timeout)))
            reporter.check("GEM Index" in title, "App window title shows GEM Index", f"title={title!r}")
        finally:
            if listener_pid:
                subprocess.run(
                    ["taskkill", "/PID", str(listener_pid), "/T", "/F"],
                    capture_output=True,
                    check=False,
                )
            if proc is not None and proc.poll() is None:
                subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    capture_output=True,
                    check=False,
                )
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
            if proc is not None:
                reporter.check(
                    wait_port_closed(port),
                    "Packaged app stops and closes its port",
                    f"port={port}",
                )


# ---------------------------------------------------------------------------
# Android package smoke
# ---------------------------------------------------------------------------

def load_build_module():
    path = ROOT / "android" / "build_apk.py"
    spec = importlib.util.spec_from_file_location("gem_android_build_apk", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_android_manifest(path: Path) -> dict:
    root = ET.parse(path).getroot()
    android = lambda element, name: element.get(ANDROID_NS + name)  # noqa: E731
    uses_sdk = root.find("uses-sdk")
    application = root.find("application")
    activities = []
    for activity in application.findall("activity"):
        actions = [
            android(action, "name")
            for intent in activity.findall("intent-filter")
            for action in intent.findall("action")
        ]
        categories = [
            android(category, "name")
            for intent in activity.findall("intent-filter")
            for category in intent.findall("category")
        ]
        activities.append({
            "name": android(activity, "name"),
            "exported": android(activity, "exported"),
            "actions": actions,
            "categories": categories,
        })
    providers = [
        {
            "name": android(provider, "name"),
            "authorities": android(provider, "authorities"),
            "exported": android(provider, "exported"),
            "grantUriPermissions": android(provider, "grantUriPermissions"),
        }
        for provider in application.findall("provider")
    ]
    permissions = [android(item, "name") for item in root.findall("uses-permission")]
    return {
        "package": root.get("package"),
        "version_code": root.get(ANDROID_NS + "versionCode"),
        "version_name": root.get(ANDROID_NS + "versionName"),
        "min_sdk": android(uses_sdk, "minSdkVersion") if uses_sdk is not None else None,
        "target_sdk": android(uses_sdk, "targetSdkVersion") if uses_sdk is not None else None,
        "label": android(application, "label"),
        "allow_backup": android(application, "allowBackup"),
        "permissions": permissions,
        "activities": activities,
        "providers": providers,
    }


def default_apk_path() -> Path:
    manifest = read_android_manifest(ROOT / "android" / "AndroidManifest.xml")
    return ROOT / "dist" / f"GEM-Index-{manifest['version_name']}.apk"


def _run_tool(cmd: list[str], timeout: float = 120.0) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )


def run_android_stage(args, reporter: Reporter) -> None:
    manifest = read_android_manifest(ROOT / "android" / "AndroidManifest.xml")
    apk = Path(args.apk).resolve() if args.apk else default_apk_path().resolve()
    if not reporter.check(apk.is_file(), f"APK exists: {apk}", str(apk)):
        return
    reporter.check(
        apk.name == f"GEM-Index-{manifest['version_name']}.apk",
        "APK filename matches AndroidManifest versionName",
        f"name={apk.name}, versionName={manifest['version_name']}",
    )
    reporter.check(manifest["package"] == "com.ian.gemindex", "Android package is com.ian.gemindex")
    reporter.check(manifest["label"] == "GEM Index", "Android app label is GEM Index")
    reporter.check(manifest["min_sdk"] == "24", "Android minSdkVersion is 24")
    reporter.check(manifest["target_sdk"] == "34", "Android targetSdkVersion is 34")
    reporter.check(manifest["allow_backup"] == "false", "Android allowBackup is false")
    reporter.check(
        {"android.permission.INTERNET", "android.permission.REQUEST_INSTALL_PACKAGES"}.issubset(
            set(manifest["permissions"])
        ),
        "Android manifest declares Internet and install permissions",
    )
    main_activity = next(
        (item for item in manifest["activities"] if item["name"] == ".MainActivity"), None
    )
    reporter.check(
        main_activity is not None
        and main_activity["exported"] == "true"
        and "android.intent.action.MAIN" in main_activity["actions"]
        and "android.intent.category.LAUNCHER" in main_activity["categories"],
        "MainActivity is the exported launcher activity",
    )
    provider = next(
        (item for item in manifest["providers"] if item["name"] == ".ApkProvider"), None
    )
    reporter.check(
        provider is not None
        and provider["authorities"] == "com.ian.gemindex.apkprovider"
        and provider["exported"] == "false"
        and provider["grantUriPermissions"] == "true",
        "ApkProvider is private and grants URI permissions",
    )

    build = load_build_module()
    with zipfile.ZipFile(apk) as zf:
        names = set(zf.namelist())
        required = {"AndroidManifest.xml", "classes.dex", "resources.arsc"}
        reporter.check(
            required.issubset(names),
            "APK contains manifest, DEX and resources",
            ", ".join(sorted(required - names)),
        )
        icons_ok = all(
            any(
                name.startswith(f"res/mipmap-{density}") and name.endswith("/ic_launcher.png")
                for name in names
            )
            for density in build.ICON_SIZES
        )
        reporter.check(icons_ok, "APK contains all launcher icon densities")
        updater_entries = sorted(
            name for name in names
            if name == "assets/www/start_updater.bat"
            or name.startswith("assets/www/updater/")
        )
        reporter.check(
            not updater_entries,
            "APK does not include the standalone PatchTable content updater",
            ", ".join(updater_entries[:4]),
        )

        source_index = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        expected_index = build.inject_android_bridge(source_index)
        actual_index = zf.read("assets/www/index.html").decode("utf-8") if "assets/www/index.html" in names else ""
        reporter.check(
            actual_index == expected_index
            and actual_index.index("gem-android-bridge.js") < actual_index.index("static/js/app.js"),
            "APK index.html injects the Android bridge before app.js",
        )
        version_name = manifest["version_name"]
        reporter.check(
            f'<meta name="app-version" content="{version_name}" />' in actual_index
            and f"<span data-app-version>{version_name}</span>" in actual_index,
            f"APK UI displays version {version_name}",
        )

        asset_checks = {
            "assets/www/static/js/app.js": ROOT / "static" / "js" / "app.js",
            "assets/www/static/js/gem-android-bridge.js": ROOT / "android" / "android-bridge.js",
            "assets/www/static/css/styles.css": ROOT / "static" / "css" / "styles.css",
            "assets/www/static/js/reference.js": ROOT / "static" / "js" / "reference.js",
            "assets/www/static/js/search.js": ROOT / "static" / "js" / "search.js",
        }
        for url_rel, src_rel in build.DATA_SOURCES.items():
            asset_checks[f"assets/www/{url_rel}"] = ROOT / src_rel
        mismatched = []
        for entry, source in asset_checks.items():
            if entry not in names:
                mismatched.append(f"missing {entry}")
            elif not source.is_file() or zf.read(entry) != source.read_bytes():
                mismatched.append(f"differs {entry}")
        reporter.check(
            not mismatched,
            f"APK bundles the current app and data files ({len(asset_checks)} files)",
            "; ".join(mismatched[:6]),
        )

        app_js = zf.read("assets/www/static/js/app.js").decode("utf-8") if "assets/www/static/js/app.js" in names else ""
        urls = fetch_urls(app_js)
        missing_fetches = [
            url for url in urls if f"assets/www/{url.lstrip('/')}" not in names
        ]
        reporter.check(
            bool(urls) and not missing_fetches,
            f"Every fetch URL in the packaged app.js exists in the APK ({len(urls)} URLs)",
            ", ".join(missing_fetches[:6]),
        )
        aliases = {}
        alias_note = "missing assets/www/image_aliases.json"
        if "assets/www/image_aliases.json" in names:
            try:
                aliases = json.loads(zf.read("assets/www/image_aliases.json").decode("utf-8"))
                alias_note = f"{len(aliases)} aliases"
            except ValueError as exc:
                aliases = {}
                alias_note = str(exc)
        aliases_ok = (
            isinstance(aliases, dict)
            and len(aliases) > 0
            and all(f"assets/www/{canonical}" in names for canonical in aliases.values())
            and not any(f"assets/www/{alias}" in names for alias in aliases)
        )
        reporter.check(
            aliases_ok,
            "APK stores duplicate images once and records their aliases",
            alias_note,
        )
        bridge_bytes = zf.read("assets/www/static/js/gem-android-bridge.js")

    tools_ok = False
    build_tools = None
    java = None
    aapt2 = None
    zipalign = None
    try:
        sdk = build.find_sdk_root()
        build_tools = build.find_build_tools(sdk)
        java_bin = build.find_java_bin()
        java = build.tool(java_bin, "java")
        aapt2 = build.tool(build_tools, "aapt2")
        zipalign = build.tool(build_tools, "zipalign")
        tools_ok = True
    except (SystemExit, OSError) as exc:
        reporter.check(False, "Android SDK and Java tools are available", str(exc))

    if tools_ok:
        badging = _run_tool([aapt2, "dump", "badging", str(apk)])
        output = badging.stdout or ""
        package_line = (
            f"package: name='{manifest['package']}' "
            f"versionCode='{manifest['version_code']}' versionName='{manifest['version_name']}'"
        )
        reporter.check(
            badging.returncode == 0 and package_line in output,
            "aapt2 badging matches package name and version",
            (badging.stderr or output)[-500:],
        )
        sdk_match = re.search(r"^(?:minSdkVersion|sdkVersion):'([^']+)'", output, re.MULTILINE)
        target_match = re.search(r"^targetSdkVersion:'([^']+)'", output, re.MULTILINE)
        reporter.check(
            bool(sdk_match) and sdk_match.group(1) == manifest["min_sdk"],
            "aapt2 badging minSdk matches manifest",
            f"{sdk_match.group(1) if sdk_match else 'missing'}",
        )
        reporter.check(
            bool(target_match) and target_match.group(1) == manifest["target_sdk"],
            "aapt2 badging targetSdk matches manifest",
            f"{target_match.group(1) if target_match else 'missing'}",
        )
        reporter.check(
            f"application-label:'{manifest['label']}'" in output,
            "aapt2 badging app label matches manifest",
        )
        reporter.check(
            "launchable-activity: name='com.ian.gemindex.MainActivity'" in output,
            "aapt2 badging launchable activity is MainActivity",
        )

        aligned = _run_tool([zipalign, "-c", "4", str(apk)])
        reporter.check(aligned.returncode == 0, "APK is zip-aligned", (aligned.stdout + aligned.stderr)[-500:])

        apksigner_jar = build_tools / "lib" / "apksigner.jar"
        signed = _run_tool([java, "-jar", str(apksigner_jar), "verify", "--verbose", "--print-certs", str(apk)])
        reporter.check(
            signed.returncode == 0 and "Verifies" in (signed.stdout or ""),
            "APK signature verifies with apksigner",
            ((signed.stdout or "") + (signed.stderr or ""))[-500:],
        )

    node = shutil.which("node")
    if reporter.check(bool(node), "Node is available for Android flow checks"):
        with tempfile.TemporaryDirectory(prefix="gem_android_smoke_") as tmp:
            bridge_path = Path(tmp) / "gem-android-bridge.js"
            bridge_path.write_bytes(bridge_bytes)
            result = _run_tool(
                [node, str(ROOT / "tools" / "android_flow_smoke.js"), str(bridge_path)],
                timeout=60,
            )
            output = ((result.stdout or "") + (result.stderr or "")).strip()
            lines = [line.strip() for line in output.splitlines() if line.strip()]
            summary = lines[-1] if lines else ""
            reporter.check(
                result.returncode == 0,
                f"Android flows pass against the bridge in the APK ({summary})",
                output[-2000:],
            )


def find_adb() -> str | None:
    roots = []
    for env_name in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        value = os.environ.get(env_name)
        if value:
            roots.append(Path(value))
    roots.extend([
        Path.home() / "AppData" / "Local" / "Android" / "Sdk",
        Path.home() / "Android" / "Sdk",
    ])
    names = ("adb.exe", "adb") if os.name == "nt" else ("adb", "adb.exe")
    for root in roots:
        for name in names:
            candidate = root / "platform-tools" / name
            if candidate.is_file():
                return str(candidate)
    return shutil.which("adb")


def adb_run(adb: str, serial: str | None, args: list[str], timeout: float = 30.0) -> subprocess.CompletedProcess:
    cmd = [adb]
    if serial:
        cmd += ["-s", serial]
    cmd += args
    try:
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return subprocess.CompletedProcess(cmd, 1, "", str(exc))


def wait_until(predicate, timeout: float = 10.0, interval: float = 0.5) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return bool(predicate())


def parse_adb_devices(output: str) -> list[str]:
    devices = []
    for line in output.splitlines():
        line = line.strip()
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            devices.append(parts[0])
    return devices


def parse_wm_size(output: str) -> tuple[int, int]:
    override = re.findall(r"Override size:\s*(\d+)x(\d+)", output)
    physical = re.findall(r"Physical size:\s*(\d+)x(\d+)", output)
    match = override[-1] if override else (physical[-1] if physical else None)
    return (int(match[0]), int(match[1])) if match else (0, 0)


def parse_resumed_activity(output: str) -> str:
    for marker in ("topResumedActivity=", "ResumedActivity:", "mResumedActivity:"):
        for line in output.splitlines():
            if marker in line:
                return line.strip()
    return ""


def run_android_device_stage(args, reporter: Reporter) -> None:
    apk = Path(args.apk).resolve() if args.apk else default_apk_path().resolve()
    if not reporter.check(apk.is_file(), f"APK exists: {apk}", str(apk)):
        return
    adb = find_adb()
    if not reporter.check(bool(adb), "adb is available", "install Android platform-tools or set ANDROID_HOME"):
        return
    devices_result = adb_run(adb, None, ["devices"], timeout=15.0)
    devices = parse_adb_devices(devices_result.stdout or "")
    serial = args.serial or (devices[0] if devices else "")
    if args.serial:
        if not reporter.check(serial in devices, f"Android device {serial} is connected", f"devices={devices}"):
            return
    elif not reporter.check(bool(serial), "An Android device or emulator is connected", f"devices={devices}"):
        return
    reporter.check(True, f"Android device is ready: {serial}")

    def run_adb(*command, timeout: float = 30.0):
        return adb_run(adb, serial, list(command), timeout=timeout)

    install = run_adb("install", "-r", "-t", str(apk), timeout=180.0)
    install_output = ((install.stdout or "") + (install.stderr or "")).strip()
    if not reporter.check(
        install.returncode == 0 and "Success" in install_output,
        f"APK installs on {serial}",
        install_output[-500:],
    ):
        return
    run_adb("shell", "input", "keyevent", "KEYCODE_WAKEUP", timeout=10.0)
    run_adb("shell", "wm", "dismiss-keyguard", timeout=10.0)

    def resumed() -> str:
        result = run_adb("shell", "dumpsys", "activity", "activities", timeout=20.0)
        return parse_resumed_activity(result.stdout or "")

    def window_focused() -> bool:
        result = run_adb("shell", "dumpsys", "window", "windows", timeout=20.0)
        for line in (result.stdout or "").splitlines():
            if ("mCurrentFocus=" in line or "mFocusedApp=" in line) and APP_PACKAGE in line:
                return True
        return False

    def wait_page_finished(timeout: float) -> tuple[bool, str]:
        deadline = time.monotonic() + timeout
        logs = ""
        while time.monotonic() < deadline:
            result = run_adb("logcat", "-d", "-s", f"{APP_LOG_TAG}:D", timeout=15.0)
            logs = result.stdout or ""
            if f"Page finished: {APP_START_URL}" in logs:
                return True, logs
            time.sleep(0.5)
        return False, logs

    def launch(label: str):
        run_adb("shell", "am", "force-stop", APP_PACKAGE, timeout=15.0)
        run_adb("logcat", "-c", timeout=15.0)
        started = run_adb("shell", "am", "start", "-W", "-n", APP_COMPONENT, timeout=40.0)
        output = ((started.stdout or "") + (started.stderr or "")).strip()
        if not reporter.check(
            started.returncode == 0 and "Status: ok" in output,
            f"{label}: MainActivity starts",
            output[-400:],
        ):
            return None
        ok, logs = wait_page_finished(args.timeout)
        if not reporter.check(ok, f"{label}: local page finishes loading", logs[-800:]):
            return None
        # A cold start can report the activity resumed before its window takes
        # input focus; wait for focus so the Back key reaches the app.
        wait_until(window_focused, timeout=5.0)
        return logs

    logs = launch("First launch")
    if logs is None:
        return
    pid = (run_adb("shell", "pidof", APP_PACKAGE, timeout=15.0).stdout or "").strip()
    reporter.check(bool(pid), "App process stays running")
    wait_until(lambda: APP_COMPONENT in resumed(), timeout=5.0)
    reporter.check(APP_COMPONENT in resumed(), "MainActivity is the resumed activity", resumed())
    boot_errors = [
        line for line in logs.splitlines()
        if any(token in line for token in ("Uncaught", "ReferenceError", "TypeError", "SyntaxError"))
    ]
    reporter.check(not boot_errors, "Boot log has no JavaScript errors", "; ".join(boot_errors[:3]))

    run_adb("shell", "input", "keyevent", "KEYCODE_BACK", timeout=15.0)
    exited_home = wait_until(lambda: APP_COMPONENT not in resumed(), timeout=10.0)
    reporter.check(exited_home, "Back on Home exits to the launcher", resumed())

    size_result = run_adb("shell", "wm", "size", timeout=15.0)
    width, height = parse_wm_size(size_result.stdout or "")
    if not reporter.check(
        width > 0 and height > 0,
        "Device screen size is readable",
        (size_result.stdout or "").strip(),
    ):
        return
    # The bottom tab bar sits above the system navigation bar. Try gesture and
    # 3-button navigation offsets so the check works on standard phone profiles.
    section_back_ok = False
    attempts = []
    for fraction in (0.93, 0.905, 0.885):
        if launch("Section launch") is None:
            return
        time.sleep(1.5)
        tap_x = int(round(width * 0.505))
        tap_y = int(round(height * fraction))
        attempts.append(f"({tap_x},{tap_y})")
        run_adb("shell", "input", "tap", str(tap_x), str(tap_y), timeout=15.0)
        time.sleep(1.2)
        run_adb("shell", "input", "keyevent", "KEYCODE_BACK", timeout=15.0)
        time.sleep(1.0)
        if APP_COMPONENT in resumed():
            section_back_ok = True
            break
    reporter.check(
        section_back_ok,
        "Back from the Items section returns Home without closing the app",
        f"tap attempts={', '.join(attempts)}; resumed={resumed()}",
    )
    if section_back_ok:
        run_adb("shell", "input", "keyevent", "KEYCODE_BACK", timeout=15.0)
        closed = wait_until(lambda: APP_COMPONENT not in resumed(), timeout=10.0)
        reporter.check(closed, "Back on Home closes the app after returning from a section", resumed())
    run_adb("shell", "am", "force-stop", APP_PACKAGE, timeout=15.0)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GEM Index release smoke checks")
    subparsers = parser.add_subparsers(dest="stage", required=True)

    windows = subparsers.add_parser("windows", help="smoke test the packaged Windows app")
    windows.add_argument("--app-dir", default=None, help="path to win-unpacked (default: dist/win-unpacked)")
    windows.add_argument("--installer", default=None, help="path to the installer (default: dist/GEM-Index-Setup-<version>.exe)")
    windows.add_argument("--port", type=int, default=0, help="backend port (default: free port)")
    windows.add_argument("--timeout", type=float, default=45.0, help="startup timeout in seconds")

    android = subparsers.add_parser("android", help="smoke test the Android APK and bridge flows")
    android.add_argument("--apk", default=None, help="path to the APK (default: dist/GEM-Index-<versionName>.apk)")

    device = subparsers.add_parser("android-device", help="smoke test the Android flows on a connected device or emulator")
    device.add_argument("--apk", default=None, help="path to the APK (default: dist/GEM-Index-<versionName>.apk)")
    device.add_argument("--serial", default=None, help="adb device serial (default: first connected device)")
    device.add_argument("--timeout", type=float, default=45.0, help="page load timeout in seconds")

    args = parser.parse_args(argv)
    reporter = Reporter()
    try:
        if args.stage == "windows":
            run_windows_stage(args, reporter)
        elif args.stage == "android":
            run_android_stage(args, reporter)
        else:
            run_android_device_stage(args, reporter)
    except Exception as exc:  # noqa: BLE001 - report unexpected smoke failures cleanly
        reporter.check(False, f"{args.stage} smoke stage completed without an exception", f"{type(exc).__name__}: {exc}")
    print(f"Release smoke: {reporter.passed} passed, {reporter.failed} failed", flush=True)
    return 0 if reporter.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
