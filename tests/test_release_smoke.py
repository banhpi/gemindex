"""Unit checks for the helpers used by tools/release_smoke.py."""

from __future__ import annotations

import importlib.util
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_smoke():
    path = ROOT / "tools" / "release_smoke.py"
    spec = importlib.util.spec_from_file_location("release_smoke", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


smoke = _load_smoke()


class WindowsSmokeHelperTests(unittest.TestCase):
    def test_launch_env_has_no_host_python(self):
        base = {
            "SystemRoot": r"C:\Windows",
            "PATH": r"C:\Python312;C:\Windows\System32",
            "PYTHONPATH": r"C:\Python312\Lib",
            "PYTHONHOME": r"C:\Python312",
            "PYTHON": r"C:\Python312\python.exe",
            "APPDATA": r"C:\Users\test\AppData\Roaming",
            "TEMP": r"C:\Temp",
            "UNRELATED": "drop me",
        }
        env = smoke.build_windows_smoke_env(base, 8799, r"C:\Temp\state.json")
        self.assertEqual(env["GEM_INDEX_PORT"], "8799")
        self.assertEqual(env["GEM_INDEX_STATE_FILE"], r"C:\Temp\state.json")
        self.assertEqual(env["APPDATA"], r"C:\Users\test\AppData\Roaming")
        self.assertEqual(env["TEMP"], r"C:\Temp")
        self.assertNotIn("PYTHONPATH", env)
        self.assertNotIn("PYTHONHOME", env)
        self.assertNotIn("PYTHON", env)
        self.assertNotIn("UNRELATED", env)
        path_parts = env["PATH"].split(os.pathsep)
        self.assertEqual(len(path_parts), 2)
        self.assertTrue(path_parts[0].endswith("System32"))
        self.assertTrue(path_parts[1].endswith("Windows"))
        self.assertNotIn("python", env["PATH"].lower())

    def test_netstat_takes_only_listening_pid(self):
        sample = """
Active Connections

  Proto  Local Address          Foreign Address        State           PID
  TCP    127.0.0.1:8781         0.0.0.0:0              LISTENING       4321
  TCP    127.0.0.1:8781         127.0.0.1:51234        ESTABLISHED     7777
  TCP    127.0.0.1:9000         0.0.0.0:0              LISTENING       5555
  TCP    [::1]:8781             [::]:0                 LISTENING       8888
"""
        self.assertEqual(smoke.parse_netstat_pid(sample, 8781), 4321)
        self.assertEqual(smoke.parse_netstat_pid(sample, 9000), 5555)
        self.assertIsNone(smoke.parse_netstat_pid(sample, 1111))


class AndroidSmokeHelperTests(unittest.TestCase):
    def test_source_manifest_contract(self):
        manifest = smoke.read_android_manifest(ROOT / "android" / "AndroidManifest.xml")
        self.assertEqual(manifest["package"], "com.ian.gemindex")
        self.assertEqual(manifest["label"], "GEM Index")
        self.assertEqual(manifest["min_sdk"], "24")
        self.assertEqual(manifest["target_sdk"], "34")
        self.assertEqual(manifest["allow_backup"], "false")
        self.assertIn("android.permission.INTERNET", manifest["permissions"])
        self.assertIn("android.permission.REQUEST_INSTALL_PACKAGES", manifest["permissions"])
        activity = next(a for a in manifest["activities"] if a["name"] == ".MainActivity")
        self.assertEqual(activity["exported"], "true")
        self.assertIn("android.intent.action.MAIN", activity["actions"])
        self.assertIn("android.intent.category.LAUNCHER", activity["categories"])
        provider = next(p for p in manifest["providers"] if p["name"] == ".ApkProvider")
        self.assertEqual(provider["authorities"], "com.ian.gemindex.apkprovider")
        self.assertEqual(provider["exported"], "false")
        self.assertEqual(provider["grantUriPermissions"], "true")
        self.assertTrue(manifest["version_name"])
        self.assertTrue(str(manifest["version_code"]).isdigit())

    def test_default_apk_path_matches_manifest_version(self):
        manifest = smoke.read_android_manifest(ROOT / "android" / "AndroidManifest.xml")
        self.assertEqual(
            smoke.default_apk_path().name,
            f"GEM-Index-{manifest['version_name']}.apk",
        )

    def test_fetch_urls_strip_query_and_ignore_backticks(self):
        source = (
            'fetch("/data/a.json");'
            "fetch('/data/b.json?v=1');"
            'fetch(`/data/c.json`);'
            'fetch("/api/state", { method: "POST" });'
        )
        self.assertEqual(
            smoke.fetch_urls(source),
            ["/api/state", "/data/a.json", "/data/b.json"],
        )

    def test_build_module_imports_without_pillow(self):
        module = smoke.load_build_module()
        self.assertIn("data/gem_loot_finder.json", module.DATA_SOURCES)
        self.assertIn("data/k91_hero_costumes.json", module.DATA_SOURCES)
        index = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        injected = module.inject_android_bridge(index)
        self.assertLess(
            injected.index("gem-android-bridge.js"),
            injected.index("static/js/app.js"),
        )

    def test_adb_device_size_and_resumed_parsing(self):
        devices = (
            "* daemon not running; starting now at tcp:5037\n"
            "List of devices attached\n"
            "emulator-5554\tdevice\n"
            "R58M123\tunauthorized\n"
            "192.168.1.5:5555\toffline\n"
        )
        self.assertEqual(smoke.parse_adb_devices(devices), ["emulator-5554"])
        self.assertEqual(smoke.parse_wm_size("Physical size: 1080x1920\n"), (1080, 1920))
        self.assertEqual(
            smoke.parse_wm_size("Physical size: 1080x2400\nOverride size: 720x1600\n"),
            (720, 1600),
        )
        self.assertEqual(smoke.parse_wm_size("no size"), (0, 0))
        resumed = (
            "  topResumedActivity=ActivityRecord{abc u0 com.ian.gemindex/.MainActivity t23}\n"
            "  ResumedActivity: ActivityRecord{abc u0 com.ian.gemindex/.MainActivity t23}\n"
        )
        self.assertIn("com.ian.gemindex/.MainActivity", smoke.parse_resumed_activity(resumed))
        self.assertEqual(smoke.parse_resumed_activity("nothing here"), "")


if __name__ == "__main__":
    unittest.main()
