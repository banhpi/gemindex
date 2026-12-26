// GemMiner Companion - preload
// The UI runs in a sandboxed renderer against a same-origin backend, so no
// Node APIs are exposed. This file is intentionally minimal / safe.
// (Reserved for future bridge methods.)
const { contextBridge } = require('electron');

try {
  contextBridge.exposeInMainWorld('gemminer', {
    version: '1.0.0',
  });
} catch (_e) {
  /* contextIsolation unavailable - safe to ignore */
}