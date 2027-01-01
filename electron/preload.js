// GemMiner Companion - preload
// The UI runs in a sandboxed renderer against a same-origin backend, so no
// Node APIs are exposed. The safe bridge below powers the update button.
const { contextBridge, ipcRenderer } = require('electron');

let version = '1.2.0';
try {
  version = ipcRenderer.sendSync('app:version') || version;
} catch (_e) {
  /* keep fallback version */
}

try {
  contextBridge.exposeInMainWorld('gemminer', {
    version,
    platform: 'windows',
    checkForUpdate: () => ipcRenderer.invoke('update:check'),
    downloadUpdate: (asset) => ipcRenderer.invoke('update:download', asset),
    installUpdate: (filePath) => ipcRenderer.invoke('update:install', filePath),
    onUpdateProgress: (callback) => {
      if (typeof callback !== 'function') return;
      ipcRenderer.on('update:progress', (_event, progress) => callback(progress));
    },
  });
} catch (_e) {
  /* contextIsolation unavailable - safe to ignore */
}
