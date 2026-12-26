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
  const result = startBackend({
    appPath: ROOT,
    env: {},
    platform: 'win32',
    findPython: () => 'python3',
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

test('Electron main and npm run backend share the probed launcher', () => {
  const main = fs.readFileSync(path.join(ROOT, 'electron', 'main.js'), 'utf8');
  const backend = fs.readFileSync(path.join(ROOT, 'electron', 'backend.js'), 'utf8');
  const pkg = JSON.parse(fs.readFileSync(path.join(ROOT, 'package.json'), 'utf8'));
  assert.ok(main.includes("require('./backend')"));
  assert.ok(main.includes('startBackend({'));
  assert.ok(main.includes('shouldAbort'));
  assert.ok(main.includes('npm run backend'));
  assert.ok(main.includes('app.quit();'));
  assert.ok(backend.includes('No Python with fastapi, uvicorn and python-multipart was found.'));
  assert.strictEqual(pkg.scripts.backend, 'node electron/backend.js');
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
