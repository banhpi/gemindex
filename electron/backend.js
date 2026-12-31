// Shared backend launcher for Electron and `npm run backend`.
// Uses the probed Python selector so an incomplete active virtualenv is skipped.
const { spawn } = require('child_process');
const fs = require('fs');
const path = require('path');
const { findPython, pythonCandidates, isBundledPython, isolatedPythonEnv } = require('./python');

const HOST = '127.0.0.1';
const PORT = 8000;

function backendArgs(port = PORT, host = HOST) {
  return ['-m', 'uvicorn', 'server:app', '--host', host, '--port', String(port)];
}

function missingPythonMessage(appPath, options = {}) {
  const env = options.env || process.env;
  const platform = options.platform || process.platform;
  const tried = pythonCandidates(appPath, env, platform, {
    resourcesPath: options.resourcesPath,
  }).join(', ');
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
  const python = find(appPath, { env, platform, resourcesPath: options.resourcesPath });

  if (!python) {
    const message = missingPythonMessage(appPath, { env, platform, resourcesPath: options.resourcesPath });
    log.error('[GemMiner] ' + message);
    return { ok: false, error: message };
  }

  const args = backendArgs(options.port || PORT, options.host || HOST);
  log.log('[GemMiner] starting backend:', python, args.join(' '));
  const childEnv = isBundledPython(python, appPath, platform, {
    resourcesPath: options.resourcesPath,
  })
    ? isolatedPythonEnv(env)
    : env;
  const child = spawnFn(python, args, {
    cwd: appPath,
    env: childEnv,
    windowsHide: true,
    stdio: 'inherit',
  });
  return { ok: true, python, args, child };
}

function resolveUserStatePath(options = {}) {
  const appPath = options.appPath || process.cwd();
  const userDataDir = options.userDataDir || appPath;
  return path.join(options.isPackaged ? userDataDir : appPath, 'user_state.json');
}

function migrateLegacyUserState(options = {}) {
  const target = resolveUserStatePath(options);
  if (!options.isPackaged) return target;
  const log = options.log || console;
  const legacy = path.join(options.appPath || process.cwd(), 'user_state.json');
  try {
    if (legacy !== target && !fs.existsSync(target) && fs.existsSync(legacy)) {
      fs.mkdirSync(path.dirname(target), { recursive: true });
      fs.copyFileSync(legacy, target, fs.constants.COPYFILE_EXCL);
      log.log('[GemMiner] migrated user state to ' + target);
    }
  } catch (error) {
    if (!error || error.code !== 'EEXIST') {
      log.error(
        '[GemMiner] could not migrate user state:',
        error && error.message ? error.message : error
      );
    }
  }
  return target;
}

async function withRequestTimeout(task, timeoutMs) {
  const controller = new AbortController();
  let timer = null;
  const timeout = new Promise((_resolve, reject) => {
    timer = setTimeout(() => {
      controller.abort();
      reject(new Error('Request timed out.'));
    }, timeoutMs);
  });
  try {
    return await Promise.race([
      Promise.resolve().then(() => task(controller.signal)),
      timeout,
    ]);
  } finally {
    if (timer) clearTimeout(timer);
  }
}

async function probeGemIndexServer(url, options = {}) {
  const fetchImpl = options.fetch || fetch;
  const timeoutMs = Number(options.timeoutMs) > 0 ? Number(options.timeoutMs) : 1500;
  try {
    return await withRequestTimeout(async (signal) => {
      const response = await fetchImpl(url, { method: 'GET', signal });
      if (!response.ok) return false;
      const html = await response.text();
      return String(html || '').includes('GEM Index');
    }, timeoutMs);
  } catch (_error) {
    return false;
  }
}

async function waitForServer(url, timeoutMs = 20000, options = {}) {
  const fetchImpl = options.fetch || fetch;
  const delay =
    options.delay || ((ms) => new Promise((resolve) => setTimeout(resolve, ms)));
  const shouldAbort = options.shouldAbort || null;
  const intervalMs = options.intervalMs || 300;
  const requestTimeoutMs = Number(options.requestTimeoutMs) > 0 ? Number(options.requestTimeoutMs) : 2000;
  const effectiveTimeout = Number(timeoutMs) > 0 ? Number(timeoutMs) : 20000;
  const start = Date.now();

  while (Date.now() - start < effectiveTimeout) {
    if (shouldAbort && shouldAbort()) return false;
    const remaining = Math.max(1, effectiveTimeout - (Date.now() - start));
    const perRequestTimeout = Math.max(1, Math.min(requestTimeoutMs, remaining));
    try {
      const res = await withRequestTimeout(
        (signal) => fetchImpl(url, { method: 'GET', signal }),
        perRequestTimeout
      );
      if (res && res.ok) return true;
    } catch (_e) {
      /* not up yet */
    }
    if (Date.now() - start >= effectiveTimeout) break;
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
  probeGemIndexServer,
  resolveUserStatePath,
  migrateLegacyUserState,
};
