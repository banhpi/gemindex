// Shared backend launcher for Electron and `npm run backend`.
// Uses the probed Python selector so an incomplete active virtualenv is skipped.
const { spawn } = require('child_process');
const { findPython, pythonCandidates } = require('./python');

const HOST = '127.0.0.1';
const PORT = 8000;

function backendArgs(port = PORT, host = HOST) {
  return ['-m', 'uvicorn', 'server:app', '--host', host, '--port', String(port)];
}

function missingPythonMessage(appPath, options = {}) {
  const env = options.env || process.env;
  const platform = options.platform || process.platform;
  const tried = pythonCandidates(appPath, env, platform).join(', ');
  return (
    'No Python with fastapi, uvicorn and python-multipart was found. ' +
    `Tried: ${tried}.`
  );
}

function startBackend(options = {}) {
  const appPath = options.appPath || process.cwd();
  const env = options.env || process.env;
  const platform = options.platform || process.platform;
  const find = options.findPython || findPython;
  const spawnFn = options.spawn || spawn;
  const log = options.log || console;
  const python = find(appPath, { env, platform });

  if (!python) {
    const message = missingPythonMessage(appPath, { env, platform });
    log.error('[GemMiner] ' + message);
    return { ok: false, error: message };
  }

  const args = backendArgs(options.port || PORT, options.host || HOST);
  log.log('[GemMiner] starting backend:', python, args.join(' '));
  const child = spawnFn(python, args, {
    cwd: appPath,
    windowsHide: false,
    stdio: 'inherit',
  });
  return { ok: true, python, args, child };
}

async function waitForServer(url, timeoutMs = 20000, options = {}) {
  const fetchImpl = options.fetch || fetch;
  const delay =
    options.delay || ((ms) => new Promise((resolve) => setTimeout(resolve, ms)));
  const shouldAbort = options.shouldAbort || null;
  const intervalMs = options.intervalMs || 300;
  const start = Date.now();

  while (Date.now() - start < timeoutMs) {
    if (shouldAbort && shouldAbort()) return false;
    try {
      const res = await fetchImpl(url, { method: 'GET' });
      if (res.ok) return true;
    } catch (_e) {
      /* not up yet */
    }
    await delay(intervalMs);
  }
  return false;
}

if (require.main === module) {
  const result = startBackend();
  if (!result.ok) {
    process.exit(1);
  }
  result.child.on('error', (err) => {
    console.error('[GemMiner] backend failed to start:', err.message);
    process.exit(1);
  });
  result.child.on('exit', (code, signal) => {
    if (signal) process.exit(1);
    process.exit(typeof code === 'number' ? code : 1);
  });
}

module.exports = {
  HOST,
  PORT,
  backendArgs,
  missingPythonMessage,
  startBackend,
  waitForServer,
};
