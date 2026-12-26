// GemMiner Companion - Electron main process
// Spawns the local FastAPI backend (server.py), waits for it to be ready,
// opens a dark-mode BrowserWindow, and tears everything down on quit.
const { app, BrowserWindow, dialog, ipcMain, shell } = require('electron');
const fs = require('fs');
const path = require('path');
const { backendArgs, startBackend, waitForServer } = require('./backend');
const update = require('./update');

const PORT = 8000;
const URL = `http://127.0.0.1:${PORT}`;
let backend = null;
let backendError = null;
let backendReady = false;
let mainWindow = null;
let updateDownloadBusy = false;

function spawnBackend() {
  const result = startBackend({ appPath: app.getAppPath(), port: PORT });
  if (!result.ok) {
    backendError = result.error;
    return false;
  }
  backendError = null;
  backendReady = false;
  const child = result.child;
  backend = child;

  child.on('error', (err) => {
    backendError = `Could not start ${result.python}: ${err.message}`;
    console.error('[GemMiner] backend failed to start:', err);
  });
  child.on('exit', (code, signal) => {
    if (backend === child) backend = null;
    if (!backendReady) {
      const reason = signal ? `signal ${signal}` : `code ${code}`;
      backendError = `Backend exited before it was ready (${reason}).`;
      console.error('[GemMiner] ' + backendError);
    }
  });
  return true;
}

function killBackend() {
  if (backend && !backend.killed) {
    if (process.platform === 'win32') {
      try {
        // On Windows kill the whole process tree so the uvicorn server dies too.
        require('child_process').execSync(
          `taskkill /PID ${backend.pid} /T /F`,
          { stdio: 'ignore' }
        );
      } catch (_e) {
        try { backend.kill('SIGKILL'); } catch (e) { /* ignore */ }
      }
    } else {
      try { backend.kill('SIGTERM'); } catch (e) { /* ignore */ }
    }
    backend = null;
  }
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1280,
    height: 840,
    minWidth: 940,
    minHeight: 620,
    backgroundColor: '#0b0f19',
    autoHideMenuBar: true,
    title: 'GemMiner Companion',
    icon: path.join(__dirname, '..', 'build', 'icon.ico'),
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  // Always load the app from the local FastAPI backend so relative /static,
  // /data and /api requests resolve in both development and packaged builds.
  mainWindow.loadURL(URL);

  // Surface load failures (e.g. blank/white window) in the console.
  mainWindow.webContents.on('did-fail-load', (event, errorCode, errorDescription, validatedURL) => {
    console.error('[GemMiner] did-fail-load:', errorCode, errorDescription, validatedURL);
  });

  mainWindow.on('closed', () => { mainWindow = null; });
}

// ---- App update bridge (Windows installer from GitHub releases) ----
ipcMain.on('app:version', (event) => {
  event.returnValue = app.getVersion();
});

ipcMain.handle('update:check', async () => {
  try {
    const result = await update.checkForUpdates({
      currentVersion: app.getVersion(),
      platform: 'windows',
    });
    return { ok: true, ...result };
  } catch (error) {
    return { ok: false, error: error && error.message ? error.message : 'Update check failed.' };
  }
});

ipcMain.handle('update:download', async (_event, asset) => {
  if (updateDownloadBusy) {
    return { ok: false, error: 'An update is already downloading.' };
  }
  updateDownloadBusy = true;
  try {
    const result = await update.downloadUpdate(asset, {
      destDir: app.getPath('downloads'),
      onProgress: (progress) => {
        if (mainWindow && !mainWindow.isDestroyed()) {
          mainWindow.webContents.send('update:progress', progress);
        }
      },
    });
    return { ok: true, ...result };
  } catch (error) {
    return { ok: false, error: error && error.message ? error.message : 'Update download failed.' };
  } finally {
    updateDownloadBusy = false;
  }
});

ipcMain.handle('update:install', async (_event, filePath) => {
  try {
    const downloadsDir = path.resolve(app.getPath('downloads'));
    const resolved = path.resolve(String(filePath || ''));
    const downloadsRoot = downloadsDir.endsWith(path.sep) ? downloadsDir : downloadsDir + path.sep;
    if (!resolved.toLowerCase().startsWith(downloadsRoot.toLowerCase())) {
      return { ok: false, error: 'Installer path is outside the Downloads folder.' };
    }
    if (!/\.exe$/i.test(resolved) || !fs.existsSync(resolved)) {
      return { ok: false, error: 'Installer file was not found. Download it again.' };
    }
    const openError = await shell.openPath(resolved);
    if (openError) {
      return { ok: false, error: 'Could not open the installer: ' + openError };
    }
    setTimeout(() => { app.quit(); }, 1200);
    return { ok: true };
  } catch (error) {
    return { ok: false, error: error && error.message ? error.message : 'Could not open the installer.' };
  }
});

async function hasGemIndexServer() {
  try {
    const response = await fetch(URL, { method: 'GET' });
    if (!response.ok) return false;
    const html = await response.text();
    return html.includes('GEM Index');
  } catch (_error) {
    return false;
  }
}

app.whenReady().then(async () => {
  // Reuse a GEM Index backend that is already running on port 8000.
  if (!(await hasGemIndexServer())) {
    const started = spawnBackend();
    // If our child fails before the port opens, abort instead of waiting 20s.
    const ready = await waitForServer(URL, started ? 20000 : 1500, {
      shouldAbort: started ? () => backendError !== null : null,
    });
    if (!ready) {
      dialog.showErrorBox(
        'GemMiner Companion',
        'Backend did not start.\n\n' +
          (backendError ? backendError + '\n\n' : '') +
          'Install the Python dependencies:\n  python -m pip install -r requirements.txt\n\n' +
          'Or run the backend manually:\n  npm run backend'
      );
      app.quit();
      return;
    }
  }
  backendReady = true;
  createWindow();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});

app.on('before-quit', () => { killBackend(); });
app.on('quit', () => { killBackend(); });
