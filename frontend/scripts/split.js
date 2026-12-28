(function(){
  var split = document.getElementById("split"), chat = document.getElementById("split-chat"),
      bar = document.getElementById("split-bar"), doc = document.getElementById("doc-frame"),
      pane = document.getElementById("chat-frame"), KEY = "mdview-chat-width", ratio = 1 / 3;
  try { var saved = parseFloat(localStorage.getItem(KEY)); if (saved > 0 && saved < 1) ratio = saved; } catch (e) {}
  function clamp(r){
    var w = window.innerWidth, low = Math.min(280 / w, 0.5), high = Math.max(1 - 340 / w, low);
    return Math.min(high, Math.max(low, r));
  }
  function apply(){ chat.style.width = (clamp(ratio) * 100) + "%"; }
  function save(){ try { localStorage.setItem(KEY, String(ratio)); } catch (e) {} }
  apply();
  window.addEventListener("resize", apply);
  // Drag to resize the chat panel; a click without a drag hides it, and another click shows it again.
  var press = null;
  bar.addEventListener("pointerdown", function(e){
    e.preventDefault();
    bar.setPointerCapture(e.pointerId);
    press = { x: e.clientX, moved: false };
  });
  bar.addEventListener("pointermove", function(e){
    if (!press || split.classList.contains("closed")) return;
    if (!press.moved && Math.abs(e.clientX - press.x) < 4) return;
    press.moved = true;
    split.classList.add("dragging");
    ratio = clamp((window.innerWidth - e.clientX) / window.innerWidth);
    apply();
  });
  function endDrag(e){
    if (!press) return;
    var p = press;
    press = null;
    if (p.moved) { split.classList.remove("dragging"); save(); }
    else if (e.type === "pointerup") setOpen(split.classList.contains("closed"));
  }
  bar.addEventListener("pointerup", endDrag);
  bar.addEventListener("pointercancel", endDrag);
  bar.addEventListener("keydown", function(e){
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    ratio = clamp(ratio + (e.key === "ArrowLeft" ? 0.02 : -0.02));
    apply(); save();
  });
  // The address bar follows both frames, so a reload comes back to the same document and chat.
  function remember(name, value){
    var q = new URLSearchParams(location.search);
    q.set(name, value);
    history.replaceState(null, "", "?" + q.toString());
  }
  // Phone: one pane at a time. Files shows the document frame with its file list as a full sheet.
  var narrow = window.matchMedia("(max-width:760px)"), tabs = document.getElementById("m-tabs"), mode = "doc";
  function showMode(m, folder){
    mode = m;
    split.classList.toggle("m-chat", m === "chat");
    split.classList.toggle("m-doc", m !== "chat");
    if (m === "chat") { if (split.classList.contains("closed")) setOpen(true); else followFolder(); }
    try { doc.contentWindow.postMessage({ mdview: "files", on: m === "files", folder: folder }, location.origin); } catch (e) {}
    Array.prototype.forEach.call(tabs.querySelectorAll("button"), function(b){
      b.classList.toggle("on", b.getAttribute("data-m") === m);
    });
  }
  tabs.addEventListener("click", function(e){
    var b = e.target.closest ? e.target.closest("button") : null;
    if (b) showMode(b.getAttribute("data-m"));
  });
  showMode("doc");
  // Phone: the keyboard covers the bottom of the page without resizing it, which hid Send and the menus
  // under the input. The layout is therefore cut to the part of the screen above the keyboard.
  var vv = window.visualViewport;
  function fitKeyboard(){
    if (!vv) return;
    var covered = narrow.matches && window.innerHeight - vv.height > 120;
    document.body.style.height = covered ? Math.round(vv.height) + "px" : "";
    if (covered) window.scrollTo(0, 0);
  }
  if (vv) { vv.addEventListener("resize", fitKeyboard); vv.addEventListener("scroll", fitKeyboard); }
  doc.addEventListener("load", function(){
    try { remember("doc", doc.contentWindow.location.pathname); document.title = doc.contentDocument.title; } catch (e) {}
    if (mode === "files") showMode("doc");  // a file was picked from the list
    if (open && !narrow.matches) followFolder();  // a chat list on show follows the new document's folder
  });
  // The header follows what the panel shows: on a chat list the last button closes the panel (a button
  // back to the list would do nothing there), Up goes to the chats of the folder above, and Back
  // returns to what the panel showed before.
  var trail = [], goingBack = false, paneIsList = false, paneDir = "",
      folderBtn = document.getElementById("split-folder"),
      backBtn = document.getElementById("split-back"), upBtn = document.getElementById("split-up"),
      listBtn = document.getElementById("split-list");
  // Chat has its own trail. Keep it out of the browser's joint frame history.
  var paneStarted = pane.hasAttribute("src");
  function openPane(url){
    folderBtn.hidden = true;
    paneStarted = true;
    pane.contentWindow.location.replace(url);
  }
  pane.addEventListener("load", function(){
    try {
      var l = pane.contentWindow.location, url = l.pathname + l.search;
      if (l.pathname.indexOf("/__mdview/chat") !== 0) return;
      pane.contentDocument.addEventListener("click", function(e){
        if (e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
        var a = e.target.closest("a[href]");
        if (!a || a.target || a.origin !== location.origin ||
            !["/__mdview/chat", "/__mdview/chats"].includes(a.pathname)) return;
        e.preventDefault();
        openPane(a.href);
      });
      remember("chat", url);
      paneIsList = l.pathname === "/__mdview/chats";
      if (paneIsList) folderBtn.hidden = true;
      paneDir = new URLSearchParams(l.search).get("dir") || "";
      if (goingBack) goingBack = false;
      else if (trail[trail.length - 1] !== url) trail.push(url);
      if (trail.length > 50) trail.shift();
      backBtn.hidden = !paneIsList || trail.length < 2;  // inside a chat, Chat List is the way out
      upBtn.hidden = !paneIsList;
      upBtn.disabled = !paneDir;
      listBtn.querySelector("svg").style.display = paneIsList ? "none" : "";
      listBtn.querySelector("span").textContent = paneIsList ? ui("Close") : ui("Chat List");
    } catch (e) {}
  });
  folderBtn.addEventListener("click", function(){
    showMode(narrow.matches ? "files" : "doc", folderBtn.dataset.folder);
  });
  backBtn.addEventListener("click", function(){
    if (trail.length < 2) return;
    trail.pop();
    goingBack = true;
    openPane(trail[trail.length - 1]);
  });
  upBtn.addEventListener("click", function(){
    var parent = paneDir.indexOf("/") < 0 ? "" : paneDir.slice(0, paneDir.lastIndexOf("/"));
    listDir = parent;
    openPane(listUrl(parent));
  });
  // Closing only hides the panel, so reopening is immediate and a running chat keeps its draft.
  var open = !split.classList.contains("closed"), listDir = null,
      savedChat = new URLSearchParams(location.search).has("chat");
  function listUrl(dir){ return "/__mdview/chats?dir=" + encodeURIComponent(dir); }
  // The folder being looked at: the one browsed in the file list, or else the document's own.
  function currentDir(){
    try {
      var w = doc.contentWindow, p = decodeURIComponent((w.mdviewListUrl || w.location.pathname).split("?")[0]);
      if (p.charAt(p.length - 1) !== "/") p = p.slice(0, p.lastIndexOf("/") + 1);
      if (p.indexOf("/__mdview") === 0) return null;
      return p.replace(/^\/+|\/+$/g, "");
    } catch (e) { return null; }
  }
  // A chat list on show moves to that folder; an open chat is left alone.
  function followFolder(){
    var dir = currentDir();
    if (dir === null || !paneIsList || dir === paneDir) return;
    listDir = dir;
    openPane(listUrl(dir));
  }
  function setOpen(on, dir){
    open = on;
    split.classList.toggle("closed", !on);
    var q = new URLSearchParams(location.search);
    if (on) q.delete("closed"); else q.set("closed", "1");
    history.replaceState(null, "", "?" + q.toString());
    if (!on) return;
    apply();
    var here = currentDir();
    if (here !== null) dir = here;
    if (!paneStarted) {
      if (savedChat || dir === undefined) { openPane(pane.getAttribute("data-pane")); }
      else { listDir = dir; openPane(listUrl(dir)); }
      return;
    }
    followFolder();
  }
  // The native app passes a relative chat URL, never a script or a document URL.
  window.mdviewOpenChat = function(path){
    const target = new URL(path, location.origin);
    const here = pane.contentWindow.location;
    if (target.origin !== location.origin || target.pathname !== "/__mdview/chat" ||
        !target.searchParams.get("sid")) return false;
    const same = here.pathname === target.pathname &&
      new URLSearchParams(here.search).get("sid") === target.searchParams.get("sid");
    if (!same) {
      const page = pane.contentDocument;
      if ((page?.getElementById("chat-input")?.value || page?.querySelector("#chat-attach > *")) &&
          !confirm(ui("Switch chats and discard your draft and attachments?"))) return false;
      paneIsList = false;
      goingBack = false;
      openPane(target.pathname + target.search);
    }
    if (!open) setOpen(true);
    if (narrow.matches) showMode("chat");
    return true;
  };
  if (narrow.matches && /[?&](notification=1|welcome=research|welcome=empty)(&|$)/.test(pane.getAttribute("data-pane") || "")) showMode("chat");
  // Ctrl+C anywhere in the window stops the reply of the chat on show.
  function stopChat(){
    if (split.classList.contains("closed") || paneIsList) return;
    try { pane.contentWindow.postMessage({ mdview: "stop" }, location.origin); } catch (e) {}
  }
  document.addEventListener("keydown", function(e){
    if (e.ctrlKey && !e.metaKey && !e.altKey && !e.shiftKey && e.code === "KeyC" && !String(window.getSelection())) stopChat();
  });
  var kill = document.getElementById("split-kill");
  kill.addEventListener("click", function(){ pane.contentWindow.postMessage({ mdview: "end-process" }, location.origin); });
  listBtn.addEventListener("click", function(){
    if (paneIsList) {  // labelled Close here
      if (narrow.matches) showMode("doc"); else setOpen(false);
      return;
    }
    var dir = currentDir();
    if (dir === null) {
      dir = "";
      try { dir = new URLSearchParams(pane.contentWindow.location.search).get("dir") || ""; } catch (e) {}
    }
    listDir = dir;
    openPane(listUrl(dir));
  });
  window.addEventListener("message", function(e){
    if (e.origin === location.origin && e.source === pane.contentWindow && e.data && e.data.mdview === "chat-folder") {
      folderBtn.dataset.folder = e.data.folder;
      folderBtn.title = ui("Show in Files · ") + decodeURIComponent(e.data.folder);
      folderBtn.hidden = false;
      return;
    }
    if (e.origin === location.origin && e.source === pane.contentWindow && e.data && e.data.mdview === "process") {
      kill.hidden = !e.data.live;
      return;
    }
    if (e.origin === location.origin && e.source === doc.contentWindow && e.data && e.data.mdview === "stop") {
      stopChat();
      return;
    }
    // The file list moved to another folder: a chat list on show follows at once.
    if (e.origin === location.origin && e.source === doc.contentWindow && e.data && e.data.mdview === "folder") {
      if (open && !narrow.matches) followFolder();
      return;
    }
    // A file named in the chat: show it on the left, where its folder becomes the file list.
    if (e.origin === location.origin && e.source === pane.contentWindow && e.data && e.data.mdview === "open"
        && typeof e.data.href === "string" && e.data.href.indexOf("/__mdview/open?") === 0) {
      if (!e.data.newWindow) { doc.src = e.data.href; if (narrow.matches) showMode("doc"); return; }
      var asked = new URLSearchParams(e.data.href.split("?")[1] || ""), q = new URLSearchParams();
      q.set("p", asked.get("p") || "");
      q.set("dir", asked.get("dir") || "");
      try { var l = pane.contentWindow.location; q.set("chat", l.pathname + l.search); } catch (err) {}
      window.open("/__mdview/split?" + q.toString(), "_blank");
      return;
    }
    if (e.origin !== location.origin || e.source !== doc.contentWindow || !e.data || e.data.mdview !== "chat") return;
    if (narrow.matches) { showMode("chat"); return; }
    setOpen(!open, typeof e.data.dir === "string" ? e.data.dir : undefined);
  });
})();
