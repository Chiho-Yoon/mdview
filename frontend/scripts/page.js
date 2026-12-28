(function(){
  // Ctrl+C with nothing selected stops the reply of the chat on show, wherever the cursor is.
  document.addEventListener("keydown", function(e){
    if (!e.ctrlKey || e.metaKey || e.altKey || e.shiftKey || e.code !== "KeyC" || window.parent === window) return;
    var t = e.target, typing = t && (t.tagName === "TEXTAREA" || t.tagName === "INPUT");
    if (typing || String(window.getSelection())) return;
    window.parent.postMessage({ mdview: "stop" }, location.origin);
  });
  // Phone mode follows the window, also when it is resized or turned.
  window.addEventListener("resize", function(){
    try { document.documentElement.classList.toggle("mdv-phone", window.top.innerWidth <= 760); } catch (e) {}
  });
  // On a phone the layout's Files tab shows the file list as a full-screen sheet.
  window.addEventListener("message", function(e){
    if (e.source !== window.parent || e.origin !== location.origin || !e.data || e.data.mdview !== "files") return;
    document.documentElement.classList.toggle("mdv-files", !!e.data.on);
    if (e.data.folder) {
      if (collapsed()) setCollapsed(false);
      showList(e.data.folder, "chat");
    }
    if (e.data.on) window.dispatchEvent(new Event("resize"));  // fits the columns to the sheet
  });
  // The chat button of a page inside the layout asks the layout, instead of loading a new page.
  document.addEventListener("click", function(e){
    var a = e.target.closest ? e.target.closest("a.chat-open") : null;
    if (!a || window.top === window) return;
    e.preventDefault();
    window.parent.postMessage({ mdview: "chat", dir: a.getAttribute("data-dir") }, location.origin);
  });
  // Sorting the file list. Folders stay first; the choice is remembered.
  var SORT_KEY = "mdview-sort", sort = { by: "name", down: false };
  try { var kept = (localStorage.getItem(SORT_KEY) || "").split(":");
        if (/^(name|mtime|type|size)$/.test(kept[0])) sort = { by: kept[0], down: kept[1] === "desc" }; } catch (e) {}
  function sortValue(row, by){
    var v = row.getAttribute("data-" + by);
    return by === "mtime" || by === "size" ? (v === "" ? -1 : parseFloat(v)) : v;
  }
  window.mdviewSort = function(){
    var rows = Array.prototype.slice.call(document.querySelectorAll("nav .row"));
    Array.prototype.forEach.call(document.querySelectorAll("nav .cols button"), function(b){
      var on = b.getAttribute("data-sort") === sort.by;
      b.classList.toggle("sorted", on);
      b.setAttribute("data-arrow", on ? (sort.down ? "down" : "up") : "");
    });
    if (!rows.length) return;
    var parent = rows[0].parentNode, after = rows[rows.length - 1].nextSibling;
    rows.sort(function(a, b){
      var d = b.getAttribute("data-dir") - a.getAttribute("data-dir");
      if (d) return d;
      var x = sortValue(a, sort.by), y = sortValue(b, sort.by), c = x < y ? -1 : x > y ? 1 : 0;
      if (sort.down) c = -c;
      return c || (a.getAttribute("data-name") < b.getAttribute("data-name") ? -1 : 1);
    });
    rows.forEach(function(row){ parent.insertBefore(row, after); });
  };
  document.addEventListener("click", function(e){
    var b = e.target.closest ? e.target.closest("nav .cols button") : null;
    if (!b || justMoved || e.target.classList.contains("grip")) return;
    var by = b.getAttribute("data-sort");
    // A new column starts with what is usually wanted: newest and largest first, names from A.
    sort = { by: by, down: sort.by === by ? !sort.down : (by === "mtime" || by === "size") };
    try { localStorage.setItem(SORT_KEY, sort.by + ":" + (sort.down ? "desc" : "asc")); } catch (err) {}
    window.mdviewSort();
  });
  window.mdviewSort();
  // The width of the name column: drag the line at its right edge; double-click it to reset. Remembered.
  var NAME_KEY = "mdview-name-width", drag = null;
  function setName(w){
    if (w) document.documentElement.style.setProperty("--c-name", w + "px");
    else document.documentElement.style.removeProperty("--c-name");
    try { if (w) localStorage.setItem(NAME_KEY, String(w)); else localStorage.removeItem(NAME_KEY); } catch (e) {}
    fitColumns();
  }
  function fitColumns(name){
    var nav = document.querySelector("nav");
    if (!nav || !window.mdviewFit) return;
    if (name === undefined) name = parseFloat(document.documentElement.style.getPropertyValue("--c-name")) || 0;
    window.mdviewFit(nav.clientWidth, name);
  }
  fitColumns();
  window.addEventListener("resize", function(){ fitColumns(); });
  if (window.ResizeObserver && document.querySelector("nav")) new ResizeObserver(function(){ fitColumns(); }).observe(document.querySelector("nav"));
  // Column order: drag a heading onto another one. A plain click still sorts.
  var move = null, justMoved = false;
  function headingAt(x, y){
    var el = document.elementFromPoint(x, y);
    return el && el.closest ? el.closest("nav .cols button[data-col]") : null;
  }
  document.addEventListener("pointerdown", function(e){
    var b = e.target.closest ? e.target.closest("nav .cols button[data-col]") : null;
    if (b && e.button === 0) move = { b: b, x: e.clientX, on: false, over: null };
  });
  document.addEventListener("pointermove", function(e){
    if (!move) return;
    if (!move.on && Math.abs(e.clientX - move.x) < 8) return;
    move.on = true;
    move.b.classList.add("moving");
    var over = headingAt(e.clientX, e.clientY);
    if (move.over && move.over !== over) move.over.classList.remove("target");
    if (over && over !== move.b) over.classList.add("target");
    move.over = over;
  });
  function endMove(e){
    if (!move) return;
    var m = move;
    move = null;
    m.b.classList.remove("moving");
    if (m.over) m.over.classList.remove("target");
    if (!m.on) return;
    justMoved = true;
    setTimeout(function(){ justMoved = false; }, 0);
    var to = e.type === "pointerup" ? headingAt(e.clientX, e.clientY) : null;
    if (!to || to === m.b) return;
    var order = window.mdviewOrder.slice(), from = m.b.getAttribute("data-col"), at = order.indexOf(to.getAttribute("data-col"));
    order.splice(order.indexOf(from), 1);
    order.splice(at, 0, from);
    window.mdviewOrder = order;
    try { localStorage.setItem("mdview-col-order", order.join(",")); } catch (err) {}
    fitColumns();
  }
  document.addEventListener("pointerup", endMove);
  document.addEventListener("pointercancel", endMove);
  function isGrip(e){ return e.target.classList && e.target.classList.contains("grip"); }
  document.addEventListener("pointerdown", function(e){
    if (!isGrip(e)) return;
    e.preventDefault();
    drag = { x: e.clientX, w: e.target.parentNode.getBoundingClientRect().width, now: 0 };
    e.target.setPointerCapture(e.pointerId);
    document.body.classList.add("resizing");
  });
  document.addEventListener("pointermove", function(e){
    if (!drag) return;
    drag.now = Math.round(Math.max(60, Math.min(900, drag.w + e.clientX - drag.x)));
    document.documentElement.style.setProperty("--c-name", drag.now + "px");
    fitColumns(drag.now);
  });
  function endName(){
    if (!drag) return;
    if (drag.now) setName(drag.now);
    drag = null;
    document.body.classList.remove("resizing");
  }
  document.addEventListener("pointerup", endName);
  document.addEventListener("pointercancel", endName);
  document.addEventListener("dblclick", function(e){ if (isGrip(e)) setName(0); });
  // Moving through folders in the file list leaves the open document in place; clicking a file opens it.
  var navEl = document.querySelector("nav");
  window.mdviewMarkOpen = function(){
    if (!navEl) return;
    Array.prototype.forEach.call(navEl.querySelectorAll("a.row"), function(a){
      a.classList.toggle("on", a.getAttribute("href") === location.pathname);
    });
  };
  // Reload only this document frame, leaving chat and its draft intact.
  var usagePanel = document.getElementById("usage-panel");
  var finder = document.getElementById("mdview-finder");
  if (finder) finder.addEventListener("click", async function(){
    finder.disabled = true;
    try {
      var path = new URL(window.mdviewListUrl || location.pathname, location.href).pathname;
      var res = await fetch("/__mdview/finder", {method:"POST", redirect:"error",
        headers:{"X-Mdview-Token":finder.dataset.token,"Content-Type":"text/plain"}, body:path});
      if (!res.ok) throw Error();
    } catch { window.alert(ui("Could not open this folder in Finder.")); }
    finally { finder.disabled = false; }
  });
  var refreshButton = document.getElementById("mdview-refresh");
  if (refreshButton) {
    refreshButton.addEventListener("click", function(){
      var folder = window.mdviewListUrl;
      if (document.getElementById("editor")) {
        showList(folder || location.pathname, "refresh");
        return;
      }
      location.reload();
    });
  }
  // Keep the file and its separately browsed folder together in frame history.
  var listRequest = 0;
  function restoreList(){
    var folder = history.state && history.state.mdviewFolder;
    if (folder || window.mdviewListUrl) showList(folder || location.pathname, "refresh");
  }
  window.addEventListener("popstate", restoreList);
  restoreList();
  function showList(url, action){
    var request = ++listRequest;
    function failed(){
      if (request !== listRequest) return;
      if (action === "chat") { window.alert(ui("Cannot open the folder for this chat.")); return; }
      if (action === "refresh") { window.alert(ui("Could not refresh the file list.")); return; }
      location.href = url;
    }
    fetch(url, { cache: "no-store" }).then(function(r){ return r.ok ? r.text() : null; }).then(function(t){
      if (request !== listRequest) return;
      var fresh = t ? new DOMParser().parseFromString(t, "text/html").querySelector("nav") : null;
      if (!fresh) { failed(); return; }
      translateControls(fresh);
      var keep = navEl.querySelector(".sync");
      Array.prototype.slice.call(navEl.childNodes).forEach(function(n){ if (n !== keep && n !== usagePanel) navEl.removeChild(n); });
      Array.prototype.slice.call(fresh.childNodes).forEach(function(n){
        if (n.id !== "usage-panel" && !(n.classList && n.classList.contains("sync")))
          navEl.insertBefore(document.importNode(n, true), usagePanel);
      });
      if (action !== "refresh" && url !== (window.mdviewListUrl || location.pathname))
        history.pushState({mdviewFolder: url}, "");
      window.mdviewListUrl = url;
      if (window.parent !== window) window.parent.postMessage({ mdview: "folder" }, location.origin);
      window.mdviewMarkOpen();
      if (window.mdviewSort) window.mdviewSort();
      window.dispatchEvent(new Event("resize"));  // fits the columns to the new rows
      navEl.scrollTop = 0;
      // In a narrow document frame the file list sits above the document and scrolls away.
      if (action === "chat" && navEl.getBoundingClientRect().top < 0) navEl.scrollIntoView();
    }).catch(failed);
  }
  document.addEventListener("click", function(e){
    if (!navEl || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    var a = e.target.closest ? e.target.closest("a") : null;
    if (!a || !navEl.contains(a) || !(a.classList.contains("dir") || a.classList.contains("up"))) return;
    e.preventDefault();
    showList(a.getAttribute("href"));
  });
  var bar = document.getElementById("nav-bar"), root = document.documentElement, body = document.body,
      KEY = "mdview-nav-width", DEFAULT = 280;
  function limit(w){ return Math.max(160, Math.min(w, Math.min(700, window.innerWidth * 0.6))); }
  function set(w){ root.style.setProperty("--nav-width", w + "px"); }
  function save(w){ try { localStorage.setItem(KEY, String(w)); } catch (e) {} }
  function current(){ return document.querySelector("nav").getBoundingClientRect().width; }
  // Drag to resize; a click without a drag collapses the list, and another click opens it again.
  var COLLAPSED = "mdview-nav-collapsed", press = null;
  function collapsed(){ return root.classList.contains("mdv-nav-collapsed"); }
  function setCollapsed(on){
    root.classList.toggle("mdv-nav-collapsed", on);
    try { if (on) localStorage.setItem(COLLAPSED, "1"); else localStorage.removeItem(COLLAPSED); } catch (e) {}
    window.dispatchEvent(new Event("resize"));
  }
  bar.addEventListener("pointerdown", function(e){
    e.preventDefault();
    bar.setPointerCapture(e.pointerId);
    press = { x: e.clientX, moved: false };
  });
  bar.addEventListener("pointermove", function(e){
    if (!press || collapsed()) return;
    if (!press.moved && Math.abs(e.clientX - press.x) < 4) return;
    press.moved = true;
    body.classList.add("resizing");
    set(limit(e.clientX));
  });
  function end(e){
    if (!press) return;
    var p = press;
    press = null;
    if (p.moved) { body.classList.remove("resizing"); save(current()); }
    else if (e.type === "pointerup") setCollapsed(!collapsed());
  }
  bar.addEventListener("pointerup", end);
  bar.addEventListener("pointercancel", end);
  bar.addEventListener("keydown", function(e){
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    var w = limit(current() + (e.key === "ArrowRight" ? 20 : -20));
    set(w); save(w);
  });
})();
