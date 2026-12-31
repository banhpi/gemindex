// GEM Index Windows updater: checks the public GitHub release and downloads
// the latest Windows installer (.exe) into the user's Downloads folder.
const crypto = require('crypto');
const fs = require('fs');
const fsp = fs.promises;
const path = require('path');
const { Readable, Transform } = require('stream');
const { pipeline } = require('stream/promises');
const core = require('../static/js/update-core.js');

const USER_AGENT = 'GEM-Index-Windows';
const DEFAULT_DOWNLOAD_TIMEOUT_MS = 15 * 60 * 1000;

async function checkForUpdates(options = {}) {
  const currentVersion = options.currentVersion || '0.0.0';
  const platform = options.platform || 'windows';
  const release = await core.fetchLatestRelease({
    fetchImpl: options.fetchImpl,
    userAgent: USER_AGENT,
    timeoutMs: options.timeoutMs,
    url: options.url,
  });
  return core.evaluateRelease(currentVersion, release, platform);
}

function safeInstallerName(asset) {
  const raw = String((asset && asset.name) || '');
  const base = path.basename(raw).replace(/[^A-Za-z0-9._ -]/g, '_');
  if (!/\.exe$/i.test(base)) {
    throw new Error('Update asset is not a Windows installer.');
  }
  return base;
}

function normalizeSha256(digest) {
  const value = String(digest || '').trim().toLowerCase().replace(/^sha256:/, '');
  return /^[0-9a-f]{64}$/.test(value) ? value : '';
}

function isAllowedInstallerPath(filePath, downloadsDir) {
  if (!filePath || !downloadsDir) return false;
  const root = path.resolve(downloadsDir);
  const resolved = path.resolve(String(filePath));
  const prefix = root.endsWith(path.sep) ? root : root + path.sep;
  if (!resolved.toLowerCase().startsWith(prefix.toLowerCase())) return false;
  return /\.exe$/i.test(resolved);
}

async function downloadUpdate(asset, options = {}) {
  core.validateAssetUrl(asset && asset.downloadUrl, 'windows');
  const destDir = options.destDir;
  if (!destDir) throw new Error('No download folder was set.');
  const fetchImpl = options.fetchImpl || fetch;
  await fsp.mkdir(destDir, { recursive: true });
  const fileName = options.fileName || safeInstallerName(asset);
  const dest = path.join(destDir, fileName);
  const part = dest + '.part';

  const timeoutMs = Number(options.timeoutMs) > 0
    ? Number(options.timeoutMs)
    : DEFAULT_DOWNLOAD_TIMEOUT_MS;
  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  try {
    let response;
    try {
      response = await fetchImpl(asset.downloadUrl, {
        method: 'GET',
        redirect: 'follow',
        headers: { 'User-Agent': USER_AGENT },
        signal: controller.signal,
      });
    } catch (error) {
      if (timedOut || (error && error.name === 'AbortError')) {
        throw new Error('Update download timed out. Check your internet connection.');
      }
      throw new Error('Could not reach GitHub to download the update.');
    }
    if (!response.ok) {
      throw new Error('Update download failed (HTTP ' + response.status + ').');
    }
    if (!response.body) {
      throw new Error('Update download failed: GitHub returned an empty file.');
    }

    const expectedSize = Number(asset.size) || 0;
    const contentLength = Number(response.headers.get('content-length')) || 0;
    if (expectedSize > 0 && contentLength > 0 && contentLength !== expectedSize) {
      throw new Error('Update file size does not match the release asset.');
    }
    const expectedSha256 = normalizeSha256(asset.digest);
    const hash = expectedSha256 ? crypto.createHash('sha256') : null;
    const total = expectedSize || contentLength || 0;
    let received = 0;
    let lastReport = 0;
    const counter = new Transform({
      transform(chunk, _encoding, callback) {
        received += chunk.length;
        if (hash) hash.update(chunk);
        const now = Date.now();
        if (typeof options.onProgress === 'function' && (now - lastReport >= 250 || (total > 0 && received >= total))) {
          lastReport = now;
          options.onProgress({ received, total });
        }
        callback(null, chunk);
      },
    });

    try {
      await pipeline(
        Readable.fromWeb(response.body),
        counter,
        fs.createWriteStream(part),
        { signal: controller.signal }
      );
      if (expectedSize > 0 && received !== expectedSize) {
        throw new Error('Update file size does not match the release asset.');
      }
      if (contentLength > 0 && received !== contentLength) {
        throw new Error('Update download was incomplete.');
      }
      if (hash) {
        const actual = hash.digest('hex');
        if (actual !== expectedSha256) {
          throw new Error('Update file failed verification. Try again.');
        }
      }
      await fsp.rm(dest, { force: true });
      await fsp.rename(part, dest);
    } catch (error) {
      try { await fsp.rm(part, { force: true }); } catch (_cleanupError) { /* ignore */ }
      if (timedOut || (error && error.name === 'AbortError')) {
        throw new Error('Update download timed out. Check your internet connection.');
      }
      const message = error && error.message ? error.message : 'unknown error';
      if (/verification|size does not match|incomplete/i.test(message)) throw new Error(message);
      throw new Error('Could not save the update file: ' + message);
    }
    return { path: dest, fileName, size: received, total };
  } finally {
    clearTimeout(timer);
  }
}

module.exports = {
  checkForUpdates,
  downloadUpdate,
  safeInstallerName,
  normalizeSha256,
  isAllowedInstallerPath,
};
