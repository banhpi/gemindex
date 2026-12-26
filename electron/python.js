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

function pythonCandidates(appPath, env = process.env, platform = process.platform) {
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
  });
  return !result.error && result.status === 0;
}

function findPython(appPath, options = {}) {
  const env = options.env || process.env;
  const platform = options.platform || process.platform;
  const probe = options.probe || probePython;
  for (const candidate of pythonCandidates(appPath, env, platform)) {
    if (probe(candidate)) return candidate;
  }
  return null;
}

module.exports = {
  REQUIRED_IMPORTS,
  findPython,
  pythonCandidates,
  probePython,
};
