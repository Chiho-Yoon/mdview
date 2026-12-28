(function(){
  var cfg = __CONFIG__;
  var box = document.getElementById("editor"), btn = document.getElementById("save-button"),
      msg = document.getElementById("save-status"), original = box.value, saving = false;
  function dirty(){ return box.value !== original; }
  function save(){
    if (saving) return;
    if (!dirty()) { location.href = cfg.view; return; }
    saving = true; btn.disabled = true; msg.textContent = ui("Saving locally…");
    fetch(cfg.save, { method: "POST",
      headers: { "Content-Type": "application/json", "X-Mdview-Token": cfg.token },
      body: JSON.stringify({ path: cfg.path, base: cfg.base, content: box.value }) })
    .then(function(r){ return r.json(); })
    .then(function(j){
      saving = false; btn.disabled = false;
      if (j.ok) {
        original = box.value;
        location.href = cfg.view;
      } else if (j.error === "conflict") {
        msg.textContent = ui("Not saved. The local file changed. Copy your edits, reload, and edit again.");
      } else if (j.error === "too_large") {
        msg.textContent = ui("Not saved. The file is larger than 2 MB.");
      } else {
        msg.textContent = ui("Could not save. Check the connection and try again. Your text is still here.");
      }
    })
    .catch(function(){ saving = false; btn.disabled = false;
      msg.textContent = ui("Could not confirm the save. Copy your text and check the connection."); });
  }
  btn.addEventListener("click", save);
  document.addEventListener("keydown", function(e){
    if ((e.metaKey || e.ctrlKey) && e.key === "s") { e.preventDefault(); save(); }
  });
  box.addEventListener("keydown", function(e){
    if (e.key === "Tab" && !e.shiftKey) { e.preventDefault();
      var a = box.selectionStart; box.setRangeText("    ", a, box.selectionEnd, "end"); }
  });
  window.addEventListener("beforeunload", function(e){
    if (dirty()) { e.preventDefault(); e.returnValue = ""; }
  });
})();
