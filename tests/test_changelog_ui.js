// Behavior tests for the changelog: first-launch-after-install modal, home What's new button, content and version.
// Run: node tests/test_changelog_ui.js

"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const CSS = path.join(ROOT, "static", "css", "styles.css");
const INDEX_HTML = path.join(ROOT, "static", "index.html");
const PKG = path.join(ROOT, "package.json");
const LIVE_DROPS = path.join(ROOT, "data", "monster_live_drops.json");
const appSrc = fs.readFileSync(APP_JS, "utf8");
const cssSrc = fs.readFileSync(CSS, "utf8");
const indexHtml = fs.readFileSync(INDEX_HTML, "utf8");
const pkg = JSON.parse(fs.readFileSync(PKG, "utf8"));
const liveDrops = JSON.parse(fs.readFileSync(LIVE_DROPS, "utf8"));

function makeSandbox() {
  return {
    console,
    performance: { now: () => 0 },
    setTimeout,
    clearTimeout,
    window: {},
    document: {
      addEventListener() {},
      getElementById() { return null; },
      querySelector() { return null; },
      querySelectorAll() { return []; },
      createElement() {
        return { textContent: "", style: {}, setAttribute() {}, appendChild() {} };
      },
      head: { appendChild() {} },
      body: { style: {}, appendChild() {} },
    },
    localStorage: { getItem() { return null; }, setItem() {}, removeItem() {} },
  };
}

const sandbox = makeSandbox();
vm.createContext(sandbox);
vm.runInContext(appSrc, sandbox, { filename: "static/js/app.js" });

function run(code) {
  return vm.runInContext(code, sandbox);
}
function plain(html) {
  return String(html)
    .replace(/<[^>]*>/g, " ")
    .replace(/&#39;/g, "'")
    .replace(/&quot;/g, '"')
    .replace(/&amp;/g, "&")
    .replace(/\s+/g, " ");
}
function count(haystack, needle) {
  return String(haystack).split(needle).length - 1;
}
function openChangelogClick() {
  return `onClickDelegate({ target: { closest: function(sel) { return sel === "[data-act]" ? { getAttribute: function(k) { return k === "data-act" ? "open-changelog" : null; } } : null; } } });`;
}

let passed = 0;
let failed = 0;
function assert(condition, msg) {
  if (condition) {
    passed++;
  } else {
    failed++;
    console.error("FAIL: " + msg);
  }
}
function assertEqual(actual, expected, msg) {
  if (actual === expected) {
    passed++;
  } else {
    failed++;
    console.error("FAIL: " + msg + " (expected " + JSON.stringify(expected) + ", got " + JSON.stringify(actual) + ")");
  }
}

// ---- Static wiring: old always-on hub panel is gone, home has a What's new button ----
assert(!indexHtml.includes("hub-update"), "index.html no longer has the always-on hub-update section or its inline styles");
assert(!indexHtml.includes("Latest PatchTable Update"), "old Latest PatchTable Update box is removed from the home screen");
assert(indexHtml.includes('data-act="open-changelog"') && indexHtml.includes("What's new"), "home hub has a What's new button that opens the changelog");
assert(!indexHtml.includes("<style>"), "index.html has no leftover inline changelog style block");
assert(cssSrc.includes(".changelog-list") && cssSrc.includes(".modal-panel--changelog") && cssSrc.includes(".hub-changelog-btn"), "CSS defines the changelog modal and home button styles");
assert(appSrc.includes('kind === "open-changelog"'), "click delegate handles open-changelog");
assert(/navigate\("home"\);\s*\r?\n\s*maybeShowChangelogOnOpen\(\);/.test(appSrc), "boot shows the changelog after the home screen loads");
assert(appSrc.includes("changelogSeenSaved = s && s.changelog_seen === true;"), "boot reads the saved changelog-seen flag from user state");
const flagAssignAt = appSrc.indexOf("changelogSeenSaved = s && s.changelog_seen === true;");
const bootShowAt = appSrc.search(/navigate\("home"\);\s*\r?\n\s*maybeShowChangelogOnOpen\(\);/);
assert(flagAssignAt > 0 && bootShowAt > flagAssignAt, "boot loads the saved flag before it checks whether to show the changelog");
assert(!appSrc.includes("changelogShownThisOpen"), "the old in-memory once-per-open flag is removed");
assert(appSrc.includes('api("/api/state/changelog-seen", { method: "POST" })'), "the first launch posts the seen flag to the state API");
assert(!appSrc.includes("localStorage.setItem"), "the changelog seen flag does not write to localStorage");

// ---- Version and content ----
assertEqual(run("appVersionLabel()"), pkg.version, "app version label matches package.json version");
assertEqual(run("APP_CHANGELOG.date"), "1 Jan 2027", "changelog carries the release date");
const itemsText = plain(run("APP_CHANGELOG.items.join(' ')"));
assert(itemsText.includes("Hero compare tool") && itemsText.includes("=") && itemsText.includes("▲") && itemsText.includes("▼"), "changelog lists the compare stat markers");
assert(itemsText.includes("Skills & damage") && itemsText.includes("DPS") && itemsText.includes("slot-by-slot"), "changelog lists the skills and damage compare section");
assert(itemsText.includes("stance tabs") && itemsText.includes("Fire, Ice, Lightning and Psychic"), "changelog lists stance tabs and element tags");
const liveMonsters = Object.keys(liveDrops.monsters).length;
const liveRows = Object.values(liveDrops.monsters).reduce((sum, m) => sum + (m.drops || []).length, 0);
const liveItems = Object.keys(liveDrops.drop_items).length;
const missingItems = liveDrops.counts.drop_items_missing_from_catalog;
assert(
  itemsText.includes(liveMonsters + " monsters") &&
  itemsText.includes(liveRows.toLocaleString("en-US") + " drop rows") &&
  itemsText.includes(liveItems + " items") &&
  itemsText.includes(missingItems + " missing drops"),
  "changelog monster drop numbers match data/monster_live_drops.json (" + liveMonsters + ", " + liveRows + ", " + liveItems + ", " + missingItems + ")"
);
assert(itemsText.includes("Normal, Magic, Rare, Epic, Legendary and Mythic"), "changelog lists the six rarity colors");
const noteText = plain(run("APP_CHANGELOG.note"));
assert(noteText.includes("first launch after install") && noteText.includes("What's new"), "changelog note explains the first-launch behavior and the home button");
assert(!noteText.includes("each time the app opens"), "changelog note no longer says it opens on every app open");
assert(!noteText.includes("undefined"), "changelog note text is clean");

// ---- Modal markup ----
const modalHtml = run("changelogModalHtml()");
assert(modalHtml.includes('aria-label="Close changelog"') && modalHtml.includes("data-close"), "changelog modal has close controls");
const modalText = plain(modalHtml);
assert(modalText.includes("What's new in GEM Index") && modalHtml.includes("GEM Index " + pkg.version) && modalHtml.includes("1 Jan 2027"), "changelog modal shows title, version and date");
assertEqual(count(modalHtml, "<li>"), run("APP_CHANGELOG.items.length"), "changelog modal lists every changelog item");
assert(modalHtml.includes('class="k84-cmp-eq">=</span>') && modalHtml.includes('class="k84-cmp-up">▲</span>') && modalHtml.includes('class="k84-cmp-down">▼</span>'), "changelog markers reuse the blue =, green up and red down colors");
assert(modalHtml.includes('class="changelog-actions"') && modalHtml.includes(">Close</button>"), "changelog modal has a Close button");
assert(!modalHtml.includes("<select"), "changelog modal has no select controls");

// ---- One time on the first launch after install (flag saved in user state) ----
function prepChangelogSandbox(sb, failApi) {
  const apiImpl = failApi
    ? "api = function(url, opts) { __apiCalls.push({ url: url, method: (opts && opts.method) || 'GET' }); return Promise.reject(new Error('offline')); };"
    : "api = function(url, opts) { __apiCalls.push({ url: url, method: (opts && opts.method) || 'GET' }); return Promise.resolve({ changelog_seen: true }); };";
  vm.runInContext(`
    __changelogOpened = [];
    __apiCalls = [];
    openModal = function(html, cls) { __changelogOpened.push({ html: html, cls: cls || "" }); };
    closeModal = function() {};
    ${apiImpl}
  `, sb);
}
function freshLaunchSandbox() {
  const sb = makeSandbox();
  vm.createContext(sb);
  vm.runInContext(appSrc, sb, { filename: "static/js/app.js" });
  return sb;
}

(async function behaviorChecks() {
  // First launch after install: no saved flag, so the notice opens once and saves the flag.
  prepChangelogSandbox(sandbox, false);
  assertEqual(run("changelogSeenSaved"), false, "a fresh install starts without the saved changelog flag");
  assertEqual(run("changelogCheckedThisOpen"), false, "a fresh app open starts with the changelog check pending");
  run("maybeShowChangelogOnOpen();");
  assertEqual(run("__changelogOpened.length"), 1, "first launch after install opens the changelog once");
  const firstOpen = run("__changelogOpened[0]");
  assertEqual(firstOpen.cls, "modal-panel--changelog", "changelog opens with its own modal panel class");
  assert(plain(firstOpen.html).includes("What's new in GEM Index") && firstOpen.html.includes("Live monster drops"), "opened modal shows the current changelog content");
  assertEqual(
    run("JSON.stringify(__apiCalls)"),
    JSON.stringify([{ url: "/api/state/changelog-seen", method: "POST" }]),
    "first launch saves the seen flag through the state API"
  );
  run("maybeShowChangelogOnOpen(); maybeShowChangelogOnOpen();");
  assertEqual(run("__changelogOpened.length"), 1, "later app-open checks (returning to home) do not open the changelog again");
  assertEqual(run("__apiCalls.length"), 1, "the seen flag is saved only once per app open");
  await new Promise((resolve) => setImmediate(resolve));
  assertEqual(run("changelogSeenSaved"), true, "the saved seen flag is set after the state API answers");

  // The What's new button opens the changelog again in the same app open.
  run(openChangelogClick());
  assertEqual(run("__changelogOpened.length"), 2, "the What's new button opens the changelog again in the same app open");
  assertEqual(run("__changelogOpened[1].cls"), "modal-panel--changelog", "manual open uses the changelog panel class");
  assertEqual(run("__apiCalls.length"), 1, "manual open does not post the seen flag again");

  // Second launch after install: the saved flag is loaded from state, so nothing opens.
  const sandbox2 = freshLaunchSandbox();
  prepChangelogSandbox(sandbox2, false);
  vm.runInContext("changelogSeenSaved = true;", sandbox2);
  vm.runInContext("maybeShowChangelogOnOpen(); maybeShowChangelogOnOpen();", sandbox2);
  assertEqual(vm.runInContext("__changelogOpened.length", sandbox2), 0, "a later launch with the saved flag does not open the changelog");
  assertEqual(vm.runInContext("__apiCalls.length", sandbox2), 0, "a later launch does not post the seen flag again");
  vm.runInContext(openChangelogClick(), sandbox2);
  assertEqual(vm.runInContext("__changelogOpened.length", sandbox2), 1, "What's new still opens the changelog on a later launch");

  // Manual open before the notice does not mark it as seen.
  const sandbox3 = freshLaunchSandbox();
  prepChangelogSandbox(sandbox3, false);
  vm.runInContext(openChangelogClick(), sandbox3);
  assertEqual(vm.runInContext("__apiCalls.length", sandbox3), 0, "manual What's new does not save the seen flag");
  vm.runInContext("maybeShowChangelogOnOpen();", sandbox3);
  assertEqual(vm.runInContext("__changelogOpened.length", sandbox3), 2, "the first-launch notice still opens after a manual view");

  // If saving the flag fails, the notice shows once this launch and tries again on the next launch.
  const sandbox4 = freshLaunchSandbox();
  prepChangelogSandbox(sandbox4, true);
  vm.runInContext("maybeShowChangelogOnOpen(); maybeShowChangelogOnOpen();", sandbox4);
  await new Promise((resolve) => setImmediate(resolve));
  assertEqual(vm.runInContext("__changelogOpened.length", sandbox4), 1, "a failed save still opens the notice once on the first launch");
  assertEqual(vm.runInContext("changelogSeenSaved", sandbox4), false, "a failed save leaves the seen flag unset");
  const sandbox5 = freshLaunchSandbox();
  prepChangelogSandbox(sandbox5, false);
  vm.runInContext("maybeShowChangelogOnOpen();", sandbox5);
  assertEqual(vm.runInContext("__changelogOpened.length", sandbox5), 1, "the next launch tries the notice again when the saved flag is still missing");

  console.log("\nChangelog UI tests: " + passed + " passed, " + failed + " failed");
  if (failed) process.exit(1);
})();
