// Chooses a Python interpreter that can run the local FastAPI backend.
// The active virtualenv may not have the backend packages installed, so each
// candidate is probed instead of trusting the first name found on PATH.
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');

const REQUIRED_IMPORTS = 'import fastapi, uvicorn, multipart';

function pathExists(value) {
  try {
    return fs.existsSync(value);
  } catch (_e) {
    return false;
  }
}

const BUNDLED_ENV_DROP = ['PYTHONHOME', 'PYTHONPATH', 'PYTHONSTARTUP', 'PYTHONUSERBASE'];

// The bundled runtime must ignore Python variables from any Python installed on
// the host, so another install cannot change which packages it loads.
function isolatedPythonEnv(env = process.env) {
  const clean = {};
  for (const [key, value] of Object.entries(env || {})) {
    if (BUNDLED_ENV_DROP.includes(key.toUpperCase())) continue;
    clean[key] = value;
  }
  clean.PYTHONNOUSERSITE = '1';
  return clean;
}

// Packaged builds keep the runtime in resources/python; a source checkout can
// use build/python-runtime after running the prepare script.
function bundledRuntimeCandidates(appPath, platform = process.platform, options = {}) {
  if (platform !== 'win32') return [];
  const bundled = [];
  if (options.resourcesPath) {
    bundled.push(path.join(options.resourcesPath, 'python', 'python.exe'));
  }
  if (appPath && !appPath.includes('app.asar')) {
    const local = path.join(appPath, 'build', 'python-runtime', 'python.exe');
    if (pathExists(local)) bundled.push(local);
  }
  return bundled;
}

function isBundledPython(candidate, appPath, platform = process.platform, options = {}) {
  if (!candidate || platform !== 'win32') return false;
  const key = String(candidate).toLowerCase();
  return bundledRuntimeCandidates(appPath, platform, options).some(
    (value) => value.toLowerCase() === key
  );
}

function pythonCandidates(appPath, env = process.env, platform = process.platform, options = {}) {
  const candidates = [];
  const isWindows = platform === 'win32';
  const add = (value) => {
    if (!value) return;
    const key = isWindows ? value.toLowerCase() : value;
    if (!candidates.some((c) => (isWindows ? c.toLowerCase() : c) === key)) {
      candidates.push(value);
    }
  };

  add(env.PYTHON);

  // Prefer the Python runtime bundled in the Windows app so it starts without
  // a system Python.
  for (const bundled of bundledRuntimeCandidates(appPath, platform, options)) add(bundled);

  // Prefer the project virtualenv only when it is present and runnable.
  let projectVenvBin = null;
  if (appPath && !appPath.includes('app.asar')) {
    projectVenvBin = isWindows
      ? path.join(appPath, '.venv', 'Scripts')
      : path.join(appPath, '.venv', 'bin');
    const venvPython = isWindows
      ? path.join(projectVenvBin, 'python.exe')
      : path.join(projectVenvBin, 'python');
    if (pathExists(venvPython)) add(venvPython);
  }

  add('python');
  add('python3');

  if (isWindows) {
    add('py');
    return candidates;
  }

  // On POSIX an activated virtualenv puts its bin dir first on PATH, so bare
  // python and python3 can both point at the incomplete venv. Add absolute
  // interpreter paths from the rest of PATH, plus common system locations.
  const normalizeDir = (dir) => path.resolve(dir);
  const skipDirs = new Set();
  if (projectVenvBin) skipDirs.add(normalizeDir(projectVenvBin));
  if (env.VIRTUAL_ENV) skipDirs.add(normalizeDir(path.join(env.VIRTUAL_ENV, 'bin')));

  const fallbackDirs = [];
  const seenDirs = new Set();
  const addDir = (dir) => {
    if (!dir) return;
    const resolved = normalizeDir(dir);
    if (seenDirs.has(resolved)) return;
    seenDirs.add(resolved);
    fallbackDirs.push(resolved);
  };

  for (const dir of String(env.PATH || '').split(':')) {
    if (!dir) continue;
    if (skipDirs.has(normalizeDir(dir))) continue;
    addDir(dir);
  }
  for (const dir of ['/usr/local/bin', '/usr/bin', '/opt/homebrew/bin']) addDir(dir);

  for (const dir of fallbackDirs) {
    for (const name of ['python3', 'python']) {
      const candidate = path.join(dir, name);
      if (pathExists(candidate)) add(candidate);
    }
  }
  return candidates;
}

function probePython(candidate, options = {}) {
  const result = spawnSync(candidate, ['-c', REQUIRED_IMPORTS], {
    stdio: 'ignore',
    timeout: options.timeoutMs || 5000,
    windowsHide: true,
    env: options.env || process.env,
  });
  return !result.error && result.status === 0;
}

function findPython(appPath, options = {}) {
  const env = options.env || process.env;
  const platform = options.platform || process.platform;
  const probe = options.probe || probePython;
  const context = { resourcesPath: options.resourcesPath };
  const candidates = pythonCandidates(appPath, env, platform, context);
  for (const candidate of candidates) {
    const probeEnv = isBundledPython(candidate, appPath, platform, context)
      ? isolatedPythonEnv(env)
      : env;
    if (probe(candidate, { env: probeEnv })) return candidate;
  }
  return null;
}

module.exports = {
  REQUIRED_IMPORTS,
  bundledRuntimeCandidates,
  findPython,
  isBundledPython,
  isolatedPythonEnv,
  pythonCandidates,
  probePython,
};
