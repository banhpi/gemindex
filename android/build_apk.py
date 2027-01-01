#!/usr/bin/env python3
"""Build the signed GEM Index Android APK from the local web app assets."""
from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ANDROID_DIR = ROOT / "android"
BUILD_DIR = ANDROID_DIR / "build"
WWW_DIR = BUILD_DIR / "assets" / "www"
DIST_DIR = ROOT / "dist"
MANIFEST = ANDROID_DIR / "AndroidManifest.xml"
JAVA_SRC_DIR = ANDROID_DIR / "java"
BRIDGE_SRC = ANDROID_DIR / "android-bridge.js"
# Same favicon.ico as the web app and gem_companion/static; never Electron's build/icon.ico.
ICON_SRC = ROOT / "static" / "favicon.ico"
KEYSTORE = ANDROID_DIR / "keystore" / "gem-index-beta.p12"
KEY_ALIAS = "gemindex-beta"
KEY_PASS = "gemindexbeta"

# Map the URLs the web app fetches to their source files on disk.
DATA_SOURCES = {
    "data/gem_loot_finder.json": "data/gem_loot_finder.json",
    "data/monster_map_complete.json": "data/monster_map_complete.json",
    "data/map_spawn_regions.json": "data/map_spawn_regions.json",
    "data/map_locations.json": "data/map_locations.json",
    "data/weekly_dungeons.json": "data/weekly_dungeons.json",
    "data/rion_dungeon_audit.json": "data/rion_dungeon_audit.json",
    "data/monster_live_drops.json": "data/monster_live_drops.json",
    "data/map_pvp_tags.json": "data/map_pvp_tags.json",
    "data/collection_data.json": "data/collection_data.json",
    "data/k68_spawn_drop_verified.json": "data/monster_map_spawn_drop_verified.json",
    "data/k78_heroes.json": "data/research/k78_hero_pipeline/web/k78_heroes_web.json",
    "data/k78_exp_table.json": "data/research/k78_hero_pipeline/web/k78_exp_table_web.json",
    "data/k78_crafting.json": "data/research/k78_crafting_pipeline/web/k78_crafting_web.json",
    "data/k81_equipment_sets.json": "data/research/k81_equipment_sets_pipeline/web/k81_equipment_sets_web.json",
    "data/k82_equipment_base_stats.json": "data/research/k82_equipment_base_stats_pipeline/web/k82_equipment_base_stats_web.json",
    "data/k83_monster_profiles.json": "data/research/k83_monster_profiles_pipeline/web/k83_monster_profiles_web.json",
    "data/k84_hero_details.json": "data/research/k84_hero_details_pipeline/web/k84_hero_details_web.json",
    "data/k85_enhancement.json": "data/research/k85_enhancement_pipeline/web/k85_enhancement_web.json",
    "data/k87_farm_finder.json": "data/research/k87_farm_finder_pipeline/web/k87_farm_finder_web.json",
    "data/k88_field_bosses.json": "data/research/k88_field_bosses_pipeline/web/k88_field_bosses_web.json",
    "data/k89_crafted_items.json": "data/research/k89_crafted_items_pipeline/web/k89_crafted_items_web.json",
    "data/k90_reference.json": "data/research/k90_status_reference_pipeline/web/k90_reference_web.json",
    "data/k91_hero_costumes.json": "data/research/k91_hero_costumes_pipeline/web/k91_hero_costumes_web.json",
}

ICON_SIZES = {
    "mdpi": 48,
    "hdpi": 72,
    "xhdpi": 96,
    "xxhdpi": 144,
    "xxxhdpi": 192,
}


def tool(bin_dir: Path, name: str) -> str:
    candidate = bin_dir / (name + ".exe")
    if candidate.exists():
        return str(candidate)
    candidate = bin_dir / name
    if candidate.exists():
        return str(candidate)
    raise SystemExit(f"Missing tool: {name} in {bin_dir}")


def find_java_bin() -> Path:
    candidates = []
    if os.environ.get("JAVA_HOME"):
        candidates.append(Path(os.environ["JAVA_HOME"]) / "bin")
    candidates.append(Path("C:/Program Files/Android/Android Studio/jbr/bin"))
    candidates.append(Path("C:/Program Files/Android/Android Studio/jre/bin"))
    for candidate in candidates:
        if (candidate / "javac.exe").exists() or (candidate / "javac").exists():
            return candidate
    javac = shutil.which("javac")
    if javac:
        return Path(javac).resolve().parent
    raise SystemExit("Java not found. Install Android Studio JBR or set JAVA_HOME.")


def version_key(name: str):
    return tuple(int(part) if part.isdigit() else 0 for part in name.replace("-", ".").split("."))


def find_sdk_root() -> Path:
    for env_name in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        value = os.environ.get(env_name)
        if value and Path(value).exists():
            return Path(value)
    default = Path.home() / "AppData" / "Local" / "Android" / "Sdk"
    if default.exists():
        return default
    raise SystemExit("Android SDK not found. Set ANDROID_HOME.")


def find_build_tools(sdk: Path) -> Path:
    root = sdk / "build-tools"
    if not root.exists():
        raise SystemExit(f"Missing build-tools directory: {root}")
    def has_tool(bin_dir: Path, name: str) -> bool:
        return (bin_dir / (name + ".exe")).exists() or (bin_dir / name).exists()

    for candidate in sorted(root.iterdir(), key=lambda p: version_key(p.name), reverse=True):
        needed = [
            candidate / "lib" / "d8.jar",
            candidate / "lib" / "apksigner.jar",
        ]
        if all(p.exists() for p in needed) and has_tool(candidate, "aapt2") and has_tool(candidate, "zipalign"):
            return candidate
    raise SystemExit("No complete Android build-tools found.")


def find_android_jar(sdk: Path) -> Path:
    platforms = sdk / "platforms"
    if not platforms.exists():
        raise SystemExit(f"Missing platforms directory: {platforms}")
    candidates = [p / "android.jar" for p in platforms.iterdir() if (p / "android.jar").exists()]
    if not candidates:
        raise SystemExit("No platform android.jar found.")
    return sorted(candidates, key=lambda p: version_key(p.parent.name.replace("android-", "")), reverse=True)[0]


def run(cmd, capture=False):
    result = subprocess.run(cmd, check=False, text=True, capture_output=capture)
    if result.returncode != 0:
        if capture:
            if result.stdout:
                sys.stderr.write(result.stdout)
            if result.stderr:
                sys.stderr.write(result.stderr)
        print(f"Command failed ({result.returncode}): {' '.join(str(c) for c in cmd)}", file=sys.stderr)
        raise SystemExit(result.returncode)
    return (result.stdout or "") if capture else ""


def _remove_readonly(func, path, exc):
    # Staged asset folders copy the source read-only attribute on Windows;
    # clear it so a rebuild can replace the previous staging folder.
    os.chmod(path, stat.S_IWRITE)
    func(path)


def inject_android_bridge(index_html: str) -> str:
    """Add the Android bridge script tag before app.js, with or without a ?v= query."""
    app_tag_re = re.compile(r'<script src="static/js/app\.js(?:\?[^"]*)?"></script>')
    matches = app_tag_re.findall(index_html)
    if len(matches) != 1:
        raise SystemExit("Unexpected static/index.html script tag; cannot inject Android bridge.")
    needle = matches[0]
    return index_html.replace(
        needle,
        '<script src="static/js/gem-android-bridge.js"></script>\n  ' + needle,
    )


def check_app_version() -> str:
    """Fail the build when version copies differ from package.json."""
    tools_dir = str(ROOT / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    from sync_app_version import check_versions, read_source_version

    problems = check_versions(ROOT)
    if problems:
        details = "\n  - ".join(problems)
        raise SystemExit(
            "App version files do not match package.json:\n  - "
            f"{details}\nRun: python tools/sync_app_version.py"
        )
    return read_source_version(ROOT)


def remove_build_tree(path: Path):
    if not path.exists():
        return
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_remove_readonly)
    else:
        shutil.rmtree(path, onerror=_remove_readonly)


def stage_assets():
    from PIL import Image

    remove_build_tree(BUILD_DIR)
    WWW_DIR.mkdir(parents=True)

    shutil.copytree(
        ROOT / "static",
        WWW_DIR / "static",
        ignore=shutil.ignore_patterns("_samples", "_sample_candidates.png"),
    )
    for folder in ("boss_icons", "loot_icons"):
        source = ROOT / folder
        if not source.exists():
            raise SystemExit(f"Missing icon folder: {source}")
        shutil.copytree(source, WWW_DIR / folder)

    for url_rel, src_rel in DATA_SOURCES.items():
        source = ROOT / src_rel
        if not source.exists():
            raise SystemExit(f"Missing data file: {source}")
        target = WWW_DIR / url_rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)

    tools_dir = str(ROOT / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    from prune_image_duplicates import prune_image_duplicates

    alias_stats = prune_image_duplicates(WWW_DIR)
    print(
        f"Stored duplicate images once: {alias_stats['aliases']} aliases, "
        f"{alias_stats['removed_bytes'] / 1048576:.2f} MiB removed"
    )

    index_path = ROOT / "static" / "index.html"
    index_html = index_path.read_text(encoding="utf-8")
    injected = inject_android_bridge(index_html)
    (WWW_DIR / "index.html").write_text(injected, encoding="utf-8", newline="\n")
    shutil.copyfile(BRIDGE_SRC, WWW_DIR / "static" / "js" / "gem-android-bridge.js")

    app_js = (ROOT / "static" / "js" / "app.js").read_text(encoding="utf-8")
    fetch_urls = sorted(set(re.findall(r"fetch\(\s*['\"](/[^'\"?]+)", app_js)))
    missing_fetches = [url for url in fetch_urls if not (WWW_DIR / url.lstrip("/")).exists()]
    if missing_fetches:
        raise SystemExit("Staged app is missing fetch assets: " + ", ".join(missing_fetches))

    res_dir = BUILD_DIR / "res"
    with Image.open(ICON_SRC) as source_icon:
        icon = source_icon.convert("RGBA")
        for density, size in ICON_SIZES.items():
            folder = res_dir / f"mipmap-{density}"
            folder.mkdir(parents=True, exist_ok=True)
            icon.resize((size, size), Image.LANCZOS).save(folder / "ic_launcher.png", optimize=True)


def ensure_keystore(keytool_bin: str):
    if KEYSTORE.exists():
        return
    KEYSTORE.parent.mkdir(parents=True, exist_ok=True)
    run([
        keytool_bin,
        "-genkeypair",
        "-noprompt",
        "-keystore", str(KEYSTORE),
        "-storetype", "PKCS12",
        "-alias", KEY_ALIAS,
        "-keyalg", "RSA",
        "-keysize", "2048",
        "-validity", "10000",
        "-storepass", KEY_PASS,
        "-keypass", KEY_PASS,
        "-dname", "CN=GEM Index Beta, OU=Beta, O=GemMiner, L=Local, ST=Local, C=US",
    ])
    print(f"Created beta signing key: {KEYSTORE}")


def main():
    sdk = find_sdk_root()
    java_bin = find_java_bin()
    build_tools = find_build_tools(sdk)
    android_jar = find_android_jar(sdk)
    java = tool(java_bin, "java")
    javac = tool(java_bin, "javac")
    keytool = tool(java_bin, "keytool")
    aapt2 = tool(build_tools, "aapt2")
    zipalign = tool(build_tools, "zipalign")
    d8_jar = build_tools / "lib" / "d8.jar"
    apksigner_jar = build_tools / "lib" / "apksigner.jar"

    version_name = check_app_version()
    print("Staging web assets and launcher icons...")
    stage_assets()

    res_zip = BUILD_DIR / "compiled_res.zip"
    unaligned_apk = BUILD_DIR / "base-unaligned.apk"
    aligned_apk = BUILD_DIR / "base-aligned.apk"
    classes_dir = BUILD_DIR / "classes"
    dex_dir = BUILD_DIR / "dex"
    classes_dir.mkdir(parents=True)
    dex_dir.mkdir(parents=True)

    print("Compiling Android resources...")
    run([aapt2, "compile", "--dir", str(BUILD_DIR / "res"), "-o", str(res_zip)])
    run([
        aapt2, "link",
        "-o", str(unaligned_apk),
        "-I", str(android_jar),
        "--manifest", str(MANIFEST),
        "--auto-add-overlay",
        "-A", str(BUILD_DIR / "assets"),
        str(res_zip),
    ])

    print("Compiling Java...")
    java_sources = [str(p) for p in sorted(JAVA_SRC_DIR.rglob("*.java"))]
    if not java_sources:
        raise SystemExit(f"No Java sources found under {JAVA_SRC_DIR}")
    run([
        javac,
        "--release", "8",
        "-encoding", "UTF-8",
        "-classpath", str(android_jar),
        "-d", str(classes_dir),
        *java_sources,
    ])

    print("Converting to DEX...")
    class_files = [str(p) for p in sorted(classes_dir.rglob("*.class"))]
    run([
        java, "-cp", str(d8_jar), "com.android.tools.r8.D8",
        "--release",
        "--min-api", "24",
        "--lib", str(android_jar),
        "--output", str(dex_dir),
        *class_files,
    ])

    with zipfile.ZipFile(unaligned_apk, "a", compression=zipfile.ZIP_DEFLATED) as apk_zip:
        apk_zip.write(dex_dir / "classes.dex", "classes.dex")

    print("Aligning and signing APK...")
    run([zipalign, "-f", "-p", "4", str(unaligned_apk), str(aligned_apk)])
    ensure_keystore(keytool)
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    out_apk = DIST_DIR / f"GEM-Index-{version_name}.apk"
    run([
        java, "-jar", str(apksigner_jar), "sign",
        "--ks", str(KEYSTORE),
        "--ks-key-alias", KEY_ALIAS,
        "--ks-pass", "pass:" + KEY_PASS,
        "--key-pass", "pass:" + KEY_PASS,
        "--v4-signing-enabled", "false",
        "--out", str(out_apk),
        str(aligned_apk),
    ])

    verify = run([java, "-jar", str(apksigner_jar), "verify", "--verbose", "--print-certs", str(out_apk)], capture=True)
    run([zipalign, "-c", "4", str(out_apk)])
    badging = run([aapt2, "dump", "badging", str(out_apk)], capture=True)

    print(verify.strip())
    for line in badging.splitlines():
        if line.startswith(("package:", "sdkVersion:", "targetSdkVersion:", "application-label:", "launchable-activity:")):
            print(line)
    size_mib = out_apk.stat().st_size / (1024 * 1024)
    print(f"APK: {out_apk} ({size_mib:.1f} MiB)")


if __name__ == "__main__":
    main()
