// Tests for the Electron backend Python selector and shared launcher.
// Run: node tests/test_electron_python.js
const assert = require('assert');
const fs = require('fs');
const os = require('os');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const {
  REQUIRED_IMPORTS,
  findPython,
  pythonCandidates,
  probePython,
} = require(path.join(ROOT, 'electron', 'python.js'));
const {
  backendArgs,
  missingPythonMessage,
  startBackend,
  waitForServer,
  probeGemIndexServer,
  resolveUserStatePath,
  migrateLegacyUserState,
} = require(path.join(ROOT, 'electron', 'backend.js'));

const tests = [];
function test(name, fn) {
  tests.push({ name, fn });
}

test('required imports cover FastAPI, Uvicorn and multipart', () => {
  assert.ok(REQUIRED_IMPORTS.includes('fastapi'));
  assert.ok(REQUIRED_IMPORTS.includes('uvicorn'));
  assert.ok(REQUIRED_IMPORTS.includes('multipart'));
});

test('candidate order prefers env PYTHON, local venv, then PATH names', () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'gemminer-py-'));
  try {
    fs.mkdirSync(path.join(tmp, '.venv', 'Scripts'), { recursive: true });
    fs.writeFileSync(path.join(tmp, '.venv', 'Scripts', 'python.exe'), '');
    const venvPython = path.join(tmp, '.venv', 'Scripts', 'python.exe');
    const candidates = pythonCandidates(
      tmp,
      { PYTHON: 'C:/custom/python.exe' },
      'win32'
    );
    assert.deepStrictEqual(candidates, [
      'C:/custom/python.exe',
      venvPython,
      'python',
      'python3',
      'py',
    ]);

    const deduped = pythonCandidates(tmp, { PYTHON: 'python' }, 'win32');
    assert.strictEqual(deduped.filter((c) => c === 'python').length, 1);
    assert.strictEqual(deduped[0], 'python');
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});

test('packaged app path skips the project .venv candidate', () => {
  const candidates = pythonCandidates(
    'C:/app/resources/app.asar',
    {},
    'win32'
  );
  assert.deepStrictEqual(candidates, ['python', 'python3', 'py']);
});

test('findPython skips candidates that fail the import probe', () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'gemminer-py-'));
  try {
    fs.mkdirSync(path.join(tmp, '.venv', 'Scripts'), { recursive: true });
    fs.writeFileSync(path.join(tmp, '.venv', 'Scripts', 'python.exe'), '');
    const tried = [];
    const selected = findPython(tmp, {
      env: {},
      platform: 'win32',
      probe: (candidate) => {
        tried.push(candidate);
        return candidate === 'python3';
      },
    });
    assert.strictEqual(selected, 'python3');
    assert.strictEqual(tried.length, 3);
    assert.ok(tried[0].endsWith(path.join('.venv', 'Scripts', 'python.exe')));
    assert.deepStrictEqual(tried.slice(1), ['python', 'python3']);
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});

test('POSIX active venv falls back to a system Python outside the venv bin', () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'gemminer-py-posix-'));
  try {
    const venvBin = path.join(tmp, '.venv', 'bin');
    const sysBin = path.join(tmp, 'system', 'bin');
    fs.mkdirSync(venvBin, { recursive: true });
    fs.mkdirSync(sysBin, { recursive: true });
    const venvPython = path.join(venvBin, 'python');
    const sysPython3 = path.join(sysBin, 'python3');
    fs.writeFileSync(venvPython, '');
    fs.writeFileSync(sysPython3, '');
    const env = {
      PATH: [venvBin, sysBin].join(':'),
      VIRTUAL_ENV: path.join(tmp, '.venv'),
    };

    const candidates = pythonCandidates(tmp, env, 'linux');
    assert.deepStrictEqual(candidates.slice(0, 3), [venvPython, 'python', 'python3']);
    assert.ok(candidates.includes(sysPython3), `missing ${sysPython3} in ${candidates}`);
    assert.ok(!candidates.some((c) => c.endsWith(path.join(venvBin, 'python3'))));

    const tried = [];
    const selected = findPython(tmp, {
      env,
      platform: 'linux',
      probe: (candidate) => {
        tried.push(candidate);
        return candidate === sysPython3;
      },
    });
    assert.strictEqual(selected, sysPython3);
    assert.ok(tried.includes('python'));
    assert.ok(tried.includes('python3'));
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});

test('findPython returns null when no candidate has the dependencies', () => {
  const selected = findPython(ROOT, {
    env: {},
    platform: 'win32',
    probe: () => false,
  });
  assert.strictEqual(selected, null);
});

test('this machine has a Python that can run the backend', () => {
  const selected = findPython(ROOT);
  assert.ok(selected, 'no working Python found; install requirements.txt');
  assert.strictEqual(probePython(selected), true);
});

test('backend arguments target the local uvicorn server', () => {
  assert.deepStrictEqual(backendArgs(8000), [
    '-m', 'uvicorn', 'server:app', '--host', '127.0.0.1', '--port', '8000',
  ]);
  assert.deepStrictEqual(backendArgs(8099, '127.0.0.1').slice(-2), ['--port', '8099']);
});

test('startBackend stops with a clear message when no Python is found', () => {
  const errors = [];
  let spawned = false;
  const result = startBackend({
    appPath: ROOT,
    env: {},
    platform: 'win32',
    findPython: () => null,
    spawn: () => { spawned = true; },
    log: { log() {}, error: (msg) => errors.push(msg) },
  });
  assert.strictEqual(result.ok, false);
  assert.strictEqual(spawned, false);
  assert.ok(result.error.includes('No Python with fastapi, uvicorn and python-multipart was found.'));
  assert.ok(result.error.includes('Tried:'));
  assert.strictEqual(errors.length, 1);
  assert.ok(errors[0].startsWith('[GemMiner] '));
  assert.ok(missingPythonMessage(ROOT, { env: {}, platform: 'win32' }).includes('python'));
});

test('startBackend spawns uvicorn with the selected interpreter', () => {
  const calls = [];
  const child = {};
  const logs = [];
  let findOptions = null;
  const env = { GEM_INDEX_STATE_FILE: path.join(ROOT, 'user_state.json') };
  const result = startBackend({
    appPath: ROOT,
    env,
    platform: 'win32',
    resourcesPath: 'C:/app/resources',
    findPython: (_appPath, options) => {
      findOptions = options;
      return 'python3';
    },
    spawn: (cmd, args, opts) => {
      calls.push({ cmd, args, opts });
      return child;
    },
    log: { log: (...parts) => logs.push(parts.join(' ')), error() {} },
  });
  assert.strictEqual(result.ok, true);
  assert.strictEqual(result.child, child);
  assert.strictEqual(calls.length, 1);
  assert.strictEqual(calls[0].cmd, 'python3');
  assert.deepStrictEqual(calls[0].args, backendArgs());
  assert.strictEqual(calls[0].opts.cwd, ROOT);
  assert.strictEqual(calls[0].opts.windowsHide, true, 'packaged backend must not open a console window');
  assert.strictEqual(calls[0].opts.env, env, 'backend receives the state-file environment');
  assert.strictEqual(findOptions.resourcesPath, 'C:/app/resources');
  assert.ok(logs[0].startsWith('[GemMiner] starting backend: python3'));
});

test('waitForServer succeeds on an OK response', async () => {
  let calls = 0;
  const ready = await waitForServer('http://127.0.0.1:8000', 100, {
    async fetch() {
      calls += 1;
      if (calls < 2) throw new Error('not up');
      return { ok: true };
    },
    delay: () => Promise.resolve(),
  });
  assert.strictEqual(ready, true);
  assert.strictEqual(calls, 2);
});

test('waitForServer aborts early when the backend exits before ready', async () => {
  let aborted = false;
  let calls = 0;
  const ready = await waitForServer('http://127.0.0.1:8000', 20000, {
    async fetch() {
      calls += 1;
      throw new Error('connection refused');
    },
    shouldAbort: () => {
      if (calls >= 1) aborted = true;
      return aborted;
    },
    delay: () => Promise.resolve(),
  });
  assert.strictEqual(ready, false);
  assert.strictEqual(aborted, true);
  assert.ok(calls <= 2, 'should stop polling soon after abort');
});

test('waitForServer times out a hanging request instead of waiting forever', async () => {
  const started = Date.now();
  let calls = 0;
  const ready = await waitForServer('http://127.0.0.1:8000', 80, {
    requestTimeoutMs: 20,
    intervalMs: 5,
    async fetch() {
      calls += 1;
      return new Promise(() => {});
    },
  });
  assert.strictEqual(ready, false);
  assert.ok(calls >= 1);
  assert.ok(Date.now() - started < 1000, 'hanging fetch must be cut off by the per-request timeout');
});

test('probeGemIndexServer recognizes GEM Index and times out stalled probes', async () => {
  const okFetch = async () => ({ ok: true, text: async () => '<title>GEM Index</title>' });
  assert.strictEqual(await probeGemIndexServer('http://127.0.0.1:8000', { fetch: okFetch }), true);
  const otherFetch = async () => ({ ok: true, text: async () => '<title>Other app</title>' });
  assert.strictEqual(await probeGemIndexServer('http://127.0.0.1:8000', { fetch: otherFetch }), false);
  const started = Date.now();
  assert.strictEqual(
    await probeGemIndexServer('http://127.0.0.1:8000', { timeoutMs: 30, fetch: async () => new Promise(() => {}) }),
    false
  );
  assert.ok(Date.now() - started < 1000, 'stalled server probes must not block startup');
});

test('packaged backend state path migrates legacy state once and keeps existing data', () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'gemminer-state-'));
  try {
    const appPath = path.join(tmp, 'resources', 'app');
    const userDataDir = path.join(tmp, 'userData');
    fs.mkdirSync(appPath, { recursive: true });
    const legacy = path.join(appPath, 'user_state.json');
    fs.writeFileSync(legacy, JSON.stringify({ owned: [4010610010] }));
    const log = { log() {}, error() {} };
    const target = migrateLegacyUserState({ isPackaged: true, appPath, userDataDir, log });
    assert.strictEqual(target, path.join(userDataDir, 'user_state.json'));
    assert.strictEqual(fs.readFileSync(target, 'utf8'), fs.readFileSync(legacy, 'utf8'));
    fs.writeFileSync(target, JSON.stringify({ owned: [9] }));
    migrateLegacyUserState({ isPackaged: true, appPath, userDataDir, log });
    assert.deepStrictEqual(JSON.parse(fs.readFileSync(target, 'utf8')).owned, [9]);
    assert.strictEqual(
      resolveUserStatePath({ isPackaged: false, appPath, userDataDir }),
      legacy,
      'dev runs keep state next to the backend'
    );
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});

test('Electron main and npm run backend share the probed launcher', () => {
  const main = fs.readFileSync(path.join(ROOT, 'electron', 'main.js'), 'utf8');
  const backend = fs.readFileSync(path.join(ROOT, 'electron', 'backend.js'), 'utf8');
  const pkg = JSON.parse(fs.readFileSync(path.join(ROOT, 'package.json'), 'utf8'));
  assert.ok(main.includes("require('./backend')"));
  assert.ok(main.includes('startBackend({'));
  assert.ok(main.includes('shouldAbort'));
  assert.ok(main.includes('npm run backend'));
  assert.ok(main.includes('app.quit();'));
  assert.ok(main.includes('process.env.GEM_INDEX_STATE_FILE'));
  assert.ok(main.includes('GEM_INDEX_STATE_FILE'));
  assert.ok(main.includes('migrateLegacyUserState'));
  assert.ok(main.includes('probeGemIndexServer(URL)'));
  assert.ok(backend.includes('No Python with fastapi, uvicorn and python-multipart was found.'));
  assert.strictEqual(pkg.scripts.backend, 'node electron/backend.js');
});

test('bundled runtime is tried after PYTHON and before venv or PATH', () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'gemminer-py-bundle-'));
  try {
    fs.mkdirSync(path.join(tmp, '.venv', 'Scripts'), { recursive: true });
    const venvPython = path.join(tmp, '.venv', 'Scripts', 'python.exe');
    fs.writeFileSync(venvPython, '');
    const resourcesPath = path.join(tmp, 'resources');
    const bundled = path.join(resourcesPath, 'python', 'python.exe');
    const candidates = pythonCandidates(tmp, {}, 'win32', { resourcesPath });
    assert.deepStrictEqual(candidates, [bundled, venvPython, 'python', 'python3', 'py']);
    const withEnv = pythonCandidates(tmp, { PYTHON: 'C:/custom/python.exe' }, 'win32', { resourcesPath });
    assert.strictEqual(withEnv[0], 'C:/custom/python.exe');
    assert.strictEqual(withEnv[1], bundled);
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});

test('source checkout uses build/python-runtime on Windows only', () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'gemminer-py-dev-'));
  try {
    const runtimeDir = path.join(tmp, 'build', 'python-runtime');
    fs.mkdirSync(runtimeDir, { recursive: true });
    const bundled = path.join(runtimeDir, 'python.exe');
    fs.writeFileSync(bundled, '');
    assert.strictEqual(pythonCandidates(tmp, {}, 'win32')[0], bundled);
    assert.strictEqual(pythonCandidates(tmp, {}, 'linux')[0], 'python');
    const packaged = pythonCandidates('C:/app/resources/app.asar', {}, 'win32', {
      resourcesPath: 'C:/app/resources',
    });
    assert.strictEqual(packaged[0], path.join('C:/app/resources', 'python', 'python.exe'));
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});

test('findPython selects the bundled runtime from resourcesPath on Windows', () => {
  const resourcesPath = path.join(os.tmpdir(), 'gem-resources');
  const bundled = path.join(resourcesPath, 'python', 'python.exe');
  const tried = [];
  const selected = findPython('C:/app/resources/app', {
    env: {},
    platform: 'win32',
    resourcesPath,
    probe: (candidate) => {
      tried.push(candidate);
      return candidate === bundled;
    },
  });
  assert.strictEqual(selected, bundled);
  assert.strictEqual(tried[0], bundled);
  assert.strictEqual(tried.length, 1);
});

test('bundled runtime probe ignores host Python environment variables', () => {
  const resourcesPath = path.join(os.tmpdir(), 'gem-resources-env');
  const bundled = path.join(resourcesPath, 'python', 'python.exe');
  const env = {
    PATH: 'C:/Windows/System32',
    PYTHONPATH: 'C:/other/site-packages',
    PYTHONHOME: 'C:/other/python',
    GEM_INDEX_STATE_FILE: 'C:/state/user_state.json',
  };
  const seen = [];
  const selected = findPython('C:/app/resources/app', {
    env,
    platform: 'win32',
    resourcesPath,
    probe: (candidate, options) => {
      seen.push({ candidate, env: options && options.env });
      return candidate === bundled;
    },
  });
  assert.strictEqual(selected, bundled);
  assert.strictEqual(seen.length, 1);
  assert.strictEqual(seen[0].env.PYTHONNOUSERSITE, '1');
  assert.strictEqual(seen[0].env.PYTHONPATH, undefined);
  assert.strictEqual(seen[0].env.PYTHONHOME, undefined);
  assert.strictEqual(seen[0].env.GEM_INDEX_STATE_FILE, 'C:/state/user_state.json');
  assert.strictEqual(seen[0].env.PATH, 'C:/Windows/System32');
});

test('non-bundled Python candidates keep the caller environment', () => {
  const env = { PATH: 'C:/Windows/System32', PYTHONPATH: 'C:/other/site-packages' };
  let seenEnv = null;
  const selected = findPython(ROOT, {
    env,
    platform: 'win32',
    probe: (candidate, options) => {
      seenEnv = options && options.env;
      return candidate === 'python';
    },
  });
  assert.strictEqual(selected, 'python');
  assert.strictEqual(seenEnv, env);
});

test('startBackend strips host Python variables for the bundled runtime', () => {
  const resourcesPath = path.join(os.tmpdir(), 'gem-resources-start');
  const bundled = path.join(resourcesPath, 'python', 'python.exe');
  const env = {
    GEM_INDEX_STATE_FILE: 'C:/state/user_state.json',
    PYTHONPATH: 'C:/other/site-packages',
    PYTHONHOME: 'C:/other/python',
  };
  let spawned = null;
  const result = startBackend({
    appPath: 'C:/app/resources/app',
    resourcesPath,
    env,
    platform: 'win32',
    findPython: () => bundled,
    spawn: (cmd, args, opts) => {
      spawned = { cmd, args, opts };
      return {};
    },
    log: { log() {}, error() {} },
  });
  assert.strictEqual(result.ok, true);
  assert.strictEqual(spawned.cmd, bundled);
  assert.strictEqual(spawned.opts.env.PYTHONNOUSERSITE, '1');
  assert.strictEqual(spawned.opts.env.PYTHONPATH, undefined);
  assert.strictEqual(spawned.opts.env.PYTHONHOME, undefined);
  assert.strictEqual(spawned.opts.env.GEM_INDEX_STATE_FILE, 'C:/state/user_state.json');
  assert.strictEqual(env.PYTHONPATH, 'C:/other/site-packages', 'caller env is not modified');
});

test('Windows package includes the prepared Python runtime', () => {
  const pkg = JSON.parse(fs.readFileSync(path.join(ROOT, 'package.json'), 'utf8'));
  assert.ok(pkg.scripts.predist.includes('build_app_icon.py'));
  assert.ok(pkg.scripts.predist.includes('tools/prepare_windows_python.py'));
  const extra = (pkg.build.win && pkg.build.win.extraResources) || [];
  assert.ok(extra.some((entry) => entry.from === 'build/python-runtime' && entry.to === 'python'));
  const main = fs.readFileSync(path.join(ROOT, 'electron', 'main.js'), 'utf8');
  assert.ok(main.includes('app.isPackaged ? process.resourcesPath'));
  const readme = fs.readFileSync(path.join(ROOT, 'README.md'), 'utf8');
  assert.ok(readme.includes('includes its own Python runtime'));
  const lock = fs.readFileSync(path.join(ROOT, 'tools', 'requirements_windows.txt'), 'utf8');
  assert.ok(lock.includes('fastapi==0.163.2'));
  assert.ok(lock.includes('uvicorn==0.54.0'));
  assert.ok(lock.includes('python-multipart==0.0.34'));
  const prepare = fs.readFileSync(path.join(ROOT, 'tools', 'prepare_windows_python.py'), 'utf8');
  assert.ok(prepare.includes('requirements_windows.txt'));
  assert.ok(prepare.includes('RUNTIME_SHA256 = "51ce1061f62891598a63d3adefd55d4e6381ac82f2d2dbc7fe352511789831da"'));
});

(async () => {
  let passed = 0;
  try {
    for (const { name, fn } of tests) {
      await fn();
      passed += 1;
      console.log(`ok - ${name}`);
    }
    console.log(`\nElectron Python selector results: ${passed} passed, 0 failed`);
  } catch (err) {
    console.error(`not ok - ${tests[passed].name}`);
    console.error(err);
    process.exit(1);
  }
})();
