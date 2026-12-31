// Android hardware Back button tests for every branch of window.__gemAndroidBack.
// Run: node tests/test_android_back_ui.js
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const BRIDGE_JS = path.join(ROOT, "android", "android-bridge.js");

let passed = 0;
let failed = 0;
function assert(condition, msg) {
  if (condition) passed++;
  else { failed++; console.error("FAIL: " + msg); }
}
function assertEqual(actual, expected, msg) {
  if (actual === expected) passed++;
  else { failed++; console.error("FAIL: " + msg + " (expected " + JSON.stringify(expected) + ", got " + JSON.stringify(actual) + ")"); }
}

const calls = [];
const elements = {};
const doc = {
  activeElement: null,
  getElementById(id) { return elements[id] || null; },
};
const win = {
  closeGlobalSearch() { calls.push("closeGlobalSearch"); },
  closeModal() { calls.push("closeModal"); },
  closeShellPanels() { calls.push("closeShellPanels"); },
  hideTopSearchResults() { calls.push("hideTopSearchResults"); },
  navigate(section) { calls.push("navigate:" + section); },
};
const sandbox = { window: win, document: doc, URL, Promise, JSON, console, setTimeout, clearTimeout };
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(BRIDGE_JS, "utf8"), sandbox, { filename: "android/android-bridge.js" });

function reset() {
  calls.length = 0;
  for (const key of Object.keys(elements)) delete elements[key];
  doc.activeElement = null;
}
function back() { return win.__gemAndroidBack(); }

assert(typeof win.__gemAndroidBack === "function", "Android bridge installs window.__gemAndroidBack");

// 1. Global search overlay.
reset();
elements["global-search-overlay"] = {};
assertEqual(back(), true, "Back closes global search first");
assertEqual(calls.join(","), "closeGlobalSearch", "global search back calls closeGlobalSearch");

// 2. Detail modal.
reset();
elements.modal = { hidden: false };
assertEqual(back(), true, "Back closes an open modal");
assertEqual(calls.join(","), "closeModal", "modal back calls closeModal");
reset();
elements.modal = { hidden: true };
elements["home-hub"] = { hidden: false };
assertEqual(back(), false, "a hidden modal is ignored");

// 3. Favorites panel.
reset();
elements["favorites-panel"] = { hidden: false };
elements["home-hub"] = { hidden: false };
assertEqual(back(), true, "Back closes the Favorites panel");
assertEqual(calls.join(","), "closeShellPanels", "Favorites panel back closes shell panels");

// 4. Hidden panels fall through to the next branch.
reset();
elements["favorites-panel"] = { hidden: true };
elements["home-hub"] = { hidden: false };
assertEqual(back(), false, "hidden shell panels are ignored");

// 6. Top-bar suggestions.
reset();
elements["top-search-results"] = { hidden: false };
doc.activeElement = { blurred: false, blur() { this.blurred = true; calls.push("blur"); } };
assertEqual(back(), true, "Back closes top-bar suggestions");
assertEqual(calls.join(","), "hideTopSearchResults,blur", "top-bar suggestion back hides results and blurs the input");
assertEqual(doc.activeElement.blurred, true, "top-bar suggestion back blurs the active element");

// 7. Other sections go back to Home.
reset();
elements["home-hub"] = { hidden: true };
assertEqual(back(), true, "Back on a section navigates Home");
assertEqual(calls.join(","), "navigate:home", "section back calls navigate('home')");

// 8. Home lets the wrapper exit the app.
reset();
elements["home-hub"] = { hidden: false };
assertEqual(back(), false, "Back on Home returns false so Android exits the app");

// 9. Branch order: overlay wins over modal and panels.
reset();
elements["global-search-overlay"] = {};
elements.modal = { hidden: false };
elements["favorites-panel"] = { hidden: false };
elements["home-hub"] = { hidden: true };
assertEqual(back(), true, "Back resolves the top-most layer first");
assertEqual(calls.join(","), "closeGlobalSearch", "global search wins over modal and panels");

// 10. Missing close functions do not throw; the next branch still runs.
reset();
elements["favorites-panel"] = { hidden: false };
elements["home-hub"] = { hidden: true };
const savedCloseShell = win.closeShellPanels;
delete win.closeShellPanels;
assertEqual(back(), true, "missing closeShellPanels falls through to section navigation");
assertEqual(calls.join(","), "navigate:home", "fallback branch navigates Home");
win.closeShellPanels = savedCloseShell;

// 11. DOM errors are swallowed and return false so Android can exit.
reset();
const savedGet = doc.getElementById;
doc.getElementById = () => { throw new Error("boom"); };
assertEqual(back(), false, "Back returns false if DOM access throws");
doc.getElementById = savedGet;

if (failed) {
  console.error(`${failed} failed, ${passed} passed`);
  process.exit(1);
}
console.log(`${passed} Android back-button checks passed`);
