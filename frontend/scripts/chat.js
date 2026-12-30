(function(){
  var cfg = __CONFIG__;
  window.mdviewDesignID = cfg.design ? cfg.sid : "";
  var provider = cfg.codex ? "Codex" : "Claude";
  function $(id){ return document.getElementById(id); }
  var log = $("chat-log"), input = $("chat-input"), sendBtn = $("chat-send"), stopBtn = $("chat-stop"),
      statusEl = $("chat-status"), titleEl = $("chat-title"), banner = $("chat-banner");
  var render = mdviewChatRenderer(cfg.dir);
  var tools = {}, cards = {}, streams = new Map(), source = null, following = false, offset = 0, busy = false,
      retry = 2000, replaying = false;

  function el(tag, cls, text){
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  }
  function atBottom(){ return window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 200; }
  function finding(){ return !!document.querySelector("#mdv-find:not([hidden])"); }
  function toEnd(){ if (!finding()) window.scrollTo(0, document.documentElement.scrollHeight); }
  function add(node, queued){
    var stick = atBottom();
    // Leave pending messages below the active reply until the server accepts them.
    if (cfg.codex && !queued && waiting.length) log.insertBefore(node, waiting[0].node);
    else log.appendChild(node);
    if (stick && !replaying) toEnd();
    return node;
  }
  function setMd(node, text){
    try { node.innerHTML = render(text); }
    catch (e) { node.textContent = text; }
  }
  var dotsTimer = null;
  // The status line and the button row take room at the bottom when they appear. If the end of the chat
  // was in view, it stays in view: otherwise they would cover the last message.
  function keepEnd(change){
    var stick = atBottom();
    change();
    if (stick && !replaying) { toEnd(); setTimeout(toEnd, 60); }
  }
  function status(text){ keepEnd(function(){ setStatus(text); }); }
  // Whatever grows after the scroll (a Waiting row added to a message, a status line that wraps, a reply
  // being painted) keeps the end in view as long as the reader was at the end. Scrolling up releases it.
  var pinned = true;
  window.addEventListener("scroll", function(){ pinned = atBottom(); }, { passive: true });
  if (window.ResizeObserver) {
    var pinObserver = new ResizeObserver(function(){ if (pinned && !replaying) toEnd(); });
    pinObserver.observe(log);
    pinObserver.observe($("composer"));
  }
  function setStatus(text){
    clearInterval(dotsTimer);
    var active = /^(Responding|Waiting for .+|Compacting the conversation|답변 작성 중|.+ 대기 중|대화 요약 중)…$/.exec(text || ""), dots = 1;
    statusEl.classList.toggle("shimmer", !!active);
    // The dots not shown yet still take their room, so the centered text does not shift.
    function paint(){
      statusEl.textContent = active[1] + "...".slice(0, dots);
      var rest = document.createElement("span");
      rest.style.visibility = "hidden";
      rest.textContent = "...".slice(dots);
      statusEl.appendChild(rest);
    }
    if (!active) { statusEl.textContent = text || ""; return; }
    paint();
    dotsTimer = setInterval(function(){ dots = dots % 3 + 1; paint(); }, 400);
  }
  __METER__

  function setBusy(on, effort){
    busy = on;
    if (!cfg.interview) meterEl.classList.toggle("responding", on);
    compact();
    stopBtn.hidden = !on;
    if (cfg.codex) {
      // Older turn_start records have no effort. A recorded null means CLI default.
      if (on && !cfg.interview) setLook(codexLooks.get(effort === undefined ? tuning.effort : effort) || LOOKS.blue);
      else previewCodexLook();
      sendBtn.textContent = on ? ui("Queue") : ui("Send");
      sendBtn.title = on ? ui("Enter queues for the next turn · Ctrl+Enter steers this turn") : ui("Send");
    }
    $("chat-spin").hidden = !on;
    if (on) status(ui("Responding…"));
  }

  // Pasted blocks and attached files travel inside the message text; show them folded.
  var SPECIAL = /<mdview-paste lines="(\d+)">\n?([\s\S]*?)\n?<\/mdview-paste>|<mdview-file name="([^"]*)" size="([^"]*)">([^<]*)<\/mdview-file>/g;
  function userText(node, text){
    var last = 0, m;
    function plain(t){ t = t.replace(/^\s+|\s+$/g, ""); if (t) node.appendChild(el("div", "", t)); }
    SPECIAL.lastIndex = 0;
    while ((m = SPECIAL.exec(text))) {
      plain(text.slice(last, m.index));
      if (m[1] !== undefined) {
        var block = el("details", "paste");
        block.appendChild(el("summary", "", ui("Pasted text · {0} lines", m[1])));
        block.appendChild(el("pre", "source", m[2]));
        node.appendChild(block);
      } else {
        var chip = el("span", "filechip", m[3] + " · " + m[4]);
        chip.title = m[5];
        node.appendChild(chip);
      }
      last = SPECIAL.lastIndex;
    }
    plain(text.slice(last));
  }
  let interviewPrompt = !!cfg.interview;
  let displayedPrompt = null;
  function addUser(ev, queued){
    if (!ev.t && !(ev.images || []).length) return;
    // The opening message is visible as soon as the server accepts it, even
    // while the CLI is starting. Skip its first echo from the event stream.
    if (displayedPrompt !== null && !queued) {
      const echo = ev.t === displayedPrompt;
      displayedPrompt = null;
      if (echo) return;
    }
    var node = el("div", "msg user");
    if (interviewPrompt && ev.t && !queued) {
      // A reopened conversation may have used a different template or edited prompt.
      interviewPrompt = false;
      const details = el("details","paste interview-message");
      details.append(el("summary","",ui("Interview prompt")), el("pre","source",ev.t));
      node.appendChild(details);
      node.appendChild(el("div", "interview-excerpt", ev.t.trim().split("\n")[0]));
    } else if (ev.t) userText(node, ev.t);
    (ev.images || []).forEach(function(ref){
      var img = el("img", "chatimg");
      img.alt = ui("Attached image");
      img.src = cfg.image + "?sid=" + cfg.sid + "&ref=" + encodeURIComponent(ref);
      node.appendChild(img);
    });
    add(node, queued);
    return node;
  }
  var waiting = [];  // bubbles of messages that wait for the current turn to end
  function addWaiting(ev){
    var node = addUser(ev, true);
    if (!node) return;
    // Codex keeps a visible pending row until turn/steer is acknowledged.
    if (!cfg.codex && ev.now) { waiting.push({ id: ev.id, node: node, row: null }); liftAboveWaiting(node); return; }
    node.classList.add("pending");
    var row = el("div", "pendingrow");
    row.appendChild(el("span", "pendinglabel", ui("Waiting")));
    var button = el("button", "", ui("Steer⏎"));
    button.title = ui("Send this message to {0} in the current turn", provider);
    if (cfg.codex && ev.now) {
      row.firstChild.textContent = ui("Steering…");
      button.disabled = true;
    }
    button.addEventListener("click", function(){
      if (cfg.codex) { steerCodex(ev.id); return; }
      button.disabled = true;
      post({ sid: cfg.sid, kind: "sendnow", id: ev.id }).then(function(j){
        if (!j.ok || j.old_runner) button.disabled = false;
        else markSent(ev.id);
        status(j.old_runner ? ui("This chat's process is an older version. Use End Process, then try again.")
                            : j.ok ? ui("Sending this message now.") : ui("Could not send."));
      }).catch(function(){ button.disabled = false; status(ui("Could not send. Check the connection.")); });
    });
    row.appendChild(button);
    node.appendChild(row);
    waiting.push({ id: ev.id, node: node, row: row });
  }
  function steerCodex(id){
    var item = waiting.find(function(w){ return w.id === id; });
    if (!item || !item.row || item.row.lastChild.disabled) return;
    var row = item.row;
    row.lastChild.disabled = true;
    row.firstChild.textContent = ui("Steering…");
    post({ sid: cfg.sid, kind: "sendnow", id: id }).then(function(j){
      if (!j.ok && item.row) {
        row.lastChild.disabled = false;
        row.firstChild.textContent = j.error === "different_mode" ? ui("Queued · different permission mode") : ui("Waiting");
      }
    }).catch(function(){
      if (item.row) { row.lastChild.disabled = false; row.firstChild.textContent = ui("Check connection"); }
    });
  }
  function clearWaitingLook(item){
    item.node.classList.remove("pending");
    if (item.row) { item.node.removeChild(item.row); item.row = null; }
  }
  // A message that goes to Claude now moves above the bubbles that still wait, in the order Claude reads them.
  function liftAboveWaiting(node){
    for (var i = 0; i < waiting.length; i++) {
      var other = waiting[i];
      if (other.row && other.node !== node && (other.node.compareDocumentPosition(node) & Node.DOCUMENT_POSITION_FOLLOWING)) {
        other.node.parentNode.insertBefore(node, other.node);
        return;
      }
    }
  }
  function markSent(id){
    waiting.forEach(function(item){ if (item.id === id) { clearWaitingLook(item); liftAboveWaiting(item.node); } });
  }
  function promoteWaiting(ev){
    for (var i = 0; i < waiting.length; i++) {
      if (waiting[i].id !== ev.id) continue;
      var item = waiting.splice(i, 1)[0];
      if (cfg.codex) liftAboveWaiting(item.node);
      if (ev.k === "unsent" || ev.k === "unconfirmed") {
        item.row.textContent = ev.k === "unsent" ? ui("Not sent") : ui("Delivery unknown · check before resending");
        item.row = null;
      } else clearWaitingLook(item);
      return;
    }
  }
  function dropWaiting(ids){
    waiting = waiting.filter(function(item){
      if (ids.indexOf(item.id) < 0) return true;
      if (item.node.parentNode) item.node.parentNode.removeChild(item.node);
      return false;
    });
  }
  var proposal = null;
  function startTurn(ev){
    if (proposal) { proposal.actions.remove(); proposal = null; }
    if (ev.ids) dropWaiting(ev.ids);
    else if (ev.t || (ev.images || []).length) dropWaiting(waiting.length ? [waiting[0].id] : []);
    addUser(ev);
    if (!ev.keep) setMeter(0, true);  // a message sent with Ctrl+Enter goes on from the count before
    setBusy(true, ev.effort);
  }

  // ---------- streaming text ----------
  // Codex can interleave items. Claude uses a single stream (undefined id).
  function delta(t, id){
    var live = streams.get(id);
    if (!live) {
      live = { node: add(el("div", "msg")), text: "", timer: null };
      streams.set(id, live);
    }
    live.text += t;
    if (!live.timer) live.timer = setTimeout(function(){
      live.timer = null;
      var stick = atBottom();
      setMd(live.node, live.text);
      if (stick && !replaying) toEnd();
    }, 90);
  }
  function finalText(t, id){
    var live = streams.get(id), stick = atBottom();
    if (live) { clearTimeout(live.timer); streams.delete(id); }
    var node = live ? live.node : add(el("div", "msg"));
    setMd(node, t);
    if (cfg.interview) summarizeStructure(node);
    if (stick && !replaying) toEnd();
    return node;
  }
  function finishStreams(){
    streams.forEach(function(live, id){ finalText(live.text, id); });
  }

  // ---------- tools ----------
  function toolLine(input){
    input = input || {};
    var s = input.command || input.file_path || input.notebook_path || input.pattern || input.url || input.query || input.description || "";
    return String(s).split("\n")[0].slice(0, 140);
  }
  var running = {}, background = 0;
  function cardStatus(){
    const question = cfg.codex && Object.values(cards).some(c => c.classList.contains("question"));
    status(question ? ui("Question from Codex") : ui("Waiting for your permission answer."));
  }
  function showActivity(){
    if (!busy || replaying) return;
    if (cfg.codex && Object.keys(cards).length) { cardStatus(); return; }
    var ids = Object.keys(running);
    status(ids.length ? ui("Waiting for {0}…", running[ids[ids.length - 1]]) : ui("Responding…"));
  }
  function showBackground(){
    if (busy || !background) return;
    $("chat-spin").hidden = false;
    status(ui(background > 1 ? "Waiting for {0} background tasks…" : "Waiting for {0} background task…", background));
  }
  function labelToolGroup(group){
    const count = group.childElementCount - 1;
    const failed = Number(group.dataset.failed || 0);
    group.firstElementChild.textContent = ui(count === 1 ? "{0} tool call" : "{0} tool calls", count) +
      (failed ? " · " + ui("{0} failed", failed) : "");
  }
  function addTool(ev){
    running[ev.id] = ev.name || ui("Tool");
    showActivity();
    var d = el("details", "tool"), s = el("summary");
    s.appendChild(el("strong", "", ev.name || ui("Tool")));
    s.appendChild(document.createTextNode(" " + toolLine(ev.input)));
    d.appendChild(s);
    d.appendChild(el("pre", "source", JSON.stringify(ev.input, null, 2)));
    tools[ev.id] = d;
    // Only adjacent tools share a disclosure. Messages and approval cards
    // stay at the top level, even when results arrive out of order.
    let group = cfg.codex && waiting.length ? waiting[0].node.previousElementSibling : log.lastElementChild;
    if (!group || !group.classList.contains("tool-group")) {
      group = el("details", "tool-group");
      group.appendChild(el("summary"));
    }
    const stick = group.open && !replaying && atBottom();
    group.appendChild(d);
    labelToolGroup(group);
    if (!group.parentElement) add(group);
    else if (stick) toEnd();
  }
  function addResult(ev){
    delete running[ev.id];
    showActivity();
    var d = tools[ev.id];
    if (!d) return;
    if (ev.err && !d.classList.contains("err")) {
      d.classList.add("err");
      const group = d.parentElement;
      group.dataset.failed = String(Number(group.dataset.failed || 0) + 1);
      labelToolGroup(group);
    }
    d.appendChild(el("pre", "source", ev.t || ui("(no output)")));
  }

  // ---------- permission prompts ----------
  var destination = { session: ui("this session"), localSettings: ui("this project, only me"), projectSettings: ui("this project, shared"),
                      userSettings: ui("all projects"), cliArg: ui("this run") };
  function suggestionLabel(s){
    var where = destination[s.destination] ? " (" + destination[s.destination] + ")" : "";
    if (s.type === "setMode") {
      return (s.mode === "acceptEdits" ? ui("Allow file edits automatically") : ui("Change permission mode: ") + s.mode) + where;
    }
    if (s.type === "addRules" || s.type === "replaceRules") {
      var rules = (s.rules || []).map(function(r){
        return r.toolName + (r.ruleContent ? "(" + r.ruleContent + ")" : "");
      }).join(", ");
      return ui("Don't ask again: ") + rules + where;
    }
    if (s.type === "addDirectories") return ui("Allow folder access: ") + (s.directories || []).join(", ") + where;
    return JSON.stringify(s);
  }
  function diffView(oldText, newText){
    var pre = el("pre", "source");
    String(oldText || "").split("\n").forEach(function(l){ pre.appendChild(el("span", "del", "- " + l + "\n")); });
    String(newText || "").split("\n").forEach(function(l){ pre.appendChild(el("span", "add", "+ " + l + "\n")); });
    return pre;
  }
  function permBody(card, ev){
    var inp = ev.input || {};
    if (cfg.codex) {
      if (inp.cwd) card.appendChild(el("div", "hint", inp.cwd));
      if (inp.command) card.appendChild(el("pre", "source", inp.command));
      if (inp.actions) card.appendChild(el("pre", "source", JSON.stringify(inp.actions, null, 2)));
      if (inp.network) card.appendChild(el("pre", "source", JSON.stringify(inp.network, null, 2)));
      if (inp.permissions) card.appendChild(el("pre", "source", JSON.stringify(inp.permissions, null, 2)));
      if (inp.grantRoot) card.appendChild(el("div", "hint", ui("Write access under {0}", inp.grantRoot)));
      (inp.changes || []).forEach(change => {
        const kind = change.kind || {};
        const dest = kind.move_path ? " → " + kind.move_path : "";
        card.appendChild(el("div", "hint", (kind.type || ui("Edit")) + " · " + change.path + dest));
        const pre = el("pre", "source");
        (change.diff || "").split("\n").forEach(line => {
          const cls = line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : "";
          pre.appendChild(el("span", cls, line + "\n"));
        });
        card.appendChild(pre);
      });
      return;
    }
    if (inp.file_path) card.appendChild(el("div", "hint", inp.file_path));
    if (inp.description) card.appendChild(el("div", "hint", inp.description));
    if (ev.tool === "Bash") card.appendChild(el("pre", "source", inp.command || ""));
    else if (ev.tool === "Edit") card.appendChild(diffView(inp.old_string, inp.new_string));
    else if (ev.tool === "Write") card.appendChild(el("pre", "source", inp.content || ""));
    else if (inp.plan) {
      var p = el("div"); setMd(p, inp.plan);
      if (cfg.interview) summarizeStructure(p);
      card.appendChild(p);
    }
    else card.appendChild(el("pre", "source", JSON.stringify(inp, null, 2)));
  }
  function answerCard(ev, card, body){
    var buttons = card.querySelectorAll("button");
    function lock(on){ Array.prototype.forEach.call(buttons, function(b){ b.disabled = on; }); }
    lock(true);
    if (ev.k === "question") {
      // Async answers are user messages. Steer a running turn, or resume after it finishes.
      const text = ev.input.questions.map(q => q.question + "\n" +
        (body.behavior === "skip" ? "(Skipped)" : body.answers[q.id])).join("\n\n");
      post({sid:cfg.sid, kind:"user", text, answerTo:ev.id, now:true, model:modelEl.value || "default",
            effort:tuning.effort, fast:tuning.fast, mode:modeEl.value}).then(j => {
        if (!j.ok) {
          if (j.error === "closed") closePerm({id:ev.id, behavior:"cancelled"});
          else { lock(false); status(ui("Could not send the answer.")); }
          return;
        }
        closePerm({id:ev.id, behavior:body.behavior});
        if (!j.queued || (!following && j.offset >= offset)) follow(j.offset);
      }).catch(() => { lock(false); status(ui("Could not confirm the answer.")); });
      return;
    }
    body.sid = cfg.sid; body.kind = "perm"; body.id = ev.id;
    post(body).then(function(j){
      if (j.ok) return;
      if (j.error === "closed" || j.error === "not_running") {
        status(ui("This request has already closed."));
      } else if (j.error === "viewer_restarted") {
        status(ui("Viewer restarted. Stop this turn and send the message again."));
      } else {
        lock(false);
        status(ui("Could not send the answer."));
      }
    }).catch(function(){ lock(false); status(ui("Could not send the answer. Check the connection.")); });
  }
  function questionCard(ev, card){
    if (cfg.codex) card.classList.add("question");
    var groups = ((ev.input || {}).questions || []).map(function(q, i){
      var f = el("fieldset"), type = q.multiSelect ? "checkbox" : "radio";
      if (cfg.codex && q.header) f.appendChild(el("legend", "hint", q.header));
      f.appendChild(el("div", "", q.question));
      (q.options || []).forEach(function(o){
        var label = el("label"), box = el("input");
        box.type = type; box.name = "q" + ev.id + i; box.value = o.label;
        label.appendChild(box);
        label.appendChild(document.createTextNode(" " + o.label));
        if (o.description) label.appendChild(el("span", "hint", " — " + o.description));
        f.appendChild(label);
      });
      var other = el("input"); other.type = "text"; other.placeholder = ui("Other (type your own)");
      if (cfg.codex) {
        if (q.isSecret) { other.type = "password"; other.autocomplete = "off"; }
        if (!q.options || !q.options.length) other.placeholder = ui("Your answer");
        f.addEventListener("change", e => { if (e.target.type === "radio") other.value = ""; });
        other.addEventListener("input", () => f.querySelectorAll("input:checked").forEach(b => b.checked = false));
      }
      f.appendChild(other);
      card.appendChild(f);
      return { q: q, f: f, other: other };
    });
    var row = el("div", "buttons"), ok = el("button", "ok", ui("Send answer")), no = el("button", "", ui("Skip"));
    ok.addEventListener("click", function(){
      var answers = Object.create(null), missing = false;
      groups.forEach(function(g){
        var picked = Array.prototype.slice.call(g.f.querySelectorAll("input:checked")).map(function(b){ return b.value; });
        if (g.other.value.trim()) picked.push(g.other.value.trim());
        if (!picked.length) missing = true;
        answers[cfg.codex ? g.q.id : g.q.question] = picked.join(", ");
      });
      if (missing) { status(ui("Please answer every question.")); return; }
      answerCard(ev, card, { behavior: cfg.codex ? "answer" : "allow", answers: answers });
    });
    no.addEventListener("click", function(){ answerCard(ev, card, { behavior: cfg.codex ? "skip" : "deny", message: ui("The user skipped the question.") }); });
    row.appendChild(ok); row.appendChild(no);
    card.appendChild(row);
  }
  // The panel is shown, and the window holding it is the active one.
  function isLooking(){
    try {
      const frame = window.frameElement;
      return (!frame || (frame.getClientRects().length && frame.offsetWidth > 0)) &&
        window.innerWidth > 0 && document.visibilityState === "visible" && window.top.document.hasFocus();
    }
    catch (e) { return false; }
  }
  function markSeen(id){
    if (cfg.trashed) return;
    fetch(cfg.seen, { method: "POST",
      headers: { "Content-Type": "application/json", "X-Mdview-Token": cfg.token },
      body: JSON.stringify({ sid: cfg.sid, id: id }) }).catch(function(){});
  }
  function addPerm(ev){
    var card = el("div", "perm");
    cards[ev.id] = card;
    card.asyncQuestion = ev.k === "question";
    if (ev.tool === "AskUserQuestion") {
      card.appendChild(el("h4", "", ui("Question from {0}", provider)));
      questionCard(ev, card);
    } else {
      card.appendChild(el("h4", "", ui("Permission request: ") + (ev.label || ev.tool)));
      if (ev.desc && !(ev.input || {}).file_path && ev.desc !== (ev.input || {}).description) card.appendChild(el("div", "hint", ev.desc));
      permBody(card, ev);
      const row = el("div", "buttons");
      const reason = el("input");
      if (!cfg.codex) {
        reason.type = "text";
        reason.placeholder = ui("Message to Claude if you deny (optional)");
        card.appendChild(reason);
      }
      const choices = (ev.choices || ["allow", "deny"]).filter(action =>
        !cfg.interview || action === "deny" || action === "cancel");
      function decision(value, label) {
        if (!choices.includes(value)) return;
        const button = el("button", value === "allow" ? "ok" : "", label);
        button.addEventListener("click", () => {
          const answer = {behavior:value};
          if (!cfg.codex && value === "deny") answer.message = reason.value.trim();
          answerCard(ev, card, answer);
        });
        row.appendChild(button);
      }
      decision("allow", cfg.codex ? (ev.turnGrant ? ui("Allow for this turn") : ui("Allow once")) : ui("Allow"));
      decision("similar", ui("Allow similar this turn"));
      if (!cfg.interview && (ev.sugg || []).length) {
        var always = el("button", "", ev.sugg.map(suggestionLabel).join(" · "));
        always.addEventListener("click", function(){ answerCard(ev, card, { behavior: "allow", always: true }); });
        row.appendChild(always);
      }
      decision("deny", ui("Deny"));
      decision("cancel", ui("Deny and stop"));
      card.appendChild(row);
    }
    add(card);
    if (!replaying) {
      cardStatus();
      if (isLooking()) markSeen(ev.id);
    }
  }
  function closePerm(ev){
    var card = cards[ev.id];
    if (!card) return;
    delete cards[ev.id];
    card.classList.add("closed");
    Array.prototype.forEach.call(card.querySelectorAll("button, input"), function(b){ b.disabled = true; });
    var word = { answer: ui("Answer sent."), skip: ui("Skipped."), allow: ui("Allowed."), similar: ui("Allowed similar actions this turn."), deny: ui("Denied."),
                 cancel: ui("Denied and stopped."), cancelled: ui("The request was cancelled.") }[ev.behavior] || "";
    card.appendChild(el("div", "hint", word));
    showActivity();
  }

  // ---------- events ----------
  function apply(ev){
    switch (ev.k) {
      case "user": addUser(ev); break;
      case "turn_start": startTurn(ev); break;
      case "queued": addWaiting(ev); break;
      case "deferred":
        waiting.forEach(function(item){
          if (item.id === ev.id && item.row) {
            item.row.firstChild.textContent = ui("Waiting for next turn");
            item.row.lastChild.disabled = false;
          }
        });
        break;
      case "unsent": case "unconfirmed":
      case "promoted": promoteWaiting(ev); if (cfg.codex) showActivity(); break;
      case "unqueued":
        dropWaiting(ev.ids || []);
        if (!replaying && (ev.texts || []).length) {
          input.value = ev.texts.join("\n") + (input.value ? "\n" + input.value : "");
          if (!finding()) input.focus();
          status(ui("Queued messages are back in the input."));
        }
        break;
      case "tasks":
        background = ev.n;
        if (background) showBackground();
        else if (!busy) { $("chat-spin").hidden = true; status(""); }
        break;
      case "status":
        if (ev.s === "compacting") status(ui("Compacting the conversation…"));
        else if (busy && /^(Compacting|대화 요약 중)/.test(statusEl.textContent)) status(ui("Responding…"));
        break;
      case "meter": setMeter(ev.n); break;
      case "model": $("chat-model-now").textContent = ev.name; setModelLook(ev.name, ev.behind); nameModel(ev.name); break;
      case "mode": modeEl.value = cfg.interview ? "plan" : ev.name; saveMode(); break;
      case "d": delta(ev.t, ev.id); break;
      case "text": {
        const node = finalText(ev.t, ev.id);
        if (cfg.codex && !cfg.starter && ev.plan && ev.t.trim()) planCard(node, ev.t);
        break;
      }
      case "tool": addTool(ev); break;
      case "result": addResult(ev); break;
      case "question": {
        const live = streams.get(ev.id);
        if (live) { clearTimeout(live.timer); live.node.remove(); streams.delete(ev.id); }
        addPerm(ev);
        break;
      }
      case "perm": addPerm(ev); break;
      case "perm_done": closePerm(ev); break;
      case "conflict": {
        const warning = el("div", "banner edit-conflict", ev.t);
        warning.setAttribute("role", "alert");
        add(warning);
        break;
      }
      case "note": add(el("div", "chatnote", ev.t)); break;
      case "done":
        if (cfg.codex && ev.err) waiting.slice().forEach(item => promoteWaiting({k:"unsent", id:item.id}));
        if (cfg.codex) Object.keys(cards).forEach(id => {
          if (!cards[id].asyncQuestion) closePerm({id, behavior:"cancelled"});
        });
        finishStreams();
        setBusy(false);
        if (proposal && !ev.err && ev.subtype === "success" && !waiting.length)
          proposal.node.appendChild(proposal.actions);
        if (ev.subtype === "error_during_execution") status(ui("Stopped."));
        else if (ev.err) { add(el("div", "chatnote error", ev.text || ui("An error occurred."))); status(ui("An error occurred.")); }
        else status("");
        running = {};
        showBackground();
        break;
      case "exit":
        stopFollow();
        if (busy) setBusy(false);
        if (ev.stopped) {
          waiting.splice(0).forEach(function(item){
            if (!item.row) return;
            item.row.textContent = "";
            item.row.appendChild(el("span", "pendinglabel", ui("Not sent")));
          });
          finishStreams();
          add(el("div", "chatnote", ui("Process ended. Send a message to continue.")));
          status("");
        } else if (ev.code) { add(el("div", "chatnote error", ui("CLI exited unexpectedly. ") + (ev.detail || ""))); status(ui("Exited unexpectedly")); }
        break;
      case "dead":
        if (cfg.codex) waiting.slice().forEach(item => promoteWaiting({k:"unconfirmed", id:item.id}));
        finishStreams();
        stopFollow();
        if (busy) setBusy(false);
        add(el("div", "chatnote error", ui("Lost contact with the CLI process. Send a message to continue.")));
        break;
    }
  }
  // The End Process button is in the panel header, outside this frame.
  var ending = false;
  function reportProcess(live){ window.parent.postMessage({ mdview: "process", live: live }, location.origin); }
  window.addEventListener("pagehide", function(){ reportProcess(false); });
  window.addEventListener("message", function(e){
    if (e.source !== window.parent || e.origin !== location.origin || !e.data) return;
    if (e.data.mdview === "stop") { if (busy) stop(); return; }  // Ctrl+C pressed elsewhere in the window
    if (e.data.mdview !== "end-process" || ending) return;
    if (busy && !window.confirm(cfg.codex && waiting.length
        ? ui("Stop this turn and cancel all queued messages?")
        : ui("Stop the running turn and end this chat's process?"))) return;
    ending = true;
    post({ sid: cfg.sid, kind: "shutdown" }).then(function(j){
      if (j.old_runner) { ending = false; status(ui("This chat's process is an older version, so this button cannot end it. It ends by itself after 20 minutes without input.")); }
      else if (!j.ok) { ending = false; status(ui("The process has already ended.")); }
      else status(ui("Ending the process…"));
    }).catch(function(){ ending = false; status(ui("Could not send the request to end the process.")); });
  });
  function stopFollow(){
    following = false;
    previewCodexLook();
    reportProcess(false);
    running = {};
    background = 0;
    if (!busy) $("chat-spin").hidden = true;
    if (source) { source.close(); source = null; }
  }
  function follow(from){
    offset = from;
    following = true;
    ending = false;
    reportProcess(true);
    if (source) source.close();
    source = new EventSource(cfg.events + "?sid=" + cfg.sid + "&offset=" + offset);
    source.onopen = function(){ retry = 2000; if (cfg.codex && busy) showActivity(); };
    source.onmessage = function(e){
      var m;
      try { m = JSON.parse(e.data); } catch (err) { return; }
      if (m.reset) { location.reload(); return; }
      if (!m.e || (cfg.codex && m.o <= offset && m.e.k !== "dead")) return;
      offset = m.o;
      apply(m.e);
    };
    source.onerror = function(){
      if (!following) return;
      source.close(); source = null;
      status(ui("Reconnecting to the server…"));
      setTimeout(function(){ if (following) follow(offset); }, retry);
      retry = Math.min(retry * 2, 15000);
    };
  }

  // ---------- input ----------
  function post(body, again){
    if (cfg.trashed) return Promise.resolve({ok:false, error:"trashed"});
    if (cfg.interview && (body.kind === "user" || body.kind === "mode")) body.mode = "plan";
    if (cfg.design) body.design = true;
    body.dir = cfg.dir;
    body.connection = cfg.connection;
    return fetch(cfg.send, { method: "POST",
      headers: { "Content-Type": "application/json", "X-Mdview-Token": cfg.token },
      body: JSON.stringify(body) }).then(function(r){ return r.json(); }).then(function(j){
        // The viewer was restarted after this page loaded: take the new page token and send once more.
        if (j.error !== "stale_page" || again) return j;
        return fetch(location.href, { cache: "no-store" }).then(function(r){ return r.text(); }).then(function(t){
          var m = /"token": "([^"]+)"/.exec(t);
          if (!m) return j;
          cfg.token = m[1];
          return post(body, true);
        });
      });
  }
  // An attachment is an image (sent as a picture), a file (saved on the server for Claude to read),
  // or a long paste (sent with the message and shown folded).
  var attachments = [], attachBox = $("chat-attach"), MAX_IMAGES = 5, MAX_FILES = 5, MAX_SIDE = 2000,
      MAX_BASE64 = 5000000, MAX_FILE = 15 * 1024 * 1024, LONG_PASTE_CHARS = 1000, LONG_PASTE_LINES = 15;
  function countOf(kind){ return attachments.filter(function(a){ return a.kind === kind; }).length; }
  function lineCount(t){ return t.split("\n").length; }
  function sizeText(n){ return n < 1024 ? n + " B" : n < 1048576 ? (n / 1024).toFixed(1) + " KB" : (n / 1048576).toFixed(1) + " MB"; }
  function showAttachments(){
    attachBox.textContent = "";
    attachments.forEach(function(a, i){
      var wrap, remove = el("button", "", "×");
      if (a.kind === "image") {
        wrap = el("span", "thumb");
        var img = el("img");
        img.src = "data:" + a.media + ";base64," + a.data;
        img.alt = ui("Pasted image");
        wrap.appendChild(img);
      } else if (a.kind === "paste") {
        wrap = el("span", "thumb chip", ui("Pasted text · {0} lines", lineCount(a.text)));
        wrap.title = a.text.slice(0, 400);
      } else {
        wrap = el("span", "thumb chip", a.name + " · " + sizeText(a.size));
        wrap.title = a.name;
      }
      remove.title = ui("Remove");
      remove.addEventListener("click", function(){ attachments.splice(i, 1); showAttachments(); });
      wrap.appendChild(remove);
      attachBox.appendChild(wrap);
    });
  }
  // Large screenshots are scaled down here, so they fit the size the API accepts.
  function addImage(file){
    function fail(){ status(ui("Could not read the image.")); }
    var reader = new FileReader();
    reader.onerror = fail;
    reader.onload = function(){
      var img = new Image();
      img.onerror = fail;
      img.onload = function(){
        var scale = Math.min(1, MAX_SIDE / Math.max(img.naturalWidth, img.naturalHeight)),
            canvas = document.createElement("canvas");
        canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
        canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
        var ctx = canvas.getContext("2d");
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
        var url = canvas.toDataURL("image/png"), media = "image/png";
        if (url.length > MAX_BASE64) {
          ctx.globalCompositeOperation = "destination-over";
          ctx.fillStyle = "#fff";
          ctx.fillRect(0, 0, canvas.width, canvas.height);
          url = canvas.toDataURL("image/jpeg", 0.9);
          media = "image/jpeg";
        }
        if (url.length > MAX_BASE64) { status(ui("The image is too large to attach.")); return; }
        if (countOf("image") >= MAX_IMAGES) { status(ui("You can send up to {0} images at once.", MAX_IMAGES)); return; }
        attachments.push({ kind: "image", media: media, data: url.slice(url.indexOf(",") + 1) });
        showAttachments();
      };
      img.src = reader.result;
    };
    reader.readAsDataURL(file);
  }
  function addFile(file){
    if (file.type.indexOf("image/") === 0) { addImage(file); return; }
    if (countOf("file") >= MAX_FILES) { status(ui("You can attach up to {0} files at once.", MAX_FILES)); return; }
    if (file.size > MAX_FILE) { status(ui("{0} is larger than 15 MB.", file.name)); return; }
    var reader = new FileReader();
    reader.onerror = function(){ status(ui("Could not read {0}.", file.name || ui("the file"))); };
    reader.onload = function(){
      var url = String(reader.result);
      attachments.push({ kind: "file", name: file.name || "file", size: file.size, data: url.slice(url.indexOf(",") + 1) });
      showAttachments();
    };
    reader.readAsDataURL(file);
  }
  document.addEventListener("paste", function(e){
    if (cfg.interview && input.disabled) return;
    var data = e.clipboardData;
    if (!data) return;
    var plain = data.getData("text/plain") || "";
    var files = Array.prototype.slice.call(data.items || []).filter(function(item){ return item.kind === "file"; })
      .map(function(item){ return item.getAsFile(); }).filter(Boolean);
    // Office apps and web pages offer a picture of copied text too; that paste should stay text.
    var richText = Array.prototype.indexOf.call(data.types, "text/html") >= 0 && plain.trim();
    if (files.length && !richText) {
      e.preventDefault();
      files.forEach(addFile);
      input.focus();
    } else if (e.target === input &&
               (plain.length > LONG_PASTE_CHARS || lineCount(plain) > LONG_PASTE_LINES)) {
      e.preventDefault();
      attachments.push({ kind: "paste", text: plain });
      showAttachments();
    }
  });
  var composer = $("composer");
  function hasFiles(e){ return e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types, "Files") >= 0; }
  document.addEventListener("dragover", function(e){
    if (!hasFiles(e)) return;
    e.preventDefault();
    if (cfg.trashed || (cfg.interview && input.disabled)) return;
    e.dataTransfer.dropEffect = "copy";
    composer.classList.add("dropping");
  });
  document.addEventListener("dragleave", function(e){ if (!e.relatedTarget) composer.classList.remove("dropping"); });
  document.addEventListener("drop", function(e){
    if (!hasFiles(e)) return;
    e.preventDefault();
    if (cfg.trashed || (cfg.interview && input.disabled)) return;
    composer.classList.remove("dropping");
    var files = Array.prototype.slice.call(e.dataTransfer.files);
    if (!files.length) return;
    files.forEach(addFile);
    input.focus();
  });
  var modelEl = $("chat-model"), MODEL_KEY = "mdview-chat-model-" + provider;
  try {
    var savedModel = localStorage.getItem(MODEL_KEY + "-" + cfg.sid) || cfg.defaultModel;
    if (!cfg.codex && !savedModel) savedModel = localStorage.getItem(MODEL_KEY);
    if (savedModel && Array.from(modelEl.options).some(function(o){ return o.value === savedModel; }))
      modelEl.value = savedModel;
  } catch (e) {}
  if (cfg.codex && !modelEl.options.length) modelEl.hidden = true;
  modelEl.addEventListener("change", function(){
    try { localStorage.setItem(MODEL_KEY + "-" + cfg.sid, modelEl.value); if (!cfg.codex && !cfg.design) localStorage.setItem(MODEL_KEY, modelEl.value); } catch (e) {}
  });
  var tuning = {};
  function bindPanel(btn, panel, focusTarget) {
    function place(){
      const row = btn.parentElement;
      const left = btn.offsetLeft + (btn.offsetWidth - panel.offsetWidth) / 2;
      panel.style.left = Math.max(0, Math.min(left, row.clientWidth - panel.offsetWidth)) + "px";
    }
    function toggle(open) {
      panel.hidden = !open;
      btn.setAttribute("aria-expanded", String(open));
      if (open) {
        place();
        focusTarget().focus({preventScroll:true});
      }
    }
    function close() {
      toggle(false);
      btn.focus({preventScroll:true});
    }
    function dismiss(e) {
      if (!panel.hidden && !panel.contains(e.target) && !btn.contains(e.target)) toggle(false);
    }
    btn.addEventListener("click", () => toggle(panel.hidden));
    panel.addEventListener("keydown", e => {
      if (e.key === "Escape") { e.stopPropagation(); close(); }
    });
    document.addEventListener("click", dismiss);
    document.addEventListener("focusin", dismiss);
    window.addEventListener("resize", () => { if (!panel.hidden) place(); });
    return {place, toggle, close};
  }
  if (cfg.codex && !cfg.interview) {
    const btn = $("effort-btn"), panel = $("effort-panel"), slider = $("effort-range"), fast = $("fast-btn");
    let levels = [];
    const label = s => s === "xhigh" ? ui("XHigh") : s.charAt(0).toUpperCase() + s.slice(1);
    const key = () => "mdview-tuning-" + cfg.sid + "-" + modelEl.value;
    const effortPanel = bindPanel(btn, panel, () => slider.disabled ? modelEl : slider);
    function update(save) {
      const index = Number(slider.value), effort = levels[index];
      const name = modelEl.selectedOptions[0]?.textContent || "Codex";
      const value = effort ? ui(label(effort)) : ui("Default");
      if (effort) tuning.effort = effort;
      previewCodexLook();
      $("effort-model").textContent = $("effort-choice").textContent = name;
      $("effort-current").textContent = $("effort-value").textContent = value;
      slider.setAttribute("aria-valuetext", value);
      const portion = index / Math.max(1, levels.length-1);
      $("effort-track").style.setProperty("--fill", "calc(" + (100*portion) + "% + " + (14-28*portion) + "px)");
      Array.from($("effort-stops").children).forEach((dot,i) => dot.classList.toggle("on", i < index));
      fast.setAttribute("aria-pressed", String(!!tuning.fast));
      btn.setAttribute("data-fast", tuning.fast ? "on" : "off");
      btn.setAttribute("aria-label", name + ", " + value + (tuning.fast ? ui(", Fast on") : ui(", Fast off")));
      if (!panel.hidden) effortPanel.place();
      if (save) try { localStorage.setItem(key(), JSON.stringify(tuning)); } catch (e) {}
    }
    function restoreTuning(reset=false) {
      const info = cfg.controls[modelEl.value] || {};
      let saved = {};
      try {
        if (reset === true) localStorage.removeItem(key());
        else saved = JSON.parse(localStorage.getItem(key())) || {};
      } catch (e) {}
      levels = info.levels || [];
      tuning = {};
      btn.disabled = !modelEl.options.length;
      fast.disabled = !info.fast;
      if (info.levels) tuning.fast = !!info.fast && (typeof saved.fast === "boolean" ? saved.fast : info.enabled);
      slider.disabled = levels.length < 2;
      slider.max = Math.max(0, levels.length - 1);
      slider.value = Math.max(0, levels.indexOf(levels.includes(saved.effort) ? saved.effort : info.effort));
      $("effort-stops").replaceChildren(...levels.map(() => document.createElement("i")));
      update(false);
    }
    slider.addEventListener("input", () => update(true));
    fast.addEventListener("click", () => { tuning.fast = !tuning.fast; update(true); });
    $("effort-reset").addEventListener("click", () => restoreTuning(true));
    modelEl.addEventListener("change", () => restoreTuning());
    restoreTuning();
  }
  // The menu names each family with its version (Opus 5.5). The versions in the page are the ones known
  // when it was written; the name of the model a reply really came from (claude-opus-5-5) corrects its
  // family's entry, and the correction is kept for the next page.
  var NAMES_KEY = "mdview-model-names", modelNames = {};
  function showModelNames(){
    for (var i = 0; i < modelEl.options.length; i++) {
      var o = modelEl.options[i];
      if (modelNames[o.value]) o.textContent = modelNames[o.value];
    }
  }
  function nameModel(id){
    var m = /^claude-([a-z]+)-(\d{1,2})(?:-(\d{1,2}))?(?![0-9])/.exec(id || "");
    if (!m) return;
    var label = m[1].charAt(0).toUpperCase() + m[1].slice(1) + " " + m[2] + (m[3] ? "." + m[3] : "");
    if (modelNames[m[1]] === label) return;
    modelNames[m[1]] = label;
    try { localStorage.setItem(NAMES_KEY, JSON.stringify(modelNames)); } catch (e) {}
    showModelNames();
  }
  try { modelNames = JSON.parse(localStorage.getItem(NAMES_KEY) || "{}") || {}; } catch (e) { modelNames = {}; }
  showModelNames();
  // The permission mode is kept per chat. A new chat starts with the user’s safe default.
  var modeEl = $("chat-mode"), MODE_KEY = "mdview-chat-mode-" + cfg.sid;
  function saveMode(){ try { localStorage.setItem(MODE_KEY, modeEl.value); } catch (e) {} }
  const initialMode = cfg.defaultMode || (cfg.codex ? "read-only" : "manual");
  modeEl.value = initialMode;
  try {
    const saved = localStorage.getItem(MODE_KEY);
    if (!cfg.starter && saved && saved !== "full-access") modeEl.value = saved;
    if (!modeEl.value) modeEl.value = cfg.codex ? "read-only" : "manual";
  } catch {}
  modeEl.addEventListener("change", function(){
    saveMode();
    if (cfg.codex || !following) return;  // otherwise it goes with the next message
    post({ sid: cfg.sid, kind: "mode", mode: modeEl.value }).then(function(j){
      if (j.old_runner) status(ui("This chat's process is an older version. The permission mode applies from its next start."));
    }).catch(function(){ status(ui("Could not change the permission mode. Check the connection.")); });
  });
  if (cfg.codex && !cfg.interview) {
    const btn = $("mode-btn"), panel = $("mode-panel");
    const paths = {
      "workspace-write": "M14.5 5.5l4 4 M4 20l4.5-1 12-12a2.83 2.83 0 0 0-4-4l-12 12z",
      "read-only": "M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0z",
      "plan": "M3 6l1.5 1.5L7 4.5 M10 6h11 M3 12l1.5 1.5L7 10.5 M10 12h11 M3 18h3 M10 18h11",
      "full-access": "M8 10V7a5 5 0 0 1 9.8-1.5 M6 10h12a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2z M12 14v3",
      "auto-review": "M12 2l8 3v6c0 5-3.5 9-8 11-4.5-2-8-6-8-11V5z M8.5 12l2.5 2.5 5-5"
    };
    const menu = bindPanel(btn, panel, () => choices[modeEl.selectedIndex]);
    const choices = Array.from(modeEl.options, option => {
      const item = document.createElement("button");
      item.type = "button";
      item.tabIndex = -1;
      item.setAttribute("role", "menuitemradio");
      item.setAttribute("data-mode", option.value);
      item.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" ' +
        'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' + paths[option.value] + '"/></svg>';
      item.append(option.textContent);
      item.title = option.title;
      item.addEventListener("click", () => {
        if (option.value === "full-access" && !confirm(ui("Full access disables approval prompts and sandboxing. Codex can modify files anywhere your Mac account can access. Continue?"))) return;
        modeEl.value = option.value;
        modeEl.dispatchEvent(new Event("change"));
        menu.close();
      });
      panel.append(item);
      return item;
    });
    function showMode() {
      const current = modeEl.selectedIndex;
      choices.forEach((item, i) => item.setAttribute("aria-checked", String(i === current)));
      btn.replaceChildren(choices[current].firstElementChild.cloneNode(true));
      btn.setAttribute("data-mode", modeEl.value);
      btn.title = ui("Permissions for the next message · ") + modeEl.options[current].textContent;
      btn.setAttribute("aria-label", btn.title);
    }
    btn.addEventListener("keydown", e => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); menu.toggle(true); }
    });
    panel.addEventListener("keydown", e => {
      const index = choices.indexOf(document.activeElement), count = choices.length;
      const next = {ArrowDown:(index + 1) % count, ArrowUp:(index + count - 1) % count, Home:0, End:count - 1};
      if (Object.hasOwn(next, e.key)) { e.preventDefault(); choices[next[e.key]].focus(); }
    });
    modeEl.addEventListener("change", showMode);
    showMode();
  }
  if (cfg.starter) {
    modeEl.disabled = true;
    if ($("mode-btn")) $("mode-btn").disabled = true;
    if (!cfg.interview)
      banner.appendChild(el("div", "banner", ui("Design your workspace here. Choose Review Structure in the title bar when the proposal is ready.")));
  }
  function structureIn(block){
    try {
      const value = JSON.parse(block.textContent);
      if (typeof value?.projects === "string" && Array.isArray(value.folders)) return value;
    } catch {}
    return null;
  }
  // Keep the actual proposal available for review without filling the chat with JSON.
  function summarizeStructure(node){
    for (const block of node.querySelectorAll("pre code")) {
      const value = structureIn(block);
      if (!value || !value.folders.every(name => typeof name === "string")) continue;
      const card = el("section","interview-proposal");
      const details = el("details","");
      const pre = block.closest("pre");
      pre.replaceWith(card);
      details.append(el("summary","",ui("Show template JSON")), pre);
      card.append(el("strong","",ui("Proposed structure")),
        el("div","",ui("Projects folder") + " · " + value.projects + "/"));
      if (value.folders.length) card.append(el("div","",value.folders.map(name=>name+"/").join("  ·  ")));
      card.append(details);
    }
  }
  // Only an assistant's proposal is eligible. Never read JSON from the user's
  // example, from the editable prompt, or from another workspace's window.
  window.mdviewProposal = function(){
    const blocks = log.querySelectorAll(".msg:not(.user) pre code, .perm pre code");
    for (const block of Array.from(blocks).reverse()) {
      const value = structureIn(block);
      if (value) return JSON.stringify(value);
    }
    return "";
  };
  if (cfg.interview) {
    let ready = false;
    new MutationObserver(() => {
      const available = !!window.mdviewProposal();
      if (available === ready) return;
      ready = available;
      window.webkit?.messageHandlers?.proposalReady?.postMessage(ready);
    }).observe(log,{childList:true,subtree:true,characterData:true});
  }
  function planCard(node, text){
    node.classList.add("proposal");
    const actions = el("div", "plan-actions");
    const implement = el("button", "", ui("Implement plan"));
    const revise = el("button", "", ui("Revise plan"));
    actions.append(implement, revise);
    proposal = {node, actions};
    function selectMode(mode){
      modeEl.value = mode;
      modeEl.dispatchEvent(new Event("change"));
    }
    revise.onclick = () => { selectMode("plan"); input.focus(); };
    implement.title = ui("Run this plan with Workspace write");
    implement.onclick = async () => {
      if (sending || busy || !proposal || proposal.node !== node) return;
      if (!confirm(ui("Implement this plan in Workspace write mode? Codex can edit files and run commands."))) return;
      sending = sendBtn.disabled = implement.disabled = revise.disabled = true;
      try {
        const j = await post({sid:cfg.sid, kind:"user", implement:true,
          text:"Implement the following approved plan:\n\n" + text,
          model:modelEl.value || "default", effort:tuning.effort, fast:tuning.fast, mode:"workspace-write"});
        if (!j.ok) { status(ui("Could not start the plan. Check the current turn.")); return; }
        actions.remove();
        selectMode("workspace-write");
        follow(j.offset);
      } catch (e) {
        status(ui("Could not confirm execution. Check the chat before retrying."));
      } finally {
        sending = sendBtn.disabled = implement.disabled = revise.disabled = false;
        previewCodexLook();
      }
    };
  }
  var sending = false;
  // Enter queues. Ctrl+Enter requests delivery to the active turn.
  function send(force, how){
    if (cfg.trashed || sending || (cfg.interview && !cfg.connected)) return;
    const setup = cfg.interview && $("interview-setup");
    const prompt = setup && $("interview-prompt");
    if (how === "interview") {
      if (!prompt || $("interview-start").disabled) return;
      if (!prompt.value.trim()) {
        status(ui("Enter an interview prompt before starting."));
        prompt.focus();
        return;
      }
      setup.inert = modelEl.disabled = $("interview-start").disabled = true;
      status(ui("Starting {0}…", provider));
    } else if (setup || (cfg.interview && input.disabled)) return;
    // The reviewed text is the first message. Normal replies use only the chat input.
    var typed = prompt ? prompt.value : input.value;
    if (!typed.trim() && !attachments.length) return;
    var sent = attachments, text = typed;
    function of(kind){ return sent.filter(function(a){ return a.kind === kind; }); }
    var images = of("image").map(function(a){ return { media: a.media, data: a.data }; });
    var files = of("file").map(function(a){ return { name: a.name, data: a.data }; });
    of("paste").forEach(function(a){
      text += (text.trim() ? "\n\n" : "") + '<mdview-paste lines="' + lineCount(a.text) + '">\n' + a.text + "\n</mdview-paste>";
    });
    function restore(){
      if (prompt && setup.isConnected) {
        setup.inert = modelEl.disabled = $("interview-start").disabled = false;
        sendBtn.disabled = true;
        return;
      }
      if (prompt) return;
      input.value = input.value ? typed + "\n" + input.value : typed;
      attachments = sent.concat(attachments);
      showAttachments();
    }
    sending = true; sendBtn.disabled = true;
    if (images.length || files.length) status(ui("Sending attachments…"));
    input.value = "";
    attachments = [];
    showAttachments();
    post({sid: cfg.sid, kind: "user", text, startInterview: prompt ? true : undefined,
      force: !!force, images, files, model: modelEl.value || "default", effort: tuning.effort,
      fast: tuning.fast, mode: modeEl.value, now: how === "now"}).then(function(j){
      sending = false; sendBtn.disabled = false;
      if (!j.ok) restore();
      if (j.ok) {
        banner.textContent = "";
        if (prompt) {
          input.disabled = modelEl.disabled = false;
          addUser({t:text});
          displayedPrompt = text;
          if (!finding()) input.focus();
        }
        if (j.old_runner) status(ui("This chat's process is an older version. The model, permission mode, and queueing apply from its next start."));
        else if (cfg.codex && j.queued) {
          if (how === "now" && !j.steering) status(ui("Different permission mode. Queued for the next turn."));
          else showActivity();
        }
        else if (busy && !cfg.codex) status(how === "now" ? ui("Sending now. A running command moves to the background.") : ui("Queued. Claude reads it when the running tool finishes, or after this turn."));
        else status(ui("Starting {0}…", provider));
        if (cfg.codex ? (!j.queued || (!following && j.offset >= offset)) : !following) follow(j.offset);
      } else if (j.error === "trashed") {
        showTrashNotice();
      } else if (j.error === "account_changed") {
        status(ui("The connection changed. Copy your draft, check the account in Welcome and reopen this chat."));
      } else if (j.error === "design_finished") {
        status(ui("This design is complete. Use + to start a new chat."));
      } else if (j.error === "interview_started") {
        status(ui("This interview has already started. Reopen it to continue. No duplicate was sent."));
      } else if (j.error === "previous_account") {
        status(ui("End the process from the previous connection before sending a new message."));
      } else if (j.error === "in_use") {
        if (window.confirm(ui("This chat changed moments ago. If it is open in a terminal, its history can get tangled. Send anyway?"))) send(true, how);
      } else if (j.error === "restart_needed") {
        status(ui("This chat's process is an older version and cannot take images. It updates after 20 minutes without input."));
      } else if (j.error === "stale_page") {
        status(ui("The viewer was restarted. Reload this page, then send again; your text is still here."));
      } else if (j.error === "no_cwd") {
        status(ui("The folder this chat started in was not found, so it cannot continue."));
      } else if (j.error === "unreachable") {
        status(ui("Could not reach the server. Your text is still here."));
      } else {
        status(ui("Could not send: ") + (j.detail || j.error || ui("unknown error")));
      }
    }).catch(function(){
      sending = false; sendBtn.disabled = false;
      restore();
      status(ui("Could not confirm that it was sent. Check the connection."));
    }).finally(previewCodexLook);
  }
  sendBtn.addEventListener("click", function(){ send(false); });
  function stop(){
    post({ sid: cfg.sid, kind: "interrupt" }).then(function(){ status(ui("Stopping…")); }).catch(function(){});
  }
  stopBtn.addEventListener("click", stop);
  function selectedText(){
    return String(window.getSelection()) || input.value.substring(input.selectionStart, input.selectionEnd);
  }
  // The terminal's keys: Enter queues, Ctrl+Enter sends now, Esc and Ctrl+C stop.
  function sendNow(){
    if (!busy) { send(false); return; }
    if (input.value.trim() || attachments.length) { send(false, "now"); return; }
    // With an empty input, the newest waiting message goes now; the others keep waiting.
    var last = waiting.filter(function(item){ return item.row && (!cfg.codex || !item.row.lastChild.disabled); }).pop();
    if (!last) return;
    if (cfg.codex) { steerCodex(last.id); return; }
    post({ sid: cfg.sid, kind: "sendnow", id: last.id }).then(function(j){
      status(j.old_runner ? ui("This chat's process is an older version. Use End Process, then try again.") : ui("Sending the last waiting message now."));
      if (j.ok && !j.old_runner) markSent(last.id);
    }).catch(function(){});
  }
  function denyNewestCard(){
    var ids = Object.keys(cards);
    if (!ids.length) return false;
    var buttons = cards[ids[ids.length - 1]].querySelectorAll("button");
    for (var i = 0; i < buttons.length; i++) {
      if (!buttons[i].disabled && [ui("Deny"), ui("Deny and stop"), ui("Skip")].includes(buttons[i].textContent)) { buttons[i].click(); return true; }
    }
    return false;
  }
  document.addEventListener("keydown", function(e){
    if (cfg.interview && input.disabled) return;
    if (e.ctrlKey && !e.metaKey && !e.altKey && (e.key === "Enter" || e.code === "Enter")) {
      e.preventDefault();
      // A Korean syllable may still be composing. Leaving the input commits it, so it is sent too.
      if (e.isComposing || e.keyCode === 229) { input.blur(); setTimeout(function(){ sendNow(); input.focus(); }, 0); }
      else sendNow();
      return;
    }
    if (e.isComposing || e.metaKey || e.altKey) return;
    // e.code, because on a Korean layout e.key is the Hangul letter of that key.
    if (e.ctrlKey && !e.shiftKey && e.code === "KeyC" && !selectedText()) {
      if (busy) { e.preventDefault(); stop(); }
      else if (document.activeElement === input && input.value) { e.preventDefault(); input.value = ""; }
      return;
    }
    if (e.key === "Escape") {
      if (denyNewestCard()) { e.preventDefault(); return; }
      if (busy) { e.preventDefault(); stop(); }
    }
  });
  input.addEventListener("keydown", function(e){
    // keyCode 229 covers Safari, which reports Enter after a Korean composition has ended.
    if (e.key === "Enter" && !e.shiftKey && !e.ctrlKey && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); send(false); }
  });

  // Phone mode follows the top window; the chat frame itself is narrow on a desktop too.
  function phoneMode(){
    if (cfg.interview) return;
    try { document.documentElement.classList.toggle("mdv-phone", window.top.innerWidth <= 760); } catch (e) {}
  }
  phoneMode();
  window.addEventListener("resize", phoneMode);
  // A path link opens in the document frame beside the chat; with Cmd, Ctrl or Shift, in a new window
  // that has the same layout and the same chat.
  document.addEventListener("click", function(e){
    var a = e.target.closest ? e.target.closest("a.path-link") : null;
    if (!a || window.parent === window || e.button !== 0 || e.altKey) return;
    e.preventDefault();
    window.parent.postMessage({ mdview: "open", href: a.getAttribute("href"),
                                newWindow: e.metaKey || e.ctrlKey || e.shiftKey }, location.origin);
  });

  // Phone: only the input shows until it is in use, also while a reply runs. Send, the menus and Stop
  // appear with the cursor in the input or a draft. The delay lets a tap on them land first.
  var composerEl = $("composer"), compactTimer = null;
  function compact(){
    if (!composerEl) return;
    var using = composerEl.contains(document.activeElement) || input.value.trim()
      || (typeof attachments !== "undefined" && attachments && attachments.length);
    keepEnd(function(){
      composerEl.classList.toggle("compact", !using);
    });
  }
  composerEl.addEventListener("focusin", function(){ clearTimeout(compactTimer); compact(); });
  composerEl.addEventListener("focusout", function(){ clearTimeout(compactTimer); compactTimer = setTimeout(compact, 300); });
  input.addEventListener("input", compact);
  compact();

  function showTrashNotice(){
    if (cfg.trashed) return;
    cfg.trashed = true;
    input.disabled = sendBtn.disabled = true;
    composer.classList.add("read-only");
    const note = el("div", "restore-note", ui("To continue this chat, restore it from "));
    const link = el("a", "", ui("Trash"));
    link.href = "/__mdview/chats?trash=1&dir=" + encodeURIComponent(cfg.dir);
    note.append(link, ".");
    composer.appendChild(note);
  }

  // ---------- first load ----------
  fetch(cfg.load + "?sid=" + cfg.sid + "&limit=" + cfg.limit + "&dir=" + encodeURIComponent(cfg.dir), { cache: "no-store" })
  .then(function(r){ return r.json(); })
  .then(function(j){
    if (j.trashed) showTrashNotice();
    if (!j.ok) { titleEl.textContent = ui("Could not load this chat."); status(j.error === "unreachable" ? ui("Could not reach the server.") : ""); return; }
    if (j.folder) window.parent.postMessage({ mdview: "chat-folder", folder: j.folder }, location.origin);
    titleEl.textContent = provider + " · " + (j.title || (j.new ? ui("New chat") : ui("Untitled")));
    if (cfg.interview) {
      titleEl.textContent = "";
      input.placeholder = ui("Reply to your assistant…");
      if (!j.trashed && !j.archived && cfg.connected) {
        if (j.new && !j.live && !j.items.length) {
          banner.append(mdviewInterview(cfg.starter, el, () => send(false, "interview")));
        } else sendBtn.disabled = input.disabled = false;
      }
    } else if (j.new && cfg.starter && !input.value) {
      titleEl.textContent = provider + ui(" · Research setup");
      input.value = cfg.starter;
      compact();
    }
    if (j.omitted) {
      interviewPrompt = false;
      var more = el("button", "", ui("Show {0} earlier messages", j.omitted));
      more.addEventListener("click", function(){
        var q = new URLSearchParams(location.search);
        q.set("limit", String(cfg.limit * 2));
        location.replace("?" + q.toString());
      });
      log.appendChild(more);
    }
    if (j.recent) banner.appendChild(el("div", "banner", ui("This chat changed in the last 2 minutes. If it is open in a terminal, close it before sending.")));
    replaying = true;
    // the meter before any event: the count the last turn ended on
    if (j.meter) setMeter(j.meter);
    if (j.model) { setModelLook(j.model, j.behind); nameModel(j.model); }
    j.items.forEach(apply);
    replaying = false;
    if (cfg.codex && Object.keys(cards).length) {
      if (!j.live) Object.keys(cards).forEach(id => {
        if (!cards[id].asyncQuestion) closePerm({id, behavior:"cancelled"});
      });
      if (Object.keys(cards).length) cardStatus();
      if (isLooking()) Object.keys(cards).forEach(markSeen);
    }
    toEnd();
    if (cfg.trashed) {
      log.querySelectorAll(".perm button, .perm input, .perm textarea, .pendingrow button, .plan-actions button")
        .forEach(control => control.disabled = true);
      return;
    }
    if (j.recap) banner.appendChild(el("div", "banner", ui("Your next reply will include recent text from this design so Claude can continue.")));
    if (j.archived) {
      banner.appendChild(el("div", "banner", j.legacy ? ui("This older chat is read-only. Use + to start a new chat with separate Codex history.") : ui("Saved conversation. The original CLI session is unavailable. Start a new chat to continue.")));
      input.disabled = sendBtn.disabled = true;
      cfg.trashed = true;
      return;
    }
    if (!cfg.connected) {
      banner.appendChild(el("div", "banner", ui("Trust this workspace and connect {0} in Settings to send messages.", provider)));
      sendBtn.disabled = true;
      input.disabled = true;
    }
    if (j.live) follow(j.offset);
    if (!input.disabled && !finding()) input.focus();
  })
  .catch(function(){ titleEl.textContent = ui("Could not load this chat."); });
})();
