# GEM Index

GEM Index is a local companion for **Granado Espada M**. It browses items, monsters, heroes, field bosses, maps, spawn data, crafting, equipment sets, enhancement steps and a farm finder from local PatchTable-derived data.

- Repository: <https://github.com/banhpi/gemindex>
- Releases: <https://github.com/banhpi/gemindex/releases>

## Download

Get both builds from the [latest release](https://github.com/banhpi/gemindex/releases/latest):

- **Android:** `GEM-Index-<version>.apk` (Android 7.0+). Version 1.0.0 uses versionCode 8 and app name **GEM Index**.
- **Windows:** `GEM-Index-Setup-<version>.exe` (Windows 10/11 x64 installer). Version 1.0.0 is the current build.

## Update button

Both builds have an **Update** button in the top bar. It checks the latest public release in this repository (`banhpi/gemindex`) and picks the asset for the platform in use:

- **Android:** downloads the latest `.apk`, verifies its size and SHA-256 digest when GitHub provides one, then opens the Android installer. Android asks for install permission the first time.
- **Windows:** downloads the latest `.exe` installer to the Downloads folder, verifies its size and SHA-256 digest when GitHub provides one, then opens the installer and closes the app so the update can finish.
- The dialog shows the current and latest version, release notes, download progress and an install action. If the installed version is current, it says so.

To publish an update, bump `version` in `package.json` and `versionCode` / `versionName` in `android/AndroidManifest.xml`, build both files, then publish a GitHub release with a higher tag (for example `v1.0.1`) and attach the `.apk` and `.exe`. Use `<platform>` matching asset names.

## Windows requirements

- Windows 10/11 x64.
- Python 3 with `fastapi`, `uvicorn` and `python-multipart` installed (see `requirements.txt`) and available as `python`, `python3` or `py`.
- The packaged app starts its own local backend from the bundled files in `resources/app` and serves the UI on `http://127.0.0.1:8000`. Set `GEM_INDEX_PORT` to use a different port. If a GEM Index server is already running on that port, the app reuses it.
- Install Python dependencies with `python -m pip install -r requirements.txt`.

## Run from source

```text
python -m uvicorn server:app --host 127.0.0.1 --port 8000   # Web UI only
npm install                                                 # Electron dependencies
npm start                                                   # Desktop app
npm run dist                                                # Build dist/GEM-Index-Setup-<version>.exe
python android/build_apk.py                                 # Build dist/GEM-Index-<version>.apk
```

The APK build needs Android SDK build-tools, an Android platform jar and Java. The Android signing key is expected at `android/keystore/gem-index-beta.p12` and is not committed. Keep the same signing key so Android updates install over older builds.

## Tests

```text
for f in tests/test_*.js; do node "$f"; done
python -m pytest -q tests/test_k87_farm_finder_web.py tests/test_k88_field_bosses_web.py tests/test_k89_crafted_items_web.py
```

The main update coverage is in `tests/test_app_update.js` (version comparison, APK/EXE asset selection, GitHub checks, Electron download and digest checks, Android bridge callbacks, and modal state).

## Notes

- Packaged builds (`dist/`), raw research data and signing keys are excluded from git by `.gitignore`.
- On Windows and the web UI, collection state is saved to local `user_state.json` next to the backend. On Android it is saved locally in the app.
- Data files under `data/` are derived from local game data. No game binaries are included.
