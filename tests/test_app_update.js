// Tests for the GEM Index update feature (shared core, Electron updater,
// Android packaging hooks and update modal UI).
// Run: node tests/test_app_update.js
"use strict";

const assert = require("assert");
const crypto = require("crypto");
const fs = require("fs");
const os = require("os");
const path = require("path");
const vm = require("vm");

const ROOT = path.resolve(__dirname, "..");
const core = require(path.join(ROOT, "static", "js", "update-core.js"));
const update = require(path.join(ROOT, "electron", "update.js"));
const APP_JS = fs.readFileSync(path.join(ROOT, "static", "js", "app.js"), "utf8");
const INDEX_HTML = fs.readFileSync(path.join(ROOT, "static", "index.html"), "utf8");
const CSS = fs.readFileSync(path.join(ROOT, "static", "css", "styles.css"), "utf8");
const MANIFEST = fs.readFileSync(path.join(ROOT, "android", "AndroidManifest.xml"), "utf8");
const BUILD_APK = fs.readFileSync(path.join(ROOT, "android", "build_apk.py"), "utf8");
const MAIN_JAVA = fs.readFileSync(path.join(ROOT, "android", "java", "com", "ian", "gemindex", "MainActivity.java"), "utf8");
const APK_PROVIDER = fs.readFileSync(path.join(ROOT, "android", "java", "com", "ian", "gemindex", "ApkProvider.java"), "utf8");
const MAIN_JS = fs.readFileSync(path.join(ROOT, "electron", "main.js"), "utf8");
const PRELOAD_JS = fs.readFileSync(path.join(ROOT, "electron", "preload.js"), "utf8");
const PACKAGE_JSON = JSON.parse(fs.readFileSync(path.join(ROOT, "package.json"), "utf8"));
const BRIDGE_JS = fs.readFileSync(path.join(ROOT, "android", "android-bridge.js"), "utf8");
const EXE_DIGEST = "sha256:" + "a".repeat(64);
const APK_DIGEST = "sha256:" + "b".repeat(64);

let passed = 0;
let failed = 0;
async function test(name, fn) {
  try {
    await fn();
    passed++;
  } catch (error) {
    failed++;
    console.error("FAIL: " + name + " - " + (error && error.message ? error.message : error));
  }
}

function releaseFixture(overrides = {}) {
  return {
    tag_name: "v2.0.0",
    name: "GEM Index 2.0.0",
    body: "## What is new\n- Added the update button.\n- Fixed map notes.",
    html_url: "https://github.com/banhpi/gemindex/releases/tag/v2.0.0",
    published_at: "2026-12-26T10:00:00Z",
    prerelease: false,
    assets: [
      {
        name: "GEM-Index-2.0.0.apk",
        size: 116000000,
        content_type: "application/vnd.android.package-archive",
        digest: APK_DIGEST,
        browser_download_url: "https://github.com/banhpi/gemindex/releases/download/v2.0.0/GEM-Index-2.0.0.apk",
      },
      {
        name: "GEM-Index-Setup-2.0.0.exe",
        size: 145000000,
        content_type: "application/octet-stream",
        digest: EXE_DIGEST,
        browser_download_url: "https://github.com/banhpi/gemindex/releases/download/v2.0.0/GEM-Index-Setup-2.0.0.exe",
      },
      {
        name: "GEM-Index-Setup-2.0.0.exe.blockmap",
        size: 200000,
        browser_download_url: "https://github.com/banhpi/gemindex/releases/download/v2.0.0/GEM-Index-Setup-2.0.0.exe.blockmap",
      },
      {
        name: "latest.yml",
        size: 900,
        browser_download_url: "https://github.com/banhpi/gemindex/releases/download/v2.0.0/latest.yml",
      },
    ],
    ...overrides,
  };
}

(async () => {
  await test("version comparison handles release and beta tags", () => {
    assert.strictEqual(core.compareVersions("1.0.0", "1.0.0"), 0);
    assert.strictEqual(core.compareVersions("v1.0.0", "1.0.0"), 0);
    assert.strictEqual(core.compareVersions("1.0.0", "1.0.0-beta.6"), 1);
    assert.strictEqual(core.compareVersions("1.0.0-beta.6", "1.0.0-beta.5"), 1);
    assert.strictEqual(core.compareVersions("1.0.1", "1.0.0"), 1);
    assert.strictEqual(core.compareVersions("1.10.0", "1.9.9"), 1);
    assert.strictEqual(core.isNewerVersion("1.0.0-beta.6", "1.0.0"), true);
    assert.strictEqual(core.isNewerVersion("1.0.0", "1.0.0"), false);
    assert.strictEqual(core.isNewerVersion("2.0.0", "1.9.9"), false);
    assert.strictEqual(core.parseVersion("not-a-version"), null);
    assert.throws(() => core.compareVersions("not-a-version", "1.0.0"), /Invalid version/);
  });

  await test("platform asset selection picks APK for Android and installer EXE for Windows", () => {
    const assets = releaseFixture().assets;
    const apk = core.pickAsset(assets, "android");
    assert.strictEqual(apk.name, "GEM-Index-2.0.0.apk");
    assert.ok(apk.downloadUrl.endsWith(".apk"));
    const exe = core.pickAsset(assets, "windows");
    assert.strictEqual(exe.name, "GEM-Index-Setup-2.0.0.exe");
    assert.strictEqual(exe.digest, EXE_DIGEST);
    assert.strictEqual(apk.digest, APK_DIGEST);
    assert.ok(!exe.name.endsWith(".blockmap"));
    assert.strictEqual(core.pickAsset([{ name: "GEM-Index.apk", browser_download_url: "https://github.com/x/y" }], "windows"), null);
    assert.strictEqual(core.pickAsset([{ name: "GEM-Index-Setup.exe", browser_download_url: "https://github.com/x/y" }], "android"), null);
    assert.strictEqual(core.pickAsset([], "android"), null);
  });

  await test("evaluateRelease reports update state per platform", () => {
    const release = releaseFixture();
    const oldAndroid = core.evaluateRelease("1.0.0-beta.6", release, "android");
    assert.strictEqual(oldAndroid.updateAvailable, true);
    assert.strictEqual(oldAndroid.currentVersion, "1.0.0-beta.6");
    assert.strictEqual(oldAndroid.release.version, "2.0.0");
    assert.strictEqual(oldAndroid.asset.name, "GEM-Index-2.0.0.apk");
    const oldWindows = core.evaluateRelease("1.0.0", release, "windows");
    assert.strictEqual(oldWindows.updateAvailable, true);
    assert.strictEqual(oldWindows.asset.name, "GEM-Index-Setup-2.0.0.exe");
    const current = core.evaluateRelease("2.0.0", release, "windows");
    assert.strictEqual(current.updateAvailable, false);
    const noRelease = core.evaluateRelease("1.0.0", null, "android");
    assert.strictEqual(noRelease.release, null);
    assert.strictEqual(noRelease.updateAvailable, false);
    assert.throws(() => core.evaluateRelease("", release, "android"), /not valid/);
    assert.throws(() => core.evaluateRelease("1.0.0", releaseFixture({ tag_name: "nightly" }), "android"), /invalid version tag/);
  });

  await test("release without the platform asset is reported with a null asset", () => {
    const onlyApk = releaseFixture({ assets: [releaseFixture().assets[0]] });
    const win = core.evaluateRelease("1.0.0", onlyApk, "windows");
    assert.strictEqual(win.updateAvailable, true);
    assert.strictEqual(win.release.version, "2.0.0");
    assert.strictEqual(win.asset, null);
  });

  await test("fetchLatestRelease handles success, no release, rate limits, errors and network failure", async () => {
    const calls = [];
    const okFetch = async (url, options) => {
      calls.push({ url, options });
      return new Response(JSON.stringify(releaseFixture()), { status: 200, headers: { "content-type": "application/json" } });
    };
    const release = await core.fetchLatestRelease({ fetchImpl: okFetch, userAgent: "Test-Agent" });
    assert.strictEqual(release.tag_name, "v2.0.0");
    assert.strictEqual(calls[0].url, "https://api.github.com/repos/banhpi/gemindex/releases/latest");
    assert.strictEqual(calls[0].options.headers["User-Agent"], "Test-Agent");
    assert.strictEqual(calls[0].options.headers.Accept, "application/vnd.github+json");

    assert.strictEqual(await core.fetchLatestRelease({ fetchImpl: async () => new Response("{}", { status: 404 }) }), null);
    await assert.rejects(() => core.fetchLatestRelease({ fetchImpl: async () => new Response("{}", { status: 403 }) }), /rate limit/);
    await assert.rejects(() => core.fetchLatestRelease({ fetchImpl: async () => new Response("{}", { status: 500 }) }), /HTTP 500/);
    await assert.rejects(() => core.fetchLatestRelease({ fetchImpl: async () => { throw new Error("offline"); } }), /Could not reach GitHub/);
    await assert.rejects(() => core.fetchLatestRelease({ fetchImpl: async () => { const e = new Error("aborted"); e.name = "AbortError"; throw e; } }), /timed out/);
  });

  await test("asset URL validation only accepts this repo's release assets for the right platform", () => {
    const apkUrl = "https://github.com/banhpi/gemindex/releases/download/v2.0.0/GEM-Index-2.0.0.apk";
    const exeUrl = "https://github.com/banhpi/gemindex/releases/download/v2.0.0/GEM-Index-Setup-2.0.0.exe";
    assert.strictEqual(core.validateAssetUrl(apkUrl, "android"), apkUrl);
    assert.strictEqual(core.validateAssetUrl(exeUrl, "windows"), exeUrl);
    assert.throws(() => core.validateAssetUrl(exeUrl, "android"), /not a \.apk/);
    assert.throws(() => core.validateAssetUrl("https://github.com/other/repo/releases/download/v1/app.exe", "windows"), /not from the GEM Index/);
    assert.throws(() => core.validateAssetUrl("http://github.com/banhpi/gemindex/releases/download/v1/app.exe", "windows"), /not from the GEM Index/);
    assert.throws(() => core.validateAssetUrl("https://example.com/app.exe", "windows"), /not from the GEM Index/);
    assert.throws(() => core.validateAssetUrl("", "windows"), /not valid/);
  });

  await test("Electron checkForUpdates asks GitHub and returns the Windows installer", async () => {
    let captured = null;
    const result = await update.checkForUpdates({
      currentVersion: "1.0.0",
      fetchImpl: async (url, options) => {
        captured = { url, options };
        return new Response(JSON.stringify(releaseFixture()), { status: 200 });
      },
    });
    assert.strictEqual(captured.url, core.RELEASE_API_URL);
    assert.strictEqual(captured.options.headers["User-Agent"], "GEM-Index-Windows");
    assert.strictEqual(result.platform, "windows");
    assert.strictEqual(result.updateAvailable, true);
    assert.strictEqual(result.asset.name, "GEM-Index-Setup-2.0.0.exe");
  });

  await test("Electron downloadUpdate streams the installer to disk with progress and rejects bad URLs", async () => {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "gemindex-update-"));
    try {
      const payload = Buffer.from("installer-bytes-here");
      const payloadDigest = "sha256:" + crypto.createHash("sha256").update(payload).digest("hex");
      const progress = [];
      const result = await update.downloadUpdate(
        {
          name: "GEM-Index-Setup-2.0.0.exe",
          size: payload.length,
          digest: payloadDigest,
          downloadUrl: "https://github.com/banhpi/gemindex/releases/download/v2.0.0/GEM-Index-Setup-2.0.0.exe",
        },
        {
          destDir: tmp,
          onProgress: (p) => progress.push(p),
          fetchImpl: async () => new Response(payload, { status: 200, headers: { "content-length": String(payload.length) } }),
        }
      );
      assert.strictEqual(result.fileName, "GEM-Index-Setup-2.0.0.exe");
      assert.strictEqual(result.size, payload.length);
      assert.strictEqual(fs.readFileSync(result.path, "utf8"), payload.toString());
      assert.ok(progress.length >= 1);
      assert.strictEqual(progress[progress.length - 1].received, payload.length);
      assert.deepStrictEqual(fs.readdirSync(tmp), ["GEM-Index-Setup-2.0.0.exe"]);

      await assert.rejects(
        () => update.downloadUpdate(
          { name: "GEM-Index-Setup-2.0.0.exe", size: payload.length, digest: "sha256:" + "c".repeat(64), downloadUrl: "https://github.com/banhpi/gemindex/releases/download/v2.0.0/GEM-Index-Setup-2.0.0.exe" },
          { destDir: tmp, fetchImpl: async () => new Response(payload, { status: 200, headers: { "content-length": String(payload.length) } }) }
        ),
        /failed verification/
      );
      assert.deepStrictEqual(fs.readdirSync(tmp), ["GEM-Index-Setup-2.0.0.exe"], "a failed hash check leaves no partial file");
      await assert.rejects(
        () => update.downloadUpdate(
          { name: "GEM-Index-Setup-2.0.0.exe", size: payload.length + 1, digest: payloadDigest, downloadUrl: "https://github.com/banhpi/gemindex/releases/download/v2.0.0/GEM-Index-Setup-2.0.0.exe" },
          { destDir: tmp, fetchImpl: async () => new Response(payload, { status: 200, headers: { "content-length": String(payload.length) } }) }
        ),
        /size does not match/
      );
      assert.strictEqual(update.normalizeSha256("SHA256:" + "A".repeat(64)), "a".repeat(64));
      assert.strictEqual(update.normalizeSha256("bad"), "");
      assert.strictEqual(update.isAllowedInstallerPath(path.join(tmp, "GEM-Index-Setup-2.0.0.exe"), tmp), true);
      assert.strictEqual(update.isAllowedInstallerPath(path.join(tmp, "..", "evil.exe"), tmp), false);
      assert.strictEqual(update.isAllowedInstallerPath(path.join(tmp, "..", "Other", "evil.exe"), tmp), false);
      assert.strictEqual(update.isAllowedInstallerPath(path.join(tmp, "notes.txt"), tmp), false);
      assert.strictEqual(update.isAllowedInstallerPath(tmp, tmp), false);
      await assert.rejects(
        () => update.downloadUpdate({ name: "bad.exe", downloadUrl: "https://example.com/bad.exe" }, { destDir: tmp, fetchImpl: async () => new Response("x") }),
        /not from the GEM Index/
      );
      await assert.rejects(
        () => update.downloadUpdate(
          { name: "GEM-Index-Setup-2.0.0.exe", downloadUrl: "https://github.com/banhpi/gemindex/releases/download/v2.0.0/GEM-Index-Setup-2.0.0.exe" },
          { destDir: tmp, fetchImpl: async () => new Response("missing", { status: 404 }) }
        ),
        /HTTP 404/
      );
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  });

  await test("Electron downloadUpdate times out stalled requests and cleans partial files", async () => {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "gemindex-update-timeout-"));
    const asset = {
      name: "GEM-Index-Setup-2.0.0.exe",
      size: 100,
      downloadUrl: "https://github.com/banhpi/gemindex/releases/download/v2.0.0/GEM-Index-Setup-2.0.0.exe",
    };
    try {
      await assert.rejects(
        () => update.downloadUpdate(asset, {
          destDir: tmp,
          timeoutMs: 40,
          fetchImpl: (_url, options) => new Promise((_resolve, reject) => {
            options.signal.addEventListener("abort", () => {
              const error = new Error("aborted");
              error.name = "AbortError";
              reject(error);
            });
          }),
        }),
        /timed out/
      );
      assert.deepStrictEqual(fs.readdirSync(tmp), []);
      await assert.rejects(
        () => update.downloadUpdate(asset, {
          destDir: tmp,
          timeoutMs: 40,
          fetchImpl: async () => new Response(new ReadableStream({ start() {} }), {
            status: 200,
            headers: { "content-length": "100" },
          }),
        }),
        /timed out/
      );
      assert.deepStrictEqual(fs.readdirSync(tmp), [], "timed-out download removes the partial file");
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  });

  await test("packaged version and artifact names are consistent", () => {
    assert.match(PACKAGE_JSON.version, /^\d+\.\d+\.\d+$/, "package.json has a release version");
    const [major, minor, patch] = PACKAGE_JSON.version.split(".").map(Number);
    const expectedVersionCode = String(major * 10000 + minor * 100 + patch);
    assert.ok(PACKAGE_JSON.scripts.predist.includes("python tools/sync_app_version.py --check"), "Windows build checks the version copies");
    assert.strictEqual(PACKAGE_JSON.build.artifactName, "GEM-Index-Setup-${version}.${ext}");
    assert.strictEqual(PACKAGE_JSON.build.asar, false, "packaged backend files must be loose so Python can read them");
    assert.ok(PACKAGE_JSON.build.files.includes("boss_icons/**/*") && PACKAGE_JSON.build.files.includes("loot_icons/**/*"));
    assert.ok(PACKAGE_JSON.build.files.includes("data/research/k84_hero_details_pipeline/web/k84_hero_details_web.json"));
    assert.ok(!PACKAGE_JSON.build.files.includes("data/**/*"), "unused research and rollback data must stay out of the installer");
    assert.ok(MANIFEST.includes('android:versionCode="' + expectedVersionCode + '"'), "Android versionCode is derived from package.json version");
    assert.ok(MANIFEST.includes('android:versionName="' + PACKAGE_JSON.version + '"'), "Android versionName matches package.json");
    assert.ok(!MANIFEST.includes("1.0.0-beta"));
    assert.ok(INDEX_HTML.includes('<meta name="app-version" content="' + PACKAGE_JSON.version + '" />'), "index meta version matches package.json");
    assert.strictEqual(
      INDEX_HTML.split("<span data-app-version>" + PACKAGE_JSON.version + "</span>").length - 1,
      2,
      "header and footer carry the version label"
    );
    assert.ok(APP_JS.includes('String(text || "' + PACKAGE_JSON.version + '")'), "web version fallback matches package.json");
    assert.ok(PRELOAD_JS.includes("let version = '" + PACKAGE_JSON.version + "';"), "preload fallback matches package.json");
    assert.ok(MAIN_JAVA.includes('private static final String APP_VERSION_FALLBACK = "' + PACKAGE_JSON.version + '";'), "Android version fallback matches package.json");
    assert.ok(MAIN_JAVA.includes("return version != null ? version : APP_VERSION_FALLBACK;"));
    assert.ok(MAIN_JAVA.includes("return APP_VERSION_FALLBACK;"));
    assert.ok(MANIFEST.includes("android.permission.INTERNET"));
    assert.ok(MANIFEST.includes("android.permission.REQUEST_INSTALL_PACKAGES"));
    assert.ok(MANIFEST.includes('android:name=".ApkProvider"'));
    assert.ok(MANIFEST.includes('android:label="GEM Index"'));
    assert.ok(!CSS.includes("GEM Index Beta"));
    assert.ok(INDEX_HTML.includes('id="update-btn"'));
    assert.ok(INDEX_HTML.includes("data-act=\"check-update\""));
    assert.ok(INDEX_HTML.includes('<script src="static/js/update-core.js?v=35"></script>'));
    assert.ok(INDEX_HTML.indexOf("update-core.js") < INDEX_HTML.indexOf("static/js/app.js"));
    assert.ok(INDEX_HTML.includes("styles.css?v=51"));
    assert.ok(INDEX_HTML.includes('<script src="static/js/app.js?v=58"></script>'));
    assert.ok(CSS.includes(".update-chip") && CSS.includes(".modal-panel--update") && CSS.includes(".update-notes"));
  });

  await test("Android bridge, manifest and build script contain the APK update flow", () => {
    assert.ok(MAIN_JAVA.includes("https://api.github.com/repos/banhpi/gemindex/releases/latest"));
    assert.ok(MAIN_JAVA.includes("https://github.com/banhpi/gemindex/releases/download/"));
    assert.ok(MAIN_JAVA.includes("public void checkUpdate(final String callbackId)"));
    assert.ok(MAIN_JAVA.includes("public void downloadUpdate(final String assetUrl, final String assetName, final String expectedSizeText, final String expectedDigest, final String callbackId)"));
    assert.ok(MAIN_JAVA.includes("MessageDigest.getInstance(\"SHA-256\")"));
    assert.ok(MAIN_JAVA.includes("Update file failed verification. Try again."));
    assert.ok(MAIN_JS.includes("process.env.GEM_INDEX_PORT") && MAIN_JS.includes("update.isAllowedInstallerPath"));
    assert.ok(MAIN_JAVA.includes("public String installUpdate()"));
    assert.ok(MAIN_JAVA.includes("installIntent.resolveActivity(getPackageManager())"));
    assert.ok(MAIN_JAVA.includes("Intent.ACTION_VIEW") && MAIN_JAVA.includes("External link launch failed"));
    assert.ok(MAIN_JAVA.includes("AtomicBoolean") && MAIN_JAVA.includes("An update is already downloading."));
    assert.ok(MAIN_JAVA.includes("KEY_STATE_CORRUPT_BACKUP"));
    assert.ok(BUILD_APK.includes("remove_build_tree") && BUILD_APK.includes("onerror=_remove_readonly"));
    assert.ok(MAIN_JAVA.includes("getVersionName()"));
    assert.ok(MAIN_JAVA.includes("ApkProvider.AUTHORITY"));
    assert.ok(APK_PROVIDER.includes("application/vnd.android.package-archive"));
    assert.ok(BUILD_APK.includes('JAVA_SRC_DIR = ANDROID_DIR / "java"'));
    assert.ok(BUILD_APK.includes('out_apk = DIST_DIR / f"GEM-Index-{version_name}.apk"'));
    assert.ok(BUILD_APK.includes("check_app_version") && BUILD_APK.includes("sync_app_version"));
    assert.ok(BUILD_APK.includes('def inject_android_bridge(index_html: str) -> str:'));
    assert.ok(BUILD_APK.includes('static/js/app\\.js(?:\\?[^"]*)?'));
    const appTags = INDEX_HTML.match(/<script src="static\/js\/app\.js(?:\?[^"]*)?"><\/script>/g) || [];
    assert.equal(appTags.length, 1, "index has one versioned app.js tag for Android bridge injection");
    assert.ok(appTags[0].includes("?v=58"));
    const bridge = BRIDGE_JS;
    assert.ok(bridge.includes("__gemAndroidUpdateRequest") && bridge.includes("__gemAndroidUpdateEvent"));
    assert.ok(MAIN_JS.includes("update:check") && MAIN_JS.includes("update:download") && MAIN_JS.includes("update:install"));
    assert.ok(MAIN_JS.includes("app.getPath('downloads')"));
    assert.ok(PRELOAD_JS.includes("checkForUpdate") && PRELOAD_JS.includes("downloadUpdate") && PRELOAD_JS.includes("installUpdate"));
  });

  await test("update button, modal state machine, download and install work for Windows runtime", async () => {
    const elements = {};
    function makeEl(id) {
      return {
        id, hidden: false, innerHTML: "", textContent: "", className: "", attrs: {}, style: {},
        setAttribute(k, v) { this.attrs[k] = String(v); },
        getAttribute(k) { return this.attrs[k] != null ? this.attrs[k] : null; },
        removeAttribute(k) { delete this.attrs[k]; },
      };
    }
    ["update-btn", "toast", "modal", "modal-panel"].forEach((id) => { elements[id] = makeEl(id); });
    elements.modal.hidden = true;
    elements["update-btn"].hidden = true;
    elements["modal-panel"].querySelector = function (selector) {
      if (selector === "#update-modal-body") return this.innerHTML.includes('id="update-modal-body"') ? {} : null;
      return { focus() {} };
    };
    const fake = {
      version: PACKAGE_JSON.version,
      calls: [],
      checkResult: null,
      progressHandler: null,
      async checkForUpdate() {
        if (this.checkResult instanceof Error) throw this.checkResult;
        return this.checkResult;
      },
      async downloadUpdate(asset) {
        this.calls.push({ method: "download", asset });
        return { ok: true, path: "C:/Users/Test/Downloads/GEM-Index-Setup-2.0.0.exe", fileName: asset.name, size: 145000000 };
      },
      async installUpdate(filePath) {
        this.calls.push({ method: "install", filePath });
        return { ok: true };
      },
      onUpdateProgress(callback) { this.progressHandler = callback; },
    };
    fake.checkResult = {
      ok: true,
      currentVersion: PACKAGE_JSON.version,
      platform: "windows",
      updateAvailable: true,
      release: {
        version: "2.0.0", tag: "v2.0.0", name: "GEM Index 2.0.0", notes: "## What is new\n- Added the update button.",
        htmlUrl: "https://github.com/banhpi/gemindex/releases/tag/v2.0.0", publishedAt: "2026-12-26T10:00:00Z",
        asset: { name: "GEM-Index-Setup-2.0.0.exe", size: 145000000, digest: EXE_DIGEST, downloadUrl: "https://github.com/banhpi/gemindex/releases/download/v2.0.0/GEM-Index-Setup-2.0.0.exe" },
      },
      asset: { name: "GEM-Index-Setup-2.0.0.exe", size: 145000000, digest: EXE_DIGEST, downloadUrl: "https://github.com/banhpi/gemindex/releases/download/v2.0.0/GEM-Index-Setup-2.0.0.exe" },
    };
    const versionNodes = [{ textContent: "", title: "", setAttribute(key, value) { if (key === "title") this.title = value; } }];
    const sandbox = {
      console,
      setTimeout: () => 0,
      clearTimeout: () => {},
      Date,
      window: { gemminer: fake, GemUpdateCore: core, scrollTo() {} },
      document: {
        activeElement: null,
        body: { style: {} },
        head: { appendChild() {} },
        addEventListener() {},
        getElementById(id) { return elements[id] || null; },
        querySelector(sel) { return sel && sel.startsWith("#") ? (elements[sel.slice(1)] || null) : null; },
        querySelectorAll(sel) { return sel === "[data-app-version]" ? versionNodes : []; },
        createElement() { return { style: {}, setAttribute() {}, appendChild() {}, remove() {}, click() {} }; },
      },
    };
    vm.createContext(sandbox);
    vm.runInContext(APP_JS, sandbox, { filename: "static/js/app.js" });
    const run = (code) => vm.runInContext(code, sandbox);

    const notesSource = JSON.stringify("## GEM Index 2.0.0\n\nFirst line with **bold** and `code`.\n### Downloads\n- **Android:** `app.apk`\n<script>alert(1)</script>");
    const notesHtml = run(`updateNotesHtml(${notesSource}, "GEM Index 2.0.0")`);
    assert.ok(notesHtml.includes("<strong>bold</strong>") && notesHtml.includes("<code>code</code>"));
    assert.ok(notesHtml.includes("update-notes-list") && notesHtml.includes("update-notes-heading"));
    assert.ok(!notesHtml.includes("GEM Index 2.0.0") && !notesHtml.includes("<script>"));
    assert.ok(notesHtml.includes("&lt;script&gt;alert(1)&lt;/script&gt;"));

    run("initVersionDisplay(); initUpdateUi();");
    assert.strictEqual(elements["update-btn"].hidden, false);
    assert.ok(elements["update-btn"].title.includes(PACKAGE_JSON.version));
    assert.strictEqual(versionNodes[0].textContent, PACKAGE_JSON.version, "Windows runtime label shows the packaged app version");
    assert.strictEqual(versionNodes[0].title, "App version " + PACKAGE_JSON.version);

    run("openUpdateModal()");
    await new Promise((resolve) => setImmediate(resolve));
    await new Promise((resolve) => setImmediate(resolve));
    assert.strictEqual(run("UPDATE_STATE.phase"), "result");
    assert.strictEqual(elements.modal.hidden, false);
    assert.ok(elements["modal-panel"].className.includes("modal-panel--update"));
    assert.ok(elements["modal-panel"].innerHTML.includes("Version 2.0.0 is available"));
    assert.ok(elements["modal-panel"].innerHTML.includes("GEM-Index-Setup-2.0.0.exe"));
    assert.ok(elements["modal-panel"].innerHTML.includes("Download update"));
    assert.ok(elements["modal-panel"].innerHTML.includes("Added the update button"));
    assert.ok(elements["modal-panel"].innerHTML.includes("update-notes-heading"));

    await run("startUpdateDownload()");
    assert.strictEqual(fake.calls[0].method, "download");
    assert.strictEqual(fake.calls[0].asset.name, "GEM-Index-Setup-2.0.0.exe");
    assert.strictEqual(fake.calls[0].asset.digest, EXE_DIGEST, "Windows runtime passes the asset digest to Electron");
    assert.strictEqual(run("UPDATE_STATE.phase"), "result");
    assert.ok(elements["modal-panel"].innerHTML.includes("Install update"));
    assert.ok(elements["modal-panel"].innerHTML.includes("Saved to C:/Users/Test/Downloads/GEM-Index-Setup-2.0.0.exe"));

    await run("startUpdateInstall()");
    assert.strictEqual(fake.calls[1].method, "install");
    assert.strictEqual(fake.calls[1].filePath, "C:/Users/Test/Downloads/GEM-Index-Setup-2.0.0.exe");
    assert.ok(elements["modal-panel"].innerHTML.includes("installer is opening"));

    fake.checkResult = {
      ok: true, currentVersion: "2.0.0", platform: "windows", updateAvailable: false,
      release: { version: "2.0.0", tag: "v2.0.0", name: "GEM Index 2.0.0", notes: "Latest build.", publishedAt: "", asset: fake.checkResult.asset },
      asset: fake.checkResult.asset,
    };
    await run("runUpdateCheck()");
    assert.ok(elements["modal-panel"].innerHTML.includes("You have the latest version (v2.0.0)"));
    assert.ok(!elements["modal-panel"].innerHTML.includes("data-act=\"update-download\""));

    fake.checkResult = new Error("Could not reach GitHub. Check your internet connection.");
    await run("runUpdateCheck()");
    assert.strictEqual(run("UPDATE_STATE.phase"), "error");
    assert.ok(elements["modal-panel"].innerHTML.includes("Could not reach GitHub"));
    assert.ok(elements["modal-panel"].innerHTML.includes("Try again"));

    const activeAsset = { name: "GEM-Index-Setup-2.0.0.exe", size: 145000000, digest: EXE_DIGEST, downloadUrl: "https://github.com/banhpi/gemindex/releases/download/v2.0.0/GEM-Index-Setup-2.0.0.exe" };
    const activeResult = {
      updateAvailable: true, currentVersion: "1.0.0",
      release: { version: "2.0.0", tag: "v2.0.0", name: "GEM Index 2.0.0", notes: "Latest build.", publishedAt: "", asset: activeAsset },
      asset: activeAsset,
    };
    run(`UPDATE_STATE.result = ${JSON.stringify(activeResult)}; UPDATE_STATE.currentVersion = "1.0.0"; UPDATE_STATE.phase = "downloading"; UPDATE_STATE.progress = { received: 5, total: 10 }; UPDATE_STATE.error = ""; UPDATE_STATE.notice = "";`);
    run("openUpdateModal()");
    assert.strictEqual(run("UPDATE_STATE.phase"), "downloading", "reopening the modal keeps an active download");
    assert.ok(elements["modal-panel"].innerHTML.includes("Downloading GEM-Index-Setup-2.0.0.exe"));
  });

  await test("Web runtime checks GitHub and offers a direct installer download", async () => {
    const release = releaseFixture();
    let fetchCalls = 0;
    const versionNodes = [{ textContent: "", title: "", setAttribute(key, value) { if (key === "title") this.title = value; } }];
    const sandbox = {
      console,
      setTimeout: () => 0,
      clearTimeout: () => {},
      Date,
      navigator: { userAgent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64)" },
      fetch: async (url) => {
        fetchCalls++;
        assert.ok(String(url).includes("/releases/latest"));
        return { ok: true, status: 200, json: async () => release };
      },
      window: { GemUpdateCore: core, scrollTo() {} },
      document: {
        activeElement: null,
        body: { style: {} },
        head: { appendChild() {} },
        addEventListener() {},
        getElementById() { return null; },
        querySelector(sel) {
          if (sel === 'meta[name="app-version"]') return { getAttribute: (k) => (k === "content" ? PACKAGE_JSON.version : "") };
          return null;
        },
        querySelectorAll(sel) { return sel === "[data-app-version]" ? versionNodes : []; },
        createElement() { return { style: {}, setAttribute() {}, appendChild() {}, remove() {}, click() {} }; },
      },
    };
    vm.createContext(sandbox);
    vm.runInContext(APP_JS, sandbox, { filename: "static/js/app.js" });
    const run = (code) => vm.runInContext(code, sandbox);
    assert.ok(INDEX_HTML.includes('<meta name="app-version" content="' + PACKAGE_JSON.version + '" />'), "index declares the web app version");
    const runtime = run("detectUpdateRuntime()");
    assert.ok(runtime, "web runtime is detected when fetch is available");
    assert.strictEqual(runtime.platform, "web");
    assert.strictEqual(runtime.getVersion(), PACKAGE_JSON.version);
    run("initVersionDisplay()");
    assert.strictEqual(versionNodes[0].textContent, PACKAGE_JSON.version, "header/footer version label shows the web app version");
    assert.strictEqual(versionNodes[0].title, "App version " + PACKAGE_JSON.version);
    assert.strictEqual(run('appVersionLabel({ getVersion: () => "0.0.0" })'), PACKAGE_JSON.version, "0.0.0 runtime fallback uses the meta version");
    const result = await runtime.check();
    assert.strictEqual(fetchCalls, 1);
    assert.strictEqual(result.updateAvailable, true);
    assert.strictEqual(result.asset.name, "GEM-Index-Setup-2.0.0.exe");
    assert.ok(result.asset.downloadUrl.endsWith("GEM-Index-Setup-2.0.0.exe"));
    run(`UPDATE_STATE.runtime = detectUpdateRuntime(); UPDATE_STATE.currentVersion = '${PACKAGE_JSON.version}'; UPDATE_STATE.release = null;`);
    const modalHtml = run(`(() => { UPDATE_STATE.phase = 'result'; UPDATE_STATE.result = ${JSON.stringify(result)}; return updateModalHtml(); })()`);
    assert.ok(modalHtml.includes("Web app") && modalHtml.includes("Download installer"));
    assert.ok(modalHtml.includes('href="' + result.asset.downloadUrl + '"'));
    assert.ok(!modalHtml.includes('data-act="update-download"'));
  });

  await test("Android runtime checks the repo and selects the APK asset", async () => {
    const calls = [];
    const androidRelease = releaseFixture();
    const sandbox = {
      console,
      setTimeout: () => 0,
      clearTimeout: () => {},
      Date,
      window: {
        GemUpdateCore: core,
        GemAndroid: {
          getVersionName: () => PACKAGE_JSON.version,
          installUpdate: () => JSON.stringify({ ok: false, permissionRequired: true, message: "Allow installs from GEM Index, then tap Install update again." }),
        },
        async __gemAndroidUpdateRequest(method, args, onEvent, timeoutMs) {
          calls.push({ method, args, timeoutMs });
          if (method === "checkUpdate") return { ok: true, status: 200, body: JSON.stringify(androidRelease) };
          if (method === "downloadUpdate") return { ok: true, path: "/data/user/0/com.ian.gemindex/files/updates/update.apk", fileName: args[1], bytes: 116000000 };
          return { ok: false, error: "unexpected" };
        },
        scrollTo() {},
      },
      document: {
        activeElement: null,
        body: { style: {} },
        head: { appendChild() {} },
        addEventListener() {},
        getElementById() { return null; },
        querySelector() { return null; },
        querySelectorAll(sel) { return sel === "[data-app-version]" ? androidVersionNodes : []; },
        createElement() { return { style: {}, setAttribute() {}, appendChild() {}, remove() {}, click() {} }; },
      },
    };
    const androidVersionNodes = [{ textContent: "", setAttribute() {} }];
    vm.createContext(sandbox);
    vm.runInContext(APP_JS, sandbox, { filename: "static/js/app.js" });
    const runtime = vm.runInContext("detectUpdateRuntime()", sandbox);
    assert.ok(runtime, "Android runtime is detected");
    assert.strictEqual(runtime.platform, "android");
    assert.strictEqual(runtime.getVersion(), PACKAGE_JSON.version);
    vm.runInContext("initVersionDisplay()", sandbox);
    assert.strictEqual(androidVersionNodes[0].textContent, PACKAGE_JSON.version, "Android version label shows the installed version name");
    const result = await runtime.check();
    assert.strictEqual(calls[0].method, "checkUpdate");
    assert.strictEqual(result.updateAvailable, true);
    assert.strictEqual(result.asset.name, "GEM-Index-2.0.0.apk");
    const downloaded = await runtime.download(result.asset, () => {});
    assert.strictEqual(calls[1].method, "downloadUpdate");
    assert.strictEqual(calls[1].args[0], result.asset.downloadUrl);
    assert.strictEqual(calls[1].args[1], "GEM-Index-2.0.0.apk");
    assert.strictEqual(calls[1].args[2], "116000000");
    assert.strictEqual(calls[1].args[3], "b".repeat(64), "asset digest is passed to the native downloader");
    assert.ok(calls[1].timeoutMs >= 60000);
    assert.ok(downloaded.path.endsWith("update.apk"));
    const install = await runtime.install(downloaded);
    assert.strictEqual(install.permissionRequired, true);
  });

  await test("Android bridge resolves 404, rejects errors, forwards progress and times out", async () => {
    const sandbox = {
      console,
      setTimeout,
      clearTimeout,
      URL,
      Response,
      Promise,
      fetch: async () => new Response("{}"),
      document: { getElementById() { return null; }, addEventListener() {} },
    };
    sandbox.window = sandbox;
    sandbox.GemAndroid = {
      check404(id) { setTimeout(() => sandbox.__gemAndroidUpdateEvent(id, { ok: false, status: 404, error: "GitHub returned HTTP 404." }), 0); },
      checkFail(id) { setTimeout(() => sandbox.__gemAndroidUpdateEvent(id, { ok: false, status: 500, error: "GitHub returned HTTP 500." }), 0); },
      downloadProgress(url, name, size, digest, id) {
        sandbox.__gemAndroidUpdateEvent(id, { type: "progress", received: 5, total: 10 });
        sandbox.__gemAndroidUpdateEvent(id, { ok: true, bytes: 10 });
      },
      hang() {},
    };
    vm.createContext(sandbox);
    vm.runInContext(BRIDGE_JS, sandbox, { filename: "android/android-bridge.js" });
    assert.strictEqual(typeof sandbox.__gemAndroidUpdateRequest, "function");
    const notFound = await sandbox.__gemAndroidUpdateRequest("check404", [], null, 500);
    assert.strictEqual(notFound.status, 404);
    await assert.rejects(() => sandbox.__gemAndroidUpdateRequest("checkFail", [], null, 500), /HTTP 500/);
    const progress = [];
    const done = await sandbox.__gemAndroidUpdateRequest(
      "downloadProgress",
      ["https://github.com/banhpi/gemindex/releases/download/v2.0.0/GEM-Index-2.0.0.apk", "GEM-Index-2.0.0.apk", "10", "digest"],
      (p) => progress.push(p),
      500
    );
    assert.strictEqual(done.ok, true);
    assert.strictEqual(progress.length, 1);
    assert.strictEqual(progress[0].received, 5);
    await assert.rejects(() => sandbox.__gemAndroidUpdateRequest("hang", [], null, 30), /timed out/);
  });

  console.log("\nApp update tests: " + passed + " passed, " + failed + " failed");
  process.exit(failed > 0 ? 1 : 0);
})().catch((error) => {
  console.error("Fatal test error:", error);
  process.exit(1);
});
