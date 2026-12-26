// GEM Index Windows updater: checks the public GitHub release and downloads
// the latest Windows installer (.exe) into the user's Downloads folder.
const fs = require('fs');
const fsp = fs.promises;
const path = require('path');
const { Readable, Transform } = require('stream');
const { pipeline } = require('stream/promises');
const core = require('../static/js/update-core.js');

const USER_AGENT = 'GEM-Index-Windows';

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

async function downloadUpdate(asset, options = {}) {
  core.validateAssetUrl(asset && asset.downloadUrl, 'windows');
  const destDir = options.destDir;
  if (!destDir) throw new Error('No download folder was set.');
  const fetchImpl = options.fetchImpl || fetch;
  await fsp.mkdir(destDir, { recursive: true });
  const fileName = options.fileName || safeInstallerName(asset);
  const dest = path.join(destDir, fileName);
  const part = dest + '.part';

  let response;
  try {
    response = await fetchImpl(asset.downloadUrl, {
      method: 'GET',
      redirect: 'follow',
      headers: { 'User-Agent': USER_AGENT },
    });
  } catch (_error) {
    throw new Error('Could not reach GitHub to download the update.');
  }
  if (!response.ok) {
    throw new Error('Update download failed (HTTP ' + response.status + ').');
  }
  if (!response.body) {
    throw new Error('Update download failed: GitHub returned an empty file.');
  }

  const total = Number(response.headers.get('content-length')) || Number(asset.size) || 0;
  let received = 0;
  let lastReport = 0;
  const counter = new Transform({
    transform(chunk, _encoding, callback) {
      received += chunk.length;
      const now = Date.now();
      if (typeof options.onProgress === 'function' && (now - lastReport >= 250 || (total > 0 && received >= total))) {
        lastReport = now;
        options.onProgress({ received, total });
      }
      callback(null, chunk);
    },
  });

  try {
    await pipeline(Readable.fromWeb(response.body), counter, fs.createWriteStream(part));
    await fsp.rm(dest, { force: true });
    await fsp.rename(part, dest);
  } catch (error) {
    try { await fsp.rm(part, { force: true }); } catch (_cleanupError) { /* ignore */ }
    throw new Error('Could not save the update file: ' + (error && error.message ? error.message : 'unknown error'));
  }
  return { path: dest, fileName, size: received, total };
}

module.exports = {
  checkForUpdates,
  downloadUpdate,
  safeInstallerName,
};
