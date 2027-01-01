// Release smoke flows for the Android bridge: local state API, collection API,
// update callbacks and the hardware Back button.
// Usage: node tools/android_flow_smoke.js [path-to-bridge.js]
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const bridgePath = path.resolve(
  process.argv[2] || path.join(__dirname, "..", "android", "android-bridge.js")
);
const PACKAGE_VERSION = JSON.parse(
  fs.readFileSync(path.join(__dirname, "..", "package.json"), "utf8")
).version;

let passed = 0;
let failed = 0;
function check(condition, message) {
  if (condition) {
    passed++;
    return true;
  }
  failed++;
  console.error("FAIL: " + message);
  return false;
}
function checkEqual(actual, expected, message) {
  return check(
    actual === expected,
    message + " (expected " + JSON.stringify(expected) + ", got " + JSON.stringify(actual) + ")"
  );
}

const COLLECTION_OWNED_RE = /^(?:h:\d+:\d+|i:\d+:\d+|p:\d+|m:\d+:\d+:\d+)$/;
const COLLECTION_BOOKMARK_RE = /^(?:hero-group:\d+|item-group:\d+|pet:\d+|monster-group:\d+|monster:\d+:\d+)$/;
const HERO_GROW_KEY_RE = /^(?:\d+|h:\d+):[012]$/;

let stored = {
  sets: [],
  owned: [],
  collection_owned: [],
  collection_bookmarks: [],
  collection_hero_grow: [],
  changelog_seen: false,
};
const nativeCalls = [];
let activeUpdateId = null;
let activeProgress = null;

function errorJson(message) {
  return JSON.stringify({ error: message });
}

const nativeBridge = {
  getState() {
    nativeCalls.push("getState");
    return JSON.stringify(stored);
  },
  toggleOwned(itemId) {
    nativeCalls.push(["toggleOwned", itemId]);
    const id = Number(itemId);
    if (!Number.isFinite(id) || id <= 0) return errorJson("Item ID must be positive");
    if (stored.owned.includes(id)) stored.owned = stored.owned.filter((x) => x !== id);
    else stored.owned = stored.owned.concat([id]);
    return JSON.stringify(stored);
  },
  toggleCollection(listName, rawKey) {
    nativeCalls.push(["toggleCollection", listName, rawKey]);
    let field;
    let pattern;
    let label;
    if (listName === "owned") {
      field = "collection_owned";
      pattern = COLLECTION_OWNED_RE;
      label = "Collection progress";
    } else if (listName === "bookmarks") {
      field = "collection_bookmarks";
      pattern = COLLECTION_BOOKMARK_RE;
      label = "Collection bookmarks";
    } else {
      return errorJson("list must be 'owned' or 'bookmarks'");
    }
    const key = String(rawKey == null ? "" : rawKey).trim();
    if (!key || key.length > 80 || !pattern.test(key)) {
      return errorJson("Invalid " + label.toLowerCase() + " key");
    }
    if (stored[field].includes(key)) stored[field] = stored[field].filter((x) => x !== key);
    else stored[field] = stored[field].concat([key]);
    return JSON.stringify(stored);
  },
  setCollectionHeroGrow(rawKey, value) {
    nativeCalls.push(["setCollectionHeroGrow", rawKey, value]);
    const key = String(rawKey == null ? "" : rawKey).trim();
    if (!key || key.length > 80 || !HERO_GROW_KEY_RE.test(key)) {
      return errorJson("Invalid hero growth key");
    }
    const total = Math.trunc(Number(value));
    if (!Number.isFinite(total) || total < 0 || total > 99999) {
      return errorJson("Hero growth total is out of range");
    }
    const prefix = key + ":";
    const next = stored.collection_hero_grow.filter((x) => !x.startsWith(prefix));
    if (total > 0) next.push(key + ":" + total);
    stored.collection_hero_grow = next;
    return JSON.stringify(stored);
  },
  resetCollection() {
    nativeCalls.push("resetCollection");
    stored.collection_owned = [];
    stored.collection_hero_grow = [];
    return JSON.stringify(stored);
  },
  setChangelogSeen() {
    nativeCalls.push("setChangelogSeen");
    stored.changelog_seen = true;
    return JSON.stringify(stored);
  },
  getPlatform() {
    return "android";
  },
  getVersionName() {
    return PACKAGE_VERSION;
  },
  checkUpdate(id) {
    nativeCalls.push(["checkUpdate", id]);
    activeUpdateId = id;
    setTimeout(() => {
      win.__gemAndroidUpdateEvent(id, {
        ok: true,
        status: 200,
        body: JSON.stringify({ tag_name: "v9.9.9" }),
      });
    }, 0);
  },
  checkUpdate404(id) {
    nativeCalls.push(["checkUpdate404", id]);
    setTimeout(() => win.__gemAndroidUpdateEvent(id, { ok: false, status: 404 }), 0);
  },
  checkUpdateError(id) {
    nativeCalls.push(["checkUpdateError", id]);
    setTimeout(() => win.__gemAndroidUpdateEvent(id, { ok: false, error: "network down" }), 0);
  },
  checkUpdateThrow() {
    throw new Error("bridge call failed");
  },
  checkUpdateHang() {
    nativeCalls.push("checkUpdateHang");
  },
  downloadUpdate(url, name, size, digest, id) {
    nativeCalls.push(["downloadUpdate", url, name, size, digest]);
    activeProgress = { received: 5, total: Number(size) };
    setTimeout(() => {
      win.__gemAndroidUpdateEvent(id, {
        type: "progress",
        received: activeProgress.received,
        total: activeProgress.total,
      });
    }, 0);
    setTimeout(() => {
      win.__gemAndroidUpdateEvent(id, { ok: true, type: "done", bytes: Number(size) });
    }, 5);
  },
  installUpdate() {
    nativeCalls.push("installUpdate");
    return JSON.stringify({ ok: true });
  },
};

const calls = [];
const elements = {};
const doc = {
  activeElement: null,
  getElementById(id) {
    return elements[id] || null;
  },
};
let baseFetchCalls = 0;
const win = {
  location: { href: "https://gemindex.local/index.html", origin: "https://gemindex.local" },
  GemAndroid: nativeBridge,
  closeGlobalSearch() { calls.push("closeGlobalSearch"); },
  closeModal() { calls.push("closeModal"); },
  closeShellPanels() { calls.push("closeShellPanels"); },
  hideTopSearchResults() { calls.push("hideTopSearchResults"); },
  navigate(section) { calls.push("navigate:" + section); },
  fetch: async function () {
    baseFetchCalls++;
    return new Response("{}", { status: 200 });
  },
};

const sandbox = {
  window: win,
  document: doc,
  URL,
  Response,
  Promise,
  JSON,
  console,
  setTimeout,
  clearTimeout,
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(bridgePath, "utf8"), sandbox, { filename: bridgePath });

function resetBack() {
  calls.length = 0;
  for (const key of Object.keys(elements)) delete elements[key];
  doc.activeElement = null;
}

async function api(pathname, init) {
  const response = await win.fetch(pathname, init);
  let body = null;
  try {
    body = await response.json();
  } catch (e) {
    body = null;
  }
  return { status: response.status, body };
}

(async function main() {
  check(win.__gemAndroidBridgeInstalled === true, "Bridge marks itself as installed");
  check(typeof win.fetch === "function", "Bridge installs the fetch wrapper");
  check(typeof win.__gemAndroidUpdateRequest === "function", "Bridge installs the update request helper");
  check(typeof win.__gemAndroidBack === "function", "Bridge installs the Back helper");

  // Local state API flows.
  let response = await api("/api/state");
  checkEqual(response.status, 200, "GET /api/state returns 200");
  check(Array.isArray(response.body && response.body.owned), "Default state has an owned list");
  check(response.body && response.body.changelog_seen === false, "Default state has the changelog flag unseen");

  response = await api("/api/state/owned/4010610010/toggle", { method: "POST" });
  checkEqual(response.status, 200, "Owned toggle returns 200");
  check(response.body.owned.includes(4010610010), "Owned toggle adds the item");
  let second = await api("/api/state/owned/4010610010/toggle", { method: "POST" });
  check(!second.body.owned.includes(4010610010), "Owned toggle removes the item on the second call");
  await api("/api/state/owned/4010610010/toggle", { method: "POST" });

  response = await api("/api/state/collection/toggle", {
    method: "POST",
    body: JSON.stringify({ list: "owned", key: "h:1:0" }),
  });
  checkEqual(response.status, 200, "Collection toggle returns 200");
  check(response.body.collection_owned.includes("h:1:0"), "Collection toggle adds owned progress");
  response = await api("/api/state/collection/toggle", {
    method: "POST",
    body: JSON.stringify({ list: "bookmarks", key: "pet:3" }),
  });
  check(response.body.collection_bookmarks.includes("pet:3"), "Collection toggle adds a bookmark");
  response = await api("/api/state/collection/toggle", {
    method: "POST",
    body: JSON.stringify({ list: "owned", key: "bad key" }),
  });
  checkEqual(response.status, 400, "Invalid collection key returns 400");

  response = await api("/api/state/collection/hero-grow", {
    method: "POST",
    body: JSON.stringify({ key: "11111:0", value: 30 }),
  });
  checkEqual(response.status, 200, "Hero growth returns 200");
  check(
    response.body.collection_hero_grow.includes("11111:0:30"),
    "Hero growth saves the value"
  );

  response = await api("/api/state/changelog-seen", { method: "POST" });
  checkEqual(response.status, 200, "Changelog seen update returns 200");
  check(response.body && response.body.changelog_seen === true, "Changelog seen update saves the flag");

  response = await api("/api/state/collection/reset", { method: "POST" });
  checkEqual(response.status, 200, "Collection reset returns 200");
  check(response.body.changelog_seen === true, "Reset keeps the changelog seen flag");
  check(Array.isArray(response.body.collection_owned) && response.body.collection_owned.length === 0, "Reset clears collection progress");
  check(Array.isArray(response.body.collection_hero_grow) && response.body.collection_hero_grow.length === 0, "Reset clears hero growth");
  check(response.body.owned.includes(4010610010), "Reset keeps owned items");
  check(response.body.collection_bookmarks.includes("pet:3"), "Reset keeps collection bookmarks");

  response = await api("/api/not-a-route");
  checkEqual(response.status, 404, "Unknown local API path returns 404");
  check(response.status === 404 && response.body && response.body.detail, "Unknown API path returns a detail message");
  await win.fetch("/data/example.json");
  checkEqual(baseFetchCalls, 1, "Non-API fetch passes through to the native fetch");

  // Update bridge flows.
  let request = await win.__gemAndroidUpdateRequest("checkUpdate", [], null, 1000);
  checkEqual(request.status, 200, "Update check resolves with 200");
  checkEqual(JSON.parse(request.body).tag_name, "v9.9.9", "Update check returns the release body");

  request = await win.__gemAndroidUpdateRequest("checkUpdate404", [], null, 1000);
  checkEqual(request.status, 404, "Update check 404 resolves as no update");

  let rejected = null;
  try {
    await win.__gemAndroidUpdateRequest("checkUpdateError", [], null, 1000);
  } catch (error) {
    rejected = error;
  }
  check(rejected && /network down/.test(rejected.message), "Update error rejects with the bridge message");

  rejected = null;
  try {
    await win.__gemAndroidUpdateRequest("checkUpdateThrow", [], null, 1000);
  } catch (error) {
    rejected = error;
  }
  check(rejected && /bridge call failed/.test(rejected.message), "Throwing bridge call rejects");

  rejected = null;
  try {
    await win.__gemAndroidUpdateRequest("checkUpdateHang", [], null, 20);
  } catch (error) {
    rejected = error;
  }
  check(rejected && /timed out/.test(rejected.message), "Update request times out");

  const progressEvents = [];
  request = await win.__gemAndroidUpdateRequest(
    "downloadUpdate",
    ["https://example.test/GEM-Index.apk", "GEM-Index.apk", 10, "a".repeat(64)],
    (event) => progressEvents.push(event),
    1000
  );
  check(progressEvents.length === 1 && progressEvents[0].type === "progress", "Download progress event is forwarded");
  check(request && request.ok === true && request.type === "done", "Download resolves with done payload");
  check(
    nativeCalls.some((entry) => Array.isArray(entry) && entry[0] === "downloadUpdate" && entry[2] === "GEM-Index.apk"),
    "Download passes the file name to the bridge"
  );
  check(JSON.parse(nativeBridge.installUpdate()).ok === true, "Install bridge call returns ok");

  // Hardware Back flows.
  resetBack();
  elements["global-search-overlay"] = {};
  elements.modal = { hidden: false };
  checkEqual(win.__gemAndroidBack(), true, "Back closes global search first");
  checkEqual(calls.join(","), "closeGlobalSearch", "Global search back calls closeGlobalSearch");

  resetBack();
  elements.modal = { hidden: false };
  checkEqual(win.__gemAndroidBack(), true, "Back closes an open modal");
  checkEqual(calls.join(","), "closeModal", "Modal back calls closeModal");

  resetBack();
  elements["favorites-panel"] = { hidden: false };
  checkEqual(win.__gemAndroidBack(), true, "Back closes the Favorites panel");
  checkEqual(calls.join(","), "closeShellPanels", "Favorites panel back calls closeShellPanels");

  resetBack();
  elements["top-search-results"] = { hidden: false };
  doc.activeElement = { blur() { calls.push("blur"); } };
  checkEqual(win.__gemAndroidBack(), true, "Back closes top-bar suggestions");
  checkEqual(calls.join(","), "hideTopSearchResults,blur", "Top-bar back hides results and blurs the input");

  resetBack();
  elements["home-hub"] = { hidden: true };
  checkEqual(win.__gemAndroidBack(), true, "Back on a section returns Home");
  checkEqual(calls.join(","), "navigate:home", "Section back calls navigate('home')");

  resetBack();
  elements["home-hub"] = { hidden: false };
  checkEqual(win.__gemAndroidBack(), false, "Back on Home returns false so Android exits");

  if (failed) {
    console.error(`${failed} failed, ${passed} passed`);
    process.exit(1);
  }
  console.log(`${passed} Android flow checks passed`);
})().catch((error) => {
  console.error(error && error.stack ? error.stack : String(error));
  process.exit(1);
});
