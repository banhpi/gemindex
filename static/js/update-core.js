/* GEM Index shared update helpers (browser, Electron and Node tests).
   Checks the latest public GitHub release for banhpi/gemindex and picks the
   right asset for the platform in use: .apk for Android, .exe for Windows. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.GemUpdateCore = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  var REPO = "banhpi/gemindex";
  var RELEASE_API_URL = "https://api.github.com/repos/" + REPO + "/releases/latest";
  var RELEASES_URL = "https://github.com/" + REPO + "/releases";
  var ASSET_EXTENSION = { android: ".apk", windows: ".exe" };

  function cleanVersion(value) {
    return String(value == null ? "" : value).trim().replace(/^v/i, "");
  }

  function parseVersion(value) {
    var text = cleanVersion(value).split("+")[0];
    var match = /^(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:-([0-9A-Za-z.-]+))?$/.exec(text);
    if (!match) return null;
    return {
      major: Number(match[1]),
      minor: Number(match[2] || 0),
      patch: Number(match[3] || 0),
      prerelease: match[4] ? match[4].split(".") : [],
    };
  }

  function comparePrerelease(a, b) {
    if (!a.length && !b.length) return 0;
    if (!a.length) return 1;
    if (!b.length) return -1;
    var length = Math.max(a.length, b.length);
    for (var i = 0; i < length; i++) {
      if (i >= a.length) return -1;
      if (i >= b.length) return 1;
      var left = a[i];
      var right = b[i];
      var leftNumeric = /^\d+$/.test(left);
      var rightNumeric = /^\d+$/.test(right);
      if (leftNumeric && rightNumeric) {
        var diff = Number(left) - Number(right);
        if (diff !== 0) return diff > 0 ? 1 : -1;
      } else if (leftNumeric !== rightNumeric) {
        return leftNumeric ? -1 : 1;
      } else if (left !== right) {
        return left > right ? 1 : -1;
      }
    }
    return 0;
  }

  function compareVersions(a, b) {
    var left = parseVersion(a);
    if (!left) throw new Error("Invalid version: " + a);
    var right = parseVersion(b);
    if (!right) throw new Error("Invalid version: " + b);
    var fields = ["major", "minor", "patch"];
    for (var i = 0; i < fields.length; i++) {
      var diff = left[fields[i]] - right[fields[i]];
      if (diff !== 0) return diff > 0 ? 1 : -1;
    }
    return comparePrerelease(left.prerelease, right.prerelease);
  }

  function isNewerVersion(currentVersion, latestVersion) {
    return compareVersions(latestVersion, currentVersion) > 0;
  }

  function formatBytes(bytes) {
    var value = Number(bytes) || 0;
    if (value <= 0) return "0 B";
    if (value < 1024) return value + " B";
    if (value < 1024 * 1024) return (value / 1024).toFixed(1) + " KB";
    if (value < 1024 * 1024 * 1024) return (value / (1024 * 1024)).toFixed(1) + " MB";
    return (value / (1024 * 1024 * 1024)).toFixed(2) + " GB";
  }

  function platformLabel(platform) {
    if (platform === "windows") return "Windows desktop";
    if (platform === "android") return "Android";
    return platform ? String(platform) : "App";
  }

  function pickAsset(assets, platform) {
    var extension = ASSET_EXTENSION[platform];
    if (!extension || !Array.isArray(assets)) return null;
    var candidates = assets.filter(function (asset) {
      if (!asset || !asset.name) return false;
      var name = String(asset.name);
      if (name.slice(-extension.length).toLowerCase() !== extension) return false;
      if (platform === "windows" && /\.blockmap$/i.test(name)) return false;
      return Boolean(asset.browser_download_url || asset.url);
    });
    if (!candidates.length) return null;
    function score(asset) {
      var name = String(asset.name).toLowerCase();
      var total = 0;
      if (platform === "windows" && /(setup|installer)/.test(name)) total += 10;
      if (platform === "android" && /(universal|release)/.test(name)) total += 5;
      if (/(beta|debug|test)/.test(name)) total -= 2;
      return total;
    }
    candidates.sort(function (a, b) {
      var diff = score(b) - score(a);
      if (diff !== 0) return diff;
      return String(a.name).localeCompare(String(b.name));
    });
    var picked = candidates[0];
    return {
      name: String(picked.name),
      size: Number(picked.size) || 0,
      downloadUrl: String(picked.browser_download_url || picked.url),
      contentType: String(picked.content_type || ""),
      digest: String(picked.digest || ""),
    };
  }

  function releaseVersion(release) {
    var tag = release && (release.tag_name || release.name);
    return cleanVersion(tag ? String(tag).replace(/\s+/g, "-") : "");
  }

  function normalizeRelease(release, platform) {
    if (!release || typeof release !== "object") throw new Error("No release data from GitHub.");
    var version = releaseVersion(release);
    if (!parseVersion(version)) throw new Error("GitHub release has an invalid version tag.");
    var tag = String(release.tag_name || ("v" + version));
    return {
      version: version,
      tag: tag,
      name: String(release.name || ("GEM Index " + version)),
      notes: String(release.body || ""),
      htmlUrl: String(release.html_url || (RELEASES_URL + "/tag/" + encodeURIComponent(tag))),
      publishedAt: String(release.published_at || ""),
      prerelease: Boolean(release.prerelease),
      asset: pickAsset(release.assets || [], platform),
    };
  }

  function evaluateRelease(currentVersion, release, platform) {
    var current = cleanVersion(currentVersion);
    if (!parseVersion(current)) throw new Error("Current app version is not valid: " + currentVersion);
    var result = {
      currentVersion: current,
      platform: platform,
      updateAvailable: false,
      release: null,
      asset: null,
    };
    if (!release) return result;
    var normalized = normalizeRelease(release, platform);
    result.release = normalized;
    result.asset = normalized.asset;
    result.updateAvailable = isNewerVersion(current, normalized.version);
    return result;
  }

  async function fetchLatestRelease(options) {
    options = options || {};
    var fetchImpl = options.fetchImpl || (typeof fetch === "function" ? fetch : null);
    if (!fetchImpl) throw new Error("No network fetch is available for the update check.");
    var timeoutMs = Number(options.timeoutMs) || 15000;
    var controller = typeof AbortController === "function" ? new AbortController() : null;
    var timer = controller ? setTimeout(function () { controller.abort(); }, timeoutMs) : null;
    var headers = { Accept: "application/vnd.github+json" };
    if (options.userAgent) headers["User-Agent"] = options.userAgent;
    try {
      var response;
      try {
        response = await fetchImpl(options.url || RELEASE_API_URL, {
          method: "GET",
          headers: headers,
          cache: "no-store",
          signal: controller ? controller.signal : undefined,
        });
      } catch (error) {
        if (error && error.name === "AbortError") {
          throw new Error("Update check timed out. Check your internet connection.");
        }
        throw new Error("Could not reach GitHub. Check your internet connection.");
      }
      if (response.status === 404) return null;
      if (response.status === 403 || response.status === 429) {
        throw new Error("GitHub rate limit reached. Try again later.");
      }
      if (!response.ok) throw new Error("GitHub returned HTTP " + response.status + ".");
      try {
        return await response.json();
      } catch (_error) {
        throw new Error("GitHub returned an unreadable response.");
      }
    } finally {
      if (timer) clearTimeout(timer);
    }
  }

  function validateAssetUrl(assetUrl, platform) {
    var extension = ASSET_EXTENSION[platform];
    if (!extension) throw new Error("Unsupported update platform: " + platform);
    var parsed;
    try {
      parsed = new URL(String(assetUrl || ""));
    } catch (_error) {
      throw new Error("Update asset link is not valid.");
    }
    var prefix = "/" + REPO + "/releases/download/";
    if (parsed.protocol !== "https:" || parsed.hostname !== "github.com" || parsed.pathname.indexOf(prefix) !== 0) {
      throw new Error("Update asset link is not from the GEM Index GitHub release.");
    }
    if (parsed.pathname.slice(-extension.length).toLowerCase() !== extension) {
      throw new Error("Update asset is not a " + extension + " file for this platform.");
    }
    return parsed.toString();
  }

  return {
    REPO: REPO,
    RELEASE_API_URL: RELEASE_API_URL,
    RELEASES_URL: RELEASES_URL,
    cleanVersion: cleanVersion,
    parseVersion: parseVersion,
    compareVersions: compareVersions,
    isNewerVersion: isNewerVersion,
    pickAsset: pickAsset,
    normalizeRelease: normalizeRelease,
    evaluateRelease: evaluateRelease,
    fetchLatestRelease: fetchLatestRelease,
    validateAssetUrl: validateAssetUrl,
    formatBytes: formatBytes,
    platformLabel: platformLabel,
  };
});
