if (window === window.top) {
  let snapshot, started = false, busy = false;
  window.mdviewWatchUsage = function(token){
    if (started) return snapshot;
    started = true;
    async function refresh(){
      if (busy || document.hidden) return;
      busy = true;
      try {
        const res = await fetch("/__mdview/usage", {cache:"no-store", redirect:"error",
          headers:{"X-Mdview-Token":token}});
        snapshot = res.ok ? await res.json() : {};
      } catch { snapshot = {}; } finally { busy = false; }
      const current = document.getElementById("doc-frame")?.contentWindow || window;
      current.mdviewDrawUsage?.(snapshot);
    }
    window.mdviewRefreshUsage = refresh;
    refresh();
    setInterval(refresh, 10000);
    document.addEventListener("visibilitychange", refresh);
    return snapshot;
  };
}
