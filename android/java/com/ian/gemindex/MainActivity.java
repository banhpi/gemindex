package com.ian.gemindex;

import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.res.AssetManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.util.Log;
import android.webkit.ConsoleMessage;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.regex.Pattern;

public class MainActivity extends Activity {
    private static final String TAG = "GemIndexWeb";
    private static final String APP_HOST = "gemindex.local";
    private static final String START_URL = "https://gemindex.local/index.html";
    private static final String PREFS = "gem_index_beta";
    private static final String KEY_STATE = "state";
    private static final String KEY_STATE_CORRUPT_BACKUP = "state_corrupt_backup";
    private static final String APP_VERSION_FALLBACK = "1.2.1";
    private static final Pattern COLLECTION_OWNED_PATTERN = Pattern.compile("^(?:h:\\d+:\\d+|i:\\d+:\\d+|p:\\d+|m:\\d+:\\d+:\\d+)$");
    private static final Pattern COLLECTION_BOOKMARK_PATTERN = Pattern.compile("^(?:hero-group:\\d+|item-group:\\d+|pet:\\d+|monster-group:\\d+|monster:\\d+:\\d+)$");
    private static final Pattern COLLECTION_HERO_GROW_KEY_PATTERN = Pattern.compile("^(?:\\d+|h:\\d+):[012]$");
    private static final int MAX_COLLECTION_OWNED = 12000;
    private static final int MAX_COLLECTION_BOOKMARKS = 2000;
    private static final int MAX_COLLECTION_HERO_GROW = 500;
    private static final int MAX_COLLECTION_HERO_GROW_VALUE = 99999;
    private static final String UPDATE_API_URL = "https://api.github.com/repos/banhpi/gemindex/releases/latest";
    private static final String UPDATE_APK_PREFIX = "https://github.com/banhpi/gemindex/releases/download/";
    private static final int UPDATE_CONNECT_TIMEOUT_MS = 15000;
    private static final int UPDATE_READ_TIMEOUT_MS = 60000;

    private WebView webView;
    private AssetManager assets;
    private SharedPreferences prefs;
    private final Map<String, String> imageAliases = new HashMap<String, String>();
    private final Object storeLock = new Object();
    private final AtomicBoolean updateDownloadActive = new AtomicBoolean(false);

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        assets = getAssets();
        loadImageAliases();
        prefs = getSharedPreferences(PREFS, MODE_PRIVATE);

        getWindow().setStatusBarColor(Color.rgb(11, 15, 25));
        getWindow().setNavigationBarColor(Color.rgb(11, 15, 25));

        webView = new WebView(this);
        webView.setBackgroundColor(Color.rgb(11, 15, 25));

        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setJavaScriptCanOpenWindowsAutomatically(false);
        settings.setSupportMultipleWindows(false);
        settings.setSupportZoom(false);
        settings.setTextZoom(100);
        settings.setBuiltInZoomControls(false);
        settings.setDisplayZoomControls(false);
        settings.setCacheMode(WebSettings.LOAD_NO_CACHE);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);

        webView.addJavascriptInterface(new StoreBridge(), "GemAndroid");
        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onConsoleMessage(ConsoleMessage message) {
                Log.d(TAG, message.message() + " [" + message.sourceId() + ":" + message.lineNumber() + "]");
                return true;
            }
        });
        webView.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                if (uri == null || !APP_HOST.equals(uri.getHost())) {
                    return null;
                }
                String method = request.getMethod();
                if (method != null && !"GET".equals(method) && !"HEAD".equals(method)) {
                    return notFound();
                }
                return serveAsset(uri.getPath());
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                if (uri == null) return true;
                if (APP_HOST.equals(uri.getHost())) return false;
                String scheme = uri.getScheme();
                if ("http".equals(scheme) || "https".equals(scheme)) {
                    try {
                        Intent browserIntent = new Intent(Intent.ACTION_VIEW, uri);
                        browserIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                        startActivity(browserIntent);
                    } catch (Exception e) {
                        Log.d(TAG, "External link launch failed");
                    }
                }
                return true;
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                Log.d(TAG, "Page finished: " + url);
            }
        });

        setContentView(webView);
        webView.loadUrl(START_URL);
    }

    @Override
    public void onBackPressed() {
        webView.evaluateJavascript(
            "(function(){try{return window.__gemAndroidBack && window.__gemAndroidBack() === true;}catch(e){return false;}})()",
            new ValueCallback<String>() {
                @Override
                public void onReceiveValue(String value) {
                    if (!"true".equals(value)) {
                        finish();
                    }
                }
            });
    }

    @Override
    protected void onDestroy() {
        if (webView != null) {
            webView.stopLoading();
            webView.destroy();
            webView = null;
        }
        super.onDestroy();
    }

    private void loadImageAliases() {
        try (InputStream in = assets.open("www/image_aliases.json")) {
            java.io.ByteArrayOutputStream buffer = new java.io.ByteArrayOutputStream();
            byte[] chunk = new byte[8192];
            int read;
            while ((read = in.read(chunk)) != -1) {
                buffer.write(chunk, 0, read);
            }
            JSONObject map = new JSONObject(new String(buffer.toByteArray(), StandardCharsets.UTF_8));
            java.util.Iterator<String> keys = map.keys();
            while (keys.hasNext()) {
                String key = keys.next();
                String value = map.optString(key, "");
                if (!key.isEmpty() && !value.isEmpty()) {
                    imageAliases.put(key, value);
                }
            }
            Log.d(TAG, "Loaded image aliases: " + imageAliases.size());
        } catch (Exception e) {
            Log.d(TAG, "No packaged image aliases");
        }
    }

    private WebResourceResponse serveAsset(String path) {
        String clean = path == null ? "" : path;
        if (clean.startsWith("/")) {
            clean = clean.substring(1);
        }
        if (clean.isEmpty()) {
            clean = "index.html";
        }
        if (clean.contains("..") || clean.contains("\\")) {
            return notFound();
        }
        String assetPath = "www/" + clean;
        String mime = mimeTypeFor(clean);
        InputStream stream;
        try {
            stream = assets.open(assetPath);
        } catch (IOException first) {
            InputStream fallback = null;
            String servedName = clean;
            String lookupName = clean;
            if (clean.toLowerCase(Locale.US).endsWith(".png")) {
                String webpClean = clean.substring(0, clean.length() - 4) + ".webp";
                lookupName = webpClean;
                try {
                    fallback = assets.open("www/" + webpClean);
                    servedName = webpClean;
                } catch (IOException second) {
                    fallback = null;
                }
            }
            if (fallback == null) {
                String aliased = imageAliases.get(lookupName);
                if (aliased != null) {
                    try {
                        fallback = assets.open("www/" + aliased);
                        servedName = aliased;
                    } catch (IOException third) {
                        fallback = null;
                    }
                }
            }
            if (fallback == null) {
                Log.w(TAG, "Missing asset: " + assetPath);
                return notFound();
            }
            stream = fallback;
            mime = mimeTypeFor(servedName);
        }
        boolean isText = mime.startsWith("text/")
            || "application/javascript".equals(mime)
            || "application/json".equals(mime)
            || "image/svg+xml".equals(mime);
        Map<String, String> headers = new HashMap<String, String>();
        headers.put("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0");
        headers.put("Pragma", "no-cache");
        headers.put("Expires", "0");
        return new WebResourceResponse(mime, isText ? "utf-8" : null, 200, "OK", headers, stream);
    }

    private WebResourceResponse notFound() {
        Map<String, String> headers = new HashMap<String, String>();
        headers.put("Cache-Control", "no-store");
        return new WebResourceResponse(
            "text/plain",
            "utf-8",
            404,
            "Not Found",
            headers,
            new ByteArrayInputStream(new byte[0])
        );
    }

    private static String mimeTypeFor(String path) {
        String lower = path.toLowerCase(Locale.US);
        int dot = lower.lastIndexOf('.');
        String ext = dot >= 0 ? lower.substring(dot + 1) : "";
        if ("html".equals(ext) || "htm".equals(ext)) return "text/html";
        if ("css".equals(ext)) return "text/css";
        if ("js".equals(ext)) return "application/javascript";
        if ("json".equals(ext)) return "application/json";
        if ("png".equals(ext)) return "image/png";
        if ("webp".equals(ext)) return "image/webp";
        if ("jpg".equals(ext) || "jpeg".equals(ext)) return "image/jpeg";
        if ("gif".equals(ext)) return "image/gif";
        if ("svg".equals(ext)) return "image/svg+xml";
        if ("ico".equals(ext)) return "image/x-icon";
        if ("woff2".equals(ext)) return "font/woff2";
        if ("woff".equals(ext)) return "font/woff";
        if ("ttf".equals(ext)) return "font/ttf";
        return "application/octet-stream";
    }

    private JSONObject defaultState() {
        JSONObject state = new JSONObject();
        try {
            state.put("sets", new JSONArray());
            state.put("owned", new JSONArray());
            state.put("collection_owned", new JSONArray());
            state.put("collection_bookmarks", new JSONArray());
            state.put("collection_hero_grow", new JSONArray());
            state.put("changelog_seen", false);
        } catch (Exception ignored) {}
        return state;
    }

    private JSONObject loadState() {
        String raw = prefs.getString(KEY_STATE, null);
        if (raw == null) {
            return defaultState();
        }
        try {
            JSONObject state = new JSONObject(raw);
            if (!(state.opt("sets") instanceof JSONArray)) {
                state.put("sets", new JSONArray());
            }
            if (!(state.opt("owned") instanceof JSONArray)) {
                state.put("owned", new JSONArray());
            }
            if (!(state.opt("collection_owned") instanceof JSONArray)) {
                state.put("collection_owned", new JSONArray());
            }
            if (!(state.opt("collection_bookmarks") instanceof JSONArray)) {
                state.put("collection_bookmarks", new JSONArray());
            }
            if (!(state.opt("collection_hero_grow") instanceof JSONArray)) {
                state.put("collection_hero_grow", new JSONArray());
            }
            if (!(state.opt("changelog_seen") instanceof Boolean)) {
                state.put("changelog_seen", false);
            }
            return state;
        } catch (Exception e) {
            try {
                prefs.edit().putString(KEY_STATE_CORRUPT_BACKUP, raw).apply();
            } catch (Exception ignored) {}
            return defaultState();
        }
    }

    private void saveState(JSONObject state) {
        prefs.edit().putString(KEY_STATE, state.toString()).apply();
    }

    private void notifyUpdateEvent(final String callbackId, final JSONObject payload) {
        final String script = "window.__gemAndroidUpdateEvent && window.__gemAndroidUpdateEvent("
            + JSONObject.quote(callbackId) + "," + payload.toString() + ");";
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (webView != null) {
                    try {
                        webView.evaluateJavascript(script, null);
                    } catch (Exception ignored) {}
                }
            }
        });
    }

    private static String readAll(InputStream stream) throws IOException {
        if (stream == null) return "";
        StringBuilder builder = new StringBuilder();
        BufferedReader reader = new BufferedReader(new InputStreamReader(stream, StandardCharsets.UTF_8));
        char[] buffer = new char[8192];
        int count;
        while ((count = reader.read(buffer)) != -1) {
            builder.append(buffer, 0, count);
            if (builder.length() > 1024 * 1024) break;
        }
        reader.close();
        return builder.toString();
    }

    private static String normalizeSha256(String digest) {
        String value = digest == null ? "" : digest.trim().toLowerCase(Locale.US);
        if (value.startsWith("sha256:")) value = value.substring(7);
        return value.matches("[0-9a-f]{64}") ? value : "";
    }

    private static String toHex(byte[] bytes) {
        StringBuilder builder = new StringBuilder(bytes.length * 2);
        for (byte value : bytes) {
            builder.append(String.format(Locale.US, "%02x", value & 0xff));
        }
        return builder.toString();
    }

    private class StoreBridge {
        @JavascriptInterface
        public String getState() {
            synchronized (storeLock) {
                return loadState().toString();
            }
        }

        @JavascriptInterface
        public String toggleOwned(long itemId) {
            synchronized (storeLock) {
                if (itemId <= 0L) {
                    return errorJson("Item ID must be positive");
                }
                JSONObject state = loadState();
                JSONArray owned = state.optJSONArray("owned");
                if (owned == null) {
                    owned = new JSONArray();
                }
                JSONArray next = new JSONArray();
                boolean removed = false;
                for (int i = 0; i < owned.length(); i++) {
                    long existing = owned.optLong(i, -1L);
                    if (existing == itemId) {
                        removed = true;
                        continue;
                    }
                    if (existing > 0L) {
                        next.put(existing);
                    }
                }
                if (!removed) {
                    next.put(itemId);
                }
                try {
                    state.put("owned", next);
                } catch (Exception ignored) {}
                saveState(state);
                return state.toString();
            }
        }

        @JavascriptInterface
        public String toggleCollection(String listName, String rawKey) {
            synchronized (storeLock) {
                String field;
                Pattern pattern;
                int limit;
                String label;
                if ("owned".equals(listName)) {
                    field = "collection_owned";
                    pattern = COLLECTION_OWNED_PATTERN;
                    limit = MAX_COLLECTION_OWNED;
                    label = "Collection progress";
                } else if ("bookmarks".equals(listName)) {
                    field = "collection_bookmarks";
                    pattern = COLLECTION_BOOKMARK_PATTERN;
                    limit = MAX_COLLECTION_BOOKMARKS;
                    label = "Collection bookmarks";
                } else {
                    return errorJson("list must be 'owned' or 'bookmarks'");
                }
                String key = rawKey == null ? "" : rawKey.trim();
                if (key.isEmpty() || key.length() > 80 || !pattern.matcher(key).matches()) {
                    return errorJson("Invalid " + label.toLowerCase(Locale.US) + " key");
                }
                JSONObject state = loadState();
                JSONArray values = state.optJSONArray(field);
                if (values == null) values = new JSONArray();
                JSONArray next = new JSONArray();
                boolean removed = false;
                for (int i = 0; i < values.length(); i++) {
                    String existing = values.optString(i, null);
                    if (existing == null) continue;
                    if (existing.equals(key)) {
                        removed = true;
                        continue;
                    }
                    next.put(existing);
                }
                if (!removed) {
                    if (values.length() >= limit) {
                        return errorJson(label + " can hold at most " + limit + " entries");
                    }
                    next.put(key);
                }
                try {
                    state.put(field, next);
                } catch (Exception e) {
                    return errorJson("Could not save collection state");
                }
                saveState(state);
                return state.toString();
            }
        }

        @JavascriptInterface
        public String setCollectionHeroGrow(String rawKey, int value) {
            synchronized (storeLock) {
                String key = rawKey == null ? "" : rawKey.trim();
                if (key.isEmpty() || key.length() > 80 || !COLLECTION_HERO_GROW_KEY_PATTERN.matcher(key).matches()) {
                    return errorJson("Invalid hero growth key");
                }
                if (value < 0 || value > MAX_COLLECTION_HERO_GROW_VALUE) {
                    return errorJson("Hero growth total must be from 0 to " + MAX_COLLECTION_HERO_GROW_VALUE);
                }
                JSONObject state = loadState();
                JSONArray current = state.optJSONArray("collection_hero_grow");
                if (current == null) current = new JSONArray();
                JSONArray next = new JSONArray();
                String prefix = key + ":";
                for (int i = 0; i < current.length(); i++) {
                    String existing = current.optString(i, null);
                    if (existing == null || existing.startsWith(prefix)) continue;
                    next.put(existing);
                }
                if (value > 0) {
                    if (next.length() >= MAX_COLLECTION_HERO_GROW) {
                        return errorJson("Hero growth totals can hold at most " + MAX_COLLECTION_HERO_GROW + " entries");
                    }
                    next.put(key + ":" + value);
                }
                try {
                    state.put("collection_hero_grow", next);
                } catch (Exception e) {
                    return errorJson("Could not save collection state");
                }
                saveState(state);
                return state.toString();
            }
        }

        @JavascriptInterface
        public String resetCollection() {
            synchronized (storeLock) {
                JSONObject state = loadState();
                try {
                    state.put("collection_owned", new JSONArray());
                    state.put("collection_hero_grow", new JSONArray());
                } catch (Exception e) {
                    return errorJson("Could not save collection state");
                }
                saveState(state);
                return state.toString();
            }
        }

        @JavascriptInterface
        public String setChangelogSeen() {
            synchronized (storeLock) {
                JSONObject state = loadState();
                try {
                    state.put("changelog_seen", true);
                } catch (Exception e) {
                    return errorJson("Could not save changelog state");
                }
                saveState(state);
                return state.toString();
            }
        }

        private String errorJson(String message) {
            try {
                return new JSONObject().put("error", message).toString();
            } catch (Exception e) {
                return "{\"error\":\"Error\"}";
            }
        }

        @JavascriptInterface
        public String getPlatform() {
            return "android";
        }

        @JavascriptInterface
        public String getVersionName() {
            try {
                String version = getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
                return version != null ? version : APP_VERSION_FALLBACK;
            } catch (Exception e) {
                return APP_VERSION_FALLBACK;
            }
        }

        @JavascriptInterface
        public void checkUpdate(final String callbackId) {
            Log.d(TAG, "Update check requested");
            new Thread(new Runnable() {
                @Override
                public void run() {
                    JSONObject payload = new JSONObject();
                    HttpURLConnection connection = null;
                    try {
                        URL url = new URL(UPDATE_API_URL);
                        connection = (HttpURLConnection) url.openConnection();
                        connection.setConnectTimeout(UPDATE_CONNECT_TIMEOUT_MS);
                        connection.setReadTimeout(UPDATE_READ_TIMEOUT_MS);
                        connection.setRequestProperty("Accept", "application/vnd.github+json");
                        connection.setRequestProperty("User-Agent", "GEM-Index-Android");
                        int status = connection.getResponseCode();
                        boolean ok = status >= 200 && status < 300;
                        payload.put("ok", ok);
                        payload.put("status", status);
                        if (ok) {
                            payload.put("body", readAll(connection.getInputStream()));
                            Log.d(TAG, "Update check: HTTP " + status);
                        } else {
                            String message = (status == 403 || status == 429)
                                ? "GitHub rate limit reached. Try again later."
                                : "GitHub returned HTTP " + status + ".";
                            payload.put("error", message);
                            Log.d(TAG, "Update check failed: HTTP " + status);
                        }
                    } catch (Exception e) {
                        try {
                            payload = new JSONObject();
                            payload.put("ok", false);
                            payload.put("status", 0);
                            payload.put("error", "Could not reach GitHub. Check your internet connection.");
                        } catch (Exception ignored) {}
                        Log.d(TAG, "Update check network error: " + e.getClass().getSimpleName());
                    } finally {
                        if (connection != null) connection.disconnect();
                    }
                    notifyUpdateEvent(callbackId, payload);
                }
            }).start();
        }

        @JavascriptInterface
        public void downloadUpdate(final String assetUrl, final String assetName, final String expectedSizeText, final String expectedDigest, final String callbackId) {
            Log.d(TAG, "Update download requested");
            if (!updateDownloadActive.compareAndSet(false, true)) {
                JSONObject busy = new JSONObject();
                try {
                    busy.put("ok", false);
                    busy.put("error", "An update is already downloading.");
                } catch (Exception ignored) {}
                notifyUpdateEvent(callbackId, busy);
                return;
            }
            try {
                new Thread(new Runnable() {
                @Override
                public void run() {
                    JSONObject payload = new JSONObject();
                    HttpURLConnection connection = null;
                    FileOutputStream output = null;
                    File partFile = null;
                    try {
                        String urlText = assetUrl == null ? "" : assetUrl;
                        String name = assetName == null ? "" : assetName;
                        if (!urlText.startsWith(UPDATE_APK_PREFIX) || !name.toLowerCase(Locale.US).endsWith(".apk")) {
                            payload.put("ok", false);
                            payload.put("error", "Update link is not a GEM Index APK release.");
                            notifyUpdateEvent(callbackId, payload);
                            return;
                        }
                        long expectedSize = 0;
                        try {
                            expectedSize = Long.parseLong(expectedSizeText == null ? "0" : expectedSizeText.trim());
                        } catch (Exception ignored) {}
                        String expectedSha256 = normalizeSha256(expectedDigest);
                        File dir = new File(getFilesDir(), ApkProvider.UPDATE_DIR);
                        if (!dir.exists() && !dir.mkdirs()) {
                            payload.put("ok", false);
                            payload.put("error", "Could not create the update folder.");
                            notifyUpdateEvent(callbackId, payload);
                            return;
                        }
                        File destFile = new File(dir, ApkProvider.UPDATE_FILE);
                        partFile = new File(dir, ApkProvider.UPDATE_FILE + ".part");
                        connection = (HttpURLConnection) new URL(urlText).openConnection();
                        connection.setInstanceFollowRedirects(true);
                        connection.setConnectTimeout(UPDATE_CONNECT_TIMEOUT_MS);
                        connection.setReadTimeout(UPDATE_READ_TIMEOUT_MS);
                        connection.setRequestProperty("User-Agent", "GEM-Index-Android");
                        int status = connection.getResponseCode();
                        if (status != HttpURLConnection.HTTP_OK) {
                            payload.put("ok", false);
                            payload.put("error", "Download failed (HTTP " + status + ").");
                            notifyUpdateEvent(callbackId, payload);
                            return;
                        }
                        long total = connection.getContentLengthLong();
                        if (total > 0 && expectedSize > 0 && total != expectedSize) {
                            payload.put("ok", false);
                            payload.put("error", "Update file size does not match the release asset.");
                            notifyUpdateEvent(callbackId, payload);
                            return;
                        }
                        MessageDigest digest = expectedSha256.isEmpty() ? null : MessageDigest.getInstance("SHA-256");
                        InputStream input = connection.getInputStream();
                        output = new FileOutputStream(partFile);
                        byte[] buffer = new byte[65536];
                        long received = 0;
                        long lastReport = 0;
                        int count;
                        while ((count = input.read(buffer)) != -1) {
                            output.write(buffer, 0, count);
                            if (digest != null) digest.update(buffer, 0, count);
                            received += count;
                            long now = System.currentTimeMillis();
                            long progressTotal = total > 0 ? total : expectedSize;
                            if (progressTotal > 0 && (now - lastReport >= 300 || received >= progressTotal)) {
                                lastReport = now;
                                JSONObject progress = new JSONObject();
                                progress.put("type", "progress");
                                progress.put("received", received);
                                progress.put("total", progressTotal);
                                notifyUpdateEvent(callbackId, progress);
                            }
                        }
                        output.flush();
                        output.close();
                        output = null;
                        input.close();
                        String failure = null;
                        if (total > 0 && received != total) {
                            failure = "Update download was incomplete.";
                        } else if (expectedSize > 0 && received != expectedSize) {
                            failure = "Update file size does not match the release asset.";
                        } else if (digest != null) {
                            String actualSha256 = toHex(digest.digest());
                            if (!expectedSha256.equals(actualSha256)) {
                                failure = "Update file failed verification. Try again.";
                            }
                        }
                        if (failure != null) {
                            partFile.delete();
                            payload.put("ok", false);
                            payload.put("error", failure);
                            notifyUpdateEvent(callbackId, payload);
                            return;
                        }
                        if (destFile.exists()) destFile.delete();
                        if (!partFile.renameTo(destFile)) {
                            payload.put("ok", false);
                            payload.put("error", "Could not save the downloaded APK.");
                            notifyUpdateEvent(callbackId, payload);
                            return;
                        }
                        payload.put("ok", true);
                        payload.put("type", "done");
                        payload.put("path", destFile.getAbsolutePath());
                        payload.put("bytes", received);
                        payload.put("fileName", name);
                        Log.d(TAG, "Update download complete: " + received + " bytes");
                    } catch (Exception e) {
                        if (partFile != null) partFile.delete();
                        try {
                            payload = new JSONObject();
                            payload.put("ok", false);
                            payload.put("error", "Could not download the update. Check your connection and try again.");
                        } catch (Exception ignored) {}
                        Log.d(TAG, "Update download failed: " + e.getClass().getSimpleName());
                    } finally {
                        if (output != null) {
                            try { output.close(); } catch (Exception ignored) {}
                        }
                        if (connection != null) connection.disconnect();
                        updateDownloadActive.set(false);
                    }
                    notifyUpdateEvent(callbackId, payload);
                }
                }).start();
            } catch (Exception e) {
                updateDownloadActive.set(false);
                JSONObject failed = new JSONObject();
                try {
                    failed.put("ok", false);
                    failed.put("error", "Could not start the update download.");
                } catch (Exception ignored) {}
                notifyUpdateEvent(callbackId, failed);
            }
        }

        @JavascriptInterface
        public String installUpdate() {
            JSONObject result = new JSONObject();
            try {
                File apk = new File(new File(getFilesDir(), ApkProvider.UPDATE_DIR), ApkProvider.UPDATE_FILE);
                if (!apk.exists() || apk.length() == 0) {
                    result.put("ok", false);
                    result.put("message", "Update file not found. Download it again.");
                    return result.toString();
                }
                if (Build.VERSION.SDK_INT >= 26 && !getPackageManager().canRequestPackageInstalls()) {
                    final Intent settingsIntent = new Intent(
                        Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                        Uri.parse("package:" + getPackageName()));
                    settingsIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    runOnUiThread(new Runnable() {
                        @Override
                        public void run() {
                            try { startActivity(settingsIntent); } catch (Exception ignored) {}
                        }
                    });
                    result.put("ok", false);
                    result.put("permissionRequired", true);
                    result.put("message", "Allow installs from GEM Index, then tap Install update again.");
                    return result.toString();
                }
                final Intent installIntent = new Intent(Intent.ACTION_VIEW);
                installIntent.setDataAndType(
                    Uri.parse("content://" + ApkProvider.AUTHORITY + "/" + ApkProvider.UPDATE_FILE),
                    "application/vnd.android.package-archive");
                installIntent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
                if (installIntent.resolveActivity(getPackageManager()) == null) {
                    result.put("ok", false);
                    result.put("message", "No Android installer app is available.");
                    return result.toString();
                }
                runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        try { startActivity(installIntent); } catch (Exception e) { Log.d(TAG, "Installer launch failed"); }
                    }
                });
                result.put("ok", true);
                Log.d(TAG, "Update installer launched");
            } catch (Exception e) {
                try {
                    result = new JSONObject();
                    result.put("ok", false);
                    result.put("message", "Could not start the Android installer.");
                } catch (Exception ignored) {}
            }
            return result.toString();
        }
    }
}
