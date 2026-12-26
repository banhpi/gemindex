package com.ian.gemindex;

import android.app.Activity;
import android.content.SharedPreferences;
import android.content.res.AssetManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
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

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;

public class MainActivity extends Activity {
    private static final String TAG = "GemIndexWeb";
    private static final String APP_HOST = "gemindex.local";
    private static final String START_URL = "https://gemindex.local/index.html";
    private static final String PREFS = "gem_index_beta";
    private static final String KEY_STATE = "state";

    private WebView webView;
    private AssetManager assets;
    private SharedPreferences prefs;
    private final Object storeLock = new Object();

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        assets = getAssets();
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
                return uri == null || !APP_HOST.equals(uri.getHost());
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
        boolean isText = mime.startsWith("text/")
            || "application/javascript".equals(mime)
            || "application/json".equals(mime)
            || "image/svg+xml".equals(mime);
        try {
            InputStream stream = assets.open(assetPath);
            Map<String, String> headers = new HashMap<String, String>();
            headers.put("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0");
            headers.put("Pragma", "no-cache");
            headers.put("Expires", "0");
            return new WebResourceResponse(mime, isText ? "utf-8" : null, 200, "OK", headers, stream);
        } catch (IOException e) {
            Log.w(TAG, "Missing asset: " + assetPath);
            return notFound();
        }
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
            return state;
        } catch (Exception e) {
            return defaultState();
        }
    }

    private void saveState(JSONObject state) {
        prefs.edit().putString(KEY_STATE, state.toString()).apply();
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

        private String errorJson(String message) {
            try {
                return new JSONObject().put("error", message).toString();
            } catch (Exception e) {
                return "{\"error\":\"Error\"}";
            }
        }
    }
}
