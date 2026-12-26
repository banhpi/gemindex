/* GEM Index Android beta bridge: local API + Android back button. */
(function () {
  if (window.__gemAndroidBridgeInstalled) return;
  window.__gemAndroidBridgeInstalled = true;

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
