(function(){
  const bar = document.querySelector(".chat-filters");
  if (!bar) return;
  const select = document.querySelector(".chat-filter-select");
  const buttons = Array.from(bar.querySelectorAll("button"));
  const list = document.querySelector(".chatlist");
  const feedback = document.getElementById("chat-feedback");
  const emptyTrash = document.getElementById("empty-trash");
  const key = "mdview-chat-provider";
  let filter = "All";
  try { filter = localStorage.getItem(key) || "All"; } catch (e) {}
  if (!buttons.some(b => b.dataset.filter === filter)) filter = "All";
  function paint(){
    select.value = filter;
    buttons.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.filter === filter)));
    let count = 0;
    list.querySelectorAll(".chat-row").forEach(row => {
      row.hidden = filter !== "All" && filter !== row.dataset.provider;
      if (!row.hidden) count++;
    });
    document.getElementById("chat-empty").hidden = count > 0;
    if (emptyTrash) emptyTrash.disabled = !list.querySelector('.chat-row:not([hidden]) [data-action="purge"]');
  }
  function choose(value){
    filter = value;
    try { localStorage.setItem(key, filter); } catch (e) {}
    feedback.textContent = "";
    paint();
  }
  buttons.forEach(b => b.addEventListener("click", () => choose(b.dataset.filter)));
  select.addEventListener("change", () => choose(select.value));
  paint();
  async function purge(rows){
    if (!rows.length) return;
    const question = rows.length === 1
      ? ui("Permanently delete this chat?") + "\n“" + rows[0].querySelector(".chat-name").textContent + "”"
      : ui("Permanently delete all {0} visible chats in Trash?", rows.length);
    if (!confirm(question + "\n\n" + ui("Only mdview records and attachments are deleted. CLI transcripts are retained. This cannot be undone."))) return;
    const targets = Object.fromEntries(rows.map(row => [row.dataset.sid, Number(row.dataset.stamp)]));
    const controls = document.querySelectorAll(".trash-buttons button, #empty-trash");
    controls.forEach(b => b.disabled = true);
    feedback.textContent = ui("Deleting…");
    try {
      const response = await fetch(cfg.send, {method:"POST",
        headers:{"Content-Type":"application/json", "X-Mdview-Token":cfg.token},
        body:JSON.stringify({sid:rows[0].dataset.sid, dir:cfg.dir, kind:"purge", targets})});
      const result = await response.json();
      for (const row of rows) if ((result.removed || []).includes(row.dataset.sid)) row.remove();
      feedback.textContent = result.ok ? ui("Permanently deleted.") :
        ui("Some chats could not be deleted. Check for changes or file permissions and reload.");
    } catch (e) {
      feedback.textContent = ui("Could not confirm deletion. Reload to check.");
    } finally {
      controls.forEach(b => b.disabled = false);
      paint();
    }
  }
  if (emptyTrash) emptyTrash.addEventListener("click", () =>
    purge(Array.from(list.querySelectorAll('.chat-row:not([hidden]) [data-action="purge"]'), b => b.closest(".chat-row"))));
  function editTitle(row, name){
    const editor = document.createElement("div");
    editor.className = "rename-editor";
    editor.innerHTML = '<input aria-label="Chat title" placeholder="Original title" maxlength="160">' +
      '<button data-action="save-title" title="Save title" aria-label="Save title">✓</button>' +
      '<button data-action="cancel-title" title="Cancel" aria-label="Cancel">✕</button>';
    translateControls(editor);
    const input = editor.querySelector("input");
    input.value = name;
    input.addEventListener("keydown", e => {
      if (e.isComposing || e.keyCode === 229) return;
      if (e.key === "Enter" || e.key === "Escape") {
        e.preventDefault();
        editor.querySelector(e.key === "Enter" ? '[data-action="save-title"]' : '[data-action="cancel-title"]').click();
      }
    });
    row.classList.add("editing");
    row.appendChild(editor);
    input.select();
    input.focus();
  }
  function closeEditor(row){
    row.querySelector(".rename-editor").remove();
    row.classList.remove("editing");
    row.querySelector('[data-action="rename"]').focus();
  }
  list.addEventListener("click", async event => {
    const button = event.target.closest("button[data-action]");
    if (!button || button.disabled) return;
    const row = button.closest(".chat-row");
    const action = button.dataset.action;
    const name = row.querySelector(".chat-name").textContent;
    if (action === "purge") return purge([row]);
    if (action === "rename") return editTitle(row, name);
    if (action === "cancel-title") return closeEditor(row);
    const kind = action === "save-title" ? "rename" : action;
    const input = row.querySelector(".rename-editor input");
    const cancel = row.querySelector('[data-action="cancel-title"]');
    if (input) input.disabled = cancel.disabled = true;
    if (kind === "trash" && !confirm(ui("Move “{0}” to mdview Trash?", name) + "\n" +
      ui("After 30 days mdview records and attachments will be removed. CLI originals are retained."))) return;
    button.disabled = true;
    feedback.textContent = "";
    try {
      const response = await fetch(cfg.send, {method:"POST",
        headers:{"Content-Type":"application/json", "X-Mdview-Token":cfg.token},
        body:JSON.stringify({sid:row.dataset.sid, dir:cfg.dir, kind, title:input ? input.value : undefined})});
      const result = await response.json();
      if (!result.ok) {
        feedback.textContent = result.error === "running" ? ui("End the running chat first.") : ui("Chat list changed. Reload and try again.");
        button.disabled = false;
        return;
      }
      if (kind === "rename") {
        row.querySelector(".chat-name").textContent = result.title;
        closeEditor(row);
        return;
      }
      row.remove();
      feedback.textContent = kind === "trash" ? ui("Moved to Trash.") : ui("Chat restored.");
      paint();
    } catch (e) {
      button.disabled = false;
      feedback.textContent = ui("Could not confirm the change. Reload to check.");
    } finally {
      if (input) input.disabled = cancel.disabled = button.disabled = false;
    }
  });
  window.addEventListener("pageshow", e => { if (e.persisted) location.reload(); });
})();
