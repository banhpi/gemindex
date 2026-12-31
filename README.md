# GEM Index

GEM Index is a local companion for **Granado Espada M**. It browses items, monsters, heroes, field bosses, maps, spawn data, crafting, equipment sets, enhancement steps and a farm finder from local PatchTable-derived data.

- Repository: <https://github.com/banhpi/gemindex>
- Releases: <https://github.com/banhpi/gemindex/releases>

## Download

Get both builds from the [latest release](https://github.com/banhpi/gemindex/releases/latest):

- **Android:** `GEM-Index-<version>.apk` (Android 7.0+, app name **GEM Index**). The Android version code is generated from the app version.
- **Windows:** `GEM-Index-Setup-<version>.exe` (Windows 10/11 x64 installer).
- Both builds show the current version in the top bar and footer, and in the Update dialog.

## Update button

Both builds have an **Update** button in the top bar. It checks the latest public release in this repository (`banhpi/gemindex`) and picks the asset for the platform in use:

- **Android:** downloads the latest `.apk`, verifies its size and SHA-256 digest when GitHub provides one, then opens the Android installer. Android asks for install permission the first time.
- **Windows:** downloads the latest `.exe` installer to the Downloads folder, verifies its size and SHA-256 digest when GitHub provides one, then opens the installer and closes the app so the update can finish.
- The dialog shows the current and latest version, release notes, download progress and an install action. If the installed version is current, it says so.

To publish an update, edit only `version` in `package.json`, then run `python tools/sync_app_version.py`. Use a stable `major.minor.patch` version with minor and patch from 0 to 99 (for example `1.2.0`). The script updates `package-lock.json`, the Android manifest (`versionName` and a `versionCode` generated as `major * 10000 + minor * 100 + patch`), the `app-version` meta tag and `data-app-version` labels in `static/index.html`, and the fallback version strings in `static/js/app.js`, `electron/preload.js` and `MainActivity.java`. Run `python tools/sync_app_version.py --check` to confirm they match. `npm run dist` and `python android/build_apk.py` also stop when the files do not match. Build both files, then publish a GitHub release with a higher tag (for example `v1.1.1`) and attach the `.apk` and `.exe`. Use `<platform>` matching asset names.

## Windows requirements

- Windows 10/11 x64.
- The Windows installer includes its own Python runtime (CPython 3.12.16 plus the pinned packages in `tools/requirements_windows.txt`, checked against `requirements.txt`), so users do not need Python installed. The packaged app starts its own local backend with that runtime from `resources/python` and the bundled files in `resources/app`, then serves the UI on `http://127.0.0.1:8000`. Set `GEM_INDEX_PORT` to use a different port. Set `GEM_INDEX_STATE_FILE` to use a different state file. If a GEM Index server is already running on that port, the app reuses it.
- If `PYTHON` is set, the app tries that interpreter first. Otherwise it tries the bundled runtime, then the project `.venv`, then `python`, `python3` and `py`. The bundled runtime ignores host `PYTHONPATH`, `PYTHONHOME` and user site packages, so another Python install cannot change its packages.
- Source runs (`npm start`, `npm run backend`, web UI) still need Python 3 with `fastapi`, `uvicorn` and `python-multipart` installed (see `requirements.txt`) and available as `python`, `python3` or `py`.
- Install Python dependencies with `python -m pip install -r requirements.txt`.

## Run from source

```text
python -m uvicorn server:app --host 127.0.0.1 --port 8000   # Web UI only
npm install                                                 # Electron dependencies
npm start                                                   # Desktop app
npm run dist                                                # Build dist/GEM-Index-Setup-<version>.exe (bundles Python)
python android/build_apk.py                                 # Build dist/GEM-Index-<version>.apk
```

`npm run dist` first runs `tools/prepare_windows_python.py`. It downloads the pinned `python-build-standalone` CPython 3.12.16 archive for Windows x64 into `build/python-runtime`, installs the exact packages in `tools/requirements_windows.txt` with `--no-deps`, checks the installed versions and removes unused build-only parts (Tk/tcl, pip, headers, ensurepip, venv support). Keep the direct pins in `tools/requirements_windows.txt` in sync with `requirements.txt`; the script stops with an error when they differ. The download needs internet on the first run; later builds reuse the runtime while `requirements.txt`, the lock file and the pinned release do not change. The folder is ignored by git. Run `python tools/prepare_windows_python.py --force` to rebuild it, and run it on Windows because it executes the bundled `python.exe` to install packages.

The APK build needs Android SDK build-tools, an Android platform jar and Java. The Android signing key is expected at `android/keystore/gem-index-beta.p12` and is not committed. Keep the same signing key so Android updates install over older builds.

## Tests and checks

Install the test tools (the app dependencies plus pytest, Pillow and httpx):

```text
python -m pip install -r requirements-dev.txt
```

Run all test suites (every `tests/test_*.js` file and pytest on `tests/` plus `tools/test_*.py`):

```text
npm test
```

Or run one side only:

```text
python tools/run_tests.py --js
python tools/run_tests.py --python
```

GitHub Actions runs these commands on every push and pull request (`.github/workflows/tests.yml`). Tests that compare rebuilt data with `PatchTable_latest.bin` skip when that local-only file (or `data/probes/patchtable_full_keys.json`) is absent, so a clean checkout passes.

The main update coverage is in `tests/test_app_update.js` (version comparison, APK/EXE asset selection, GitHub checks, Electron download and digest checks, Android bridge callbacks, and modal state).

### Release smoke test

The release smoke workflow (`.github/workflows/release-smoke.yml`) runs on `v*` tags and on manual dispatch. It builds both packages and runs:

```text
npm run dist
python tools/release_smoke.py windows
python android/build_apk.py
python tools/release_smoke.py android
python tools/release_smoke.py android-device
```

- `tools/release_smoke.py windows` inspects the installer payload with 7-Zip (app files, bundled Python runtime and current `server.py`, `index.html`, `app.js`), checks the packaged files, starts `GemMiner Companion.exe` with a PATH that has no Python install, and verifies the bundled backend path, main HTTP routes, saved collection state and the app window title.
- `tools/release_smoke.py android` checks the APK manifest, signature and alignment, compares the bundled web and data files with the source tree, and runs the Android bridge flows (state API, collection API, update callbacks and Back button) with the bridge script extracted from the APK (`tools/android_flow_smoke.js`).
- `tools/release_smoke.py android-device [--serial SERIAL]` installs the APK on a connected Android device or emulator, checks the real WebView page load, checks that Back on Home exits to the launcher, opens the Items section, and checks Back from the section returns Home before the next Back exits. The workflow runs this stage on an Android emulator on `ubuntu-latest`.

## Notes

- Packaged builds (`dist/`), the prepared Windows Python runtime (`build/python-runtime/`), raw research data and signing keys are excluded from git by `.gitignore`.
- The standalone PatchTable content updater (`updater/`, `start_updater.bat`) is not included in release builds for this version. The in-app and Windows release updater that installs a new app version stays included.
- On the Windows desktop app, collection state is saved in the Electron user-data folder (`user_state.json`), so installer updates and read-only install folders cannot lose it. An older `resources/app/user_state.json` is copied there once on first start. Web/source runs keep `user_state.json` next to `server.py`. On Android it is saved locally in the app.
- Packaged image assets use WebP (converted from PNG for size). The Windows server and Android WebView also resolve older `.png` image URLs to the matching `.webp` file. Byte-identical WebP copies are stored once in staged packages and every original URL is resolved through `image_aliases.json`. Dev-only map sample images under `static/images/maps/_samples/` and `_sample_candidates.png` stay in the repo for research but are excluded from the Windows installer and APK.
- Data files under `data/` are derived from local game data. No game binaries are included.
