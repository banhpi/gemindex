/* GEM Index Android bridge: local API, app updates and Android back button. */
(function () {
  if (window.__gemAndroidBridgeInstalled) return;
  window.__gemAndroidBridgeInstalled = true;

  var updatePending = {};
  var updateSequence = 0;

  window.__gemAndroidUpdateEvent = function (id, payload) {
    var entry = updatePending[id];
    if (!entry) return;
    if (payload && payload.type === "progress") {
      if (typeof entry.onEvent === "function") {
        try { entry.onEvent(payload); } catch (e) { /* ignore */ }
      }
      return;
    }
    delete updatePending[id];
    if (entry.timer) clearTimeout(entry.timer);
    if (payload && (payload.ok || payload.status === 404)) entry.resolve(payload);
    else entry.reject(new Error((payload && (payload.error || payload.message)) || "Android update request failed."));
  };

  window.__gemAndroidUpdateRequest = function (method, args, onEvent, timeoutMs) {
    var nativeBridge = window.GemAndroid;
    if (!nativeBridge || typeof nativeBridge[method] !== "function") {
      return Promise.reject(new Error("Android update method is not available: " + method));
    }
    var id = "update" + (++updateSequence) + "_" + Date.now();
    return new Promise(function (resolve, reject) {
      var timer = setTimeout(function () {
        delete updatePending[id];
        reject(new Error("Android update request timed out."));
      }, timeoutMs || 15000);
      updatePending[id] = { resolve: resolve, reject: reject, onEvent: onEvent || null, timer: timer };
      try {
        nativeBridge[method].apply(nativeBridge, (args || []).concat([id]));
      } catch (e) {
        delete updatePending[id];
        clearTimeout(timer);
        reject(new Error(e && e.message ? e.message : "Android update request failed."));
      }
    });
  };

  var bridge = window.GemAndroid;
  if (bridge) {
    var nativeFetch = window.fetch.bind(window);

    function jsonResponse(body, status) {
      return new Response(JSON.stringify(body), {
        status: status || 200,
        headers: { "Content-Type": "application/json", "Cache-Control": "no-store" },
      });
    }

    function handleApi(url, init) {
      var method = String((init && init.method) || "GET").toUpperCase();
      var path = url.pathname;

      if (path === "/api/state" && method === "GET") {
        return jsonResponse(JSON.parse(bridge.getState()));
      }

      var ownedMatch = path.match(/^\/api\/state\/owned\/(\d+)\/toggle$/);
      if (ownedMatch && method === "POST") {
        var state = JSON.parse(bridge.toggleOwned(Number(ownedMatch[1])));
        if (state && state.error) return jsonResponse({ detail: state.error }, 400);
        return jsonResponse(state);
      }

      if (path === "/api/state/changelog-seen" && method === "POST") {
        if (typeof bridge.setChangelogSeen !== "function") return jsonResponse({ detail: "Not available in the offline beta" }, 404);
        var changelogState = JSON.parse(bridge.setChangelogSeen());
        if (changelogState && changelogState.error) return jsonResponse({ detail: changelogState.error }, 400);
        return jsonResponse(changelogState);
      }

      if (path === "/api/state/collection/toggle" && method === "POST") {
        if (typeof bridge.toggleCollection !== "function") return jsonResponse({ detail: "Not available in the offline beta" }, 404);
        var payload = {};
        try {
          payload = JSON.parse(String((init && init.body) || "{}"));
        } catch (e) {
          return jsonResponse({ detail: "Invalid JSON body" }, 400);
        }
        var collectionState = JSON.parse(bridge.toggleCollection(String((payload && payload.list) || ""), String((payload && payload.key) || "")));
        if (collectionState && collectionState.error) return jsonResponse({ detail: collectionState.error }, 400);
        return jsonResponse(collectionState);
      }

      if (path === "/api/state/collection/hero-grow" && method === "POST") {
        if (typeof bridge.setCollectionHeroGrow !== "function") return jsonResponse({ detail: "Not available in the offline beta" }, 404);
        var growPayload = {};
        try {
          growPayload = JSON.parse(String((init && init.body) || "{}"));
        } catch (e) {
          return jsonResponse({ detail: "Invalid JSON body" }, 400);
        }
        var growValue = Number(growPayload && growPayload.value);
        var heroGrowState = JSON.parse(bridge.setCollectionHeroGrow(
          String((growPayload && growPayload.key) || ""),
          isFinite(growValue) ? Math.trunc(growValue) : -1
        ));
        if (heroGrowState && heroGrowState.error) return jsonResponse({ detail: heroGrowState.error }, 400);
        return jsonResponse(heroGrowState);
      }

      if (path === "/api/state/collection/reset" && method === "POST") {
        if (typeof bridge.resetCollection !== "function") return jsonResponse({ detail: "Not available in the offline beta" }, 404);
        var resetState = JSON.parse(bridge.resetCollection());
        if (resetState && resetState.error) return jsonResponse({ detail: resetState.error }, 400);
        return jsonResponse(resetState);
      }

      return jsonResponse({ detail: "Not available in the offline beta" }, 404);
    }

    window.fetch = function (input, init) {
      var rawUrl = typeof input === "string" ? input : (input && input.url) || "";
      var url;
      try {
        url = new URL(rawUrl, window.location.href);
      } catch (e) {
        return nativeFetch(input, init);
      }
      if (url.origin === window.location.origin && url.pathname.indexOf("/api/") === 0) {
        return Promise.resolve().then(function () {
          try {
            return handleApi(url, init);
          } catch (e) {
            return jsonResponse({ detail: e && e.message ? e.message : "Local storage error" }, 500);
          }
        });
      }
      return nativeFetch(input, init);
    };
  }

  window.__gemAndroidBack = function () {
    try {
      if (document.getElementById("global-search-overlay") && typeof window.closeGlobalSearch === "function") {
        window.closeGlobalSearch();
        return true;
      }
      var modal = document.getElementById("modal");
      if (modal && !modal.hidden && typeof window.closeModal === "function") {
        window.closeModal();
        return true;
      }
      var favPanel = document.getElementById("favorites-panel");
      if (favPanel && !favPanel.hidden && typeof window.closeShellPanels === "function") {
        window.closeShellPanels();
        return true;
      }
      var topResults = document.getElementById("top-search-results");
      if (topResults && !topResults.hidden && typeof window.hideTopSearchResults === "function") {
        window.hideTopSearchResults();
        if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
        return true;
      }
      var homeHub = document.getElementById("home-hub");
      if (homeHub && homeHub.hidden && typeof window.navigate === "function") {
        window.navigate("home");
        return true;
      }
    } catch (e) { /* fall through */ }
    return false;
  };
})();
