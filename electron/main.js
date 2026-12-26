// GemMiner Companion - Electron main process
// Spawns the local FastAPI backend (server.py), waits for it to be ready,
// opens a dark-mode BrowserWindow, and tears everything down on quit.
const { app, BrowserWindow, dialog } = require('electron');
const path = require('path');
const { backendArgs, startBackend, waitForServer } = require('./backend');

const PORT = 8000;
const URL = `http://127.0.0.1:${PORT}`;
let backend = null;
let backendError = null;
let backendReady = false;
let mainWindow = null;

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

  // Production (app.asar): load the bundled frontend directly via file:// so the
  // window is never blank even when the Python backend can't start from the
  // asar archive. Development: load from the local FastAPI backend.
  if (app.isPackaged) {
    mainWindow.loadFile(path.join(__dirname, '..', 'static', 'index.html'));
  } else {
    mainWindow.loadURL(URL);
  }

  // Surface load failures (e.g. blank/white window) in the console.
  mainWindow.webContents.on('did-fail-load', (event, errorCode, errorDescription, validatedURL) => {
    console.error('[GemMiner] did-fail-load:', errorCode, errorDescription, validatedURL);
  });

  mainWindow.on('closed', () => { mainWindow = null; });
}

app.whenReady().then(async () => {
  const started = spawnBackend();
  // If no local interpreter was found, still allow an already-running backend.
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
