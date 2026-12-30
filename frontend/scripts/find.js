(() => {
  // Only search the rendered pane. A chat draft or a file name in the sidebar is never a hit.
  const root = document.querySelector("main > #chat-log, main > #md, main > .chatpane .chatlist, main > pre.source");
  const split = document.getElementById("split");
  if (!root && !split) return;

  let bar, field, count, previous, observer, timer, matches = [], index = 0;
  const highlights = typeof window.Highlight === "function" ? window.CSS?.highlights : null;
  let scanTimer, scanning = false, dirty = false, pendingStep = 0;
  const batch = 64;
  let painted = -1;
  function clear() {
    painted = -1;
    highlights?.delete("mdv-match");
    highlights?.delete("mdv-current");
    if (!highlights && matches.length) getSelection().removeAllRanges();
  }
  function close() {
    clearTimeout(timer); timer = null;
    clearTimeout(scanTimer);
    scanning = dirty = false;
    pendingStep = 0;
    observer.disconnect();
    clear();
    matches = [];
    bar.hidden = true;
    previous?.focus({preventScroll:true});
  }
  // Keep plain offsets for all hits. Live DOM ranges are expensive during chat updates.
  function rangeAt(i) {
    const [start, a, end, b] = matches[i];
    const range = document.createRange();
    range.setStart(start, a);
    range.setEnd(end, b);
    return range;
  }
  function show(move) {
    count.textContent = field.value ? (matches.length ? (index+1)+" / "+matches.length : "0 / 0") : "";
    if (!matches.length) return;
    const start = Math.floor(index / batch) * batch;
    const limit = Math.min(matches.length, start + batch);
    for (let i = start; i < limit; i++) {
      const [a, x, b, y] = matches[i];
      if (!a.isConnected || !b.isConnected || x > a.length || y > b.length) {
        refresh();
        return;
      }
    }
    const range = rangeAt(index);
    if (highlights) {
      if (painted !== start) {
        const all = new Highlight();
        for (let i = start; i < limit; i++) all.add(rangeAt(i));
        highlights.set("mdv-match", all);
        painted = start;
      }
      highlights.set("mdv-current", new Highlight(range));
    } else {
      const selection = getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
    }
    if (!move) return;
    const node = range.startContainer.parentElement;
    for (let p = node; p; p = p.parentElement) if (p.tagName === "DETAILS") p.open = true;
    // A long code block can contain many matches. Scroll to the actual line.
    for (let p = node; p && p !== root.parentElement; p = p.parentElement) {
      const box = p.getBoundingClientRect(), hit = range.getBoundingClientRect();
      if (p.scrollWidth > p.clientWidth && (hit.left < box.left || hit.right > box.right))
        p.scrollLeft += hit.left - box.left - 16;
      if (p.scrollHeight > p.clientHeight && (hit.top < box.top || hit.bottom > box.bottom))
        p.scrollTop += hit.top - box.top - box.height/2;
    }
    const bottom = document.getElementById("composer")?.getBoundingClientRect().top ?? innerHeight;
    window.scrollBy(0, range.getBoundingClientRect().top - Math.max(70, Math.min(innerHeight,bottom)/2));
  }
  function* scan(query, results) {
    let work = 0;
    const pattern = new RegExp(query.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "giu");
    // Join inline Markdown runs while keeping separate messages and paragraphs apart.
    let text = "", runs = [];
    function* flush() {
      if (!text) return;
      let i = 0;
      for (const hit of text.matchAll(pattern)) {
        const end = hit.index + hit[0].length;
        while (runs[i].end <= hit.index) i++;
        const first = runs[i];
        while (runs[i].end < end) i++;
        results.push([first.node, hit.index-first.start, runs[i].node, end-runs[i].start]);
        if (++work % 256 === 0) yield;
      }
      text = "";
      runs = [];
    }
    function* visit(node) {
      if (++work % 256 === 0) yield;
      if (node.nodeType === Node.TEXT_NODE) {
        const start = text.length;
        text += node.data;
        runs.push({node,start,end:text.length});
        return;
      }
      if (node.nodeType !== Node.ELEMENT_NODE || node.matches("script,style,[hidden],.katex-mathml,textarea,select,.chat-row.editing")) return;
      const block = node.matches("div,p,li,pre,br,td,th,h1,h2,h3,h4,h5,h6,summary,details,blockquote,button");
      if (block) yield* flush();
      for (const child of node.childNodes) yield* visit(child);
      if (block) yield* flush();
    }
    yield* visit(root);
    yield* flush();
  }
  function refresh() {
    if (!field.value || bar.hidden) return;
    if (scanning) dirty = true;
    else if (!timer) timer = setTimeout(() => search(false), 500);
  }
  function search(reset) {
    clearTimeout(timer); timer = null;
    clearTimeout(scanTimer);
    dirty = false;
    const query = field.value;
    const first = reset || !matches.length;
    if (reset) {
      clear();
      matches = [];
      pendingStep = 0;
      count.textContent = query ? "…" : "";
    }
    scanning = !!query;
    if (!query) return;
    const results = [], iterator = scan(query, results);
    function run() {
      const deadline = performance.now() + 6;
      while (!iterator.next().done) {
        if (performance.now() >= deadline) {
          scanTimer = setTimeout(run, 0);
          return;
        }
      }
      scanning = false;
      clear();
      matches = results;
      index = first ? 0 : Math.min(index, matches.length-1);
      if (matches.length) index = ((index + pendingStep) % matches.length + matches.length) % matches.length;
      const move = first || pendingStep !== 0;
      pendingStep = 0;
      show(move);
      if (dirty) refresh();
    }
    scanTimer = setTimeout(run, reset ? 120 : 0);
  }
  function step(delta) {
    if (scanning && !matches.length) { pendingStep += delta; return; }
    if (!matches.length) return;
    index = (index + delta + matches.length) % matches.length;
    show(true);
  }
  window.mdviewFind = () => {
    if (split) {
      const chat = !split.classList.contains("closed") && (matchMedia("(max-width:760px)").matches
        ? split.classList.contains("m-chat") : document.activeElement?.closest("#split-chat"));
      const frame = document.getElementById(chat ? "chat-frame" : "doc-frame");
      frame.contentDocument?.defaultView?.mdviewFind?.();
      return;
    }
    if (root.hidden || document.documentElement.classList.contains("mdv-files") || document.getElementById("interview-setup")) return;
    if (!bar) {
      bar = document.createElement("div");
      bar.id = "mdv-find";
      bar.role = "search";
      bar.hidden = true;
      field = document.createElement("input");
      field.placeholder = root.id === "chat-log" ? ui("Find in chat") :
        root.classList.contains("chatlist") ? ui("Find in chat list") : ui("Find in document");
      field.setAttribute("aria-label", field.placeholder);
      field.autocomplete = "off";
      field.spellcheck = false;
      field.oninput = e => { if (!e.isComposing) search(true); };
      field.oncompositionend = () => search(true);
      count = document.createElement("span");
      count.setAttribute("role", "status");
      bar.append(field, count);
      function button(mark, label, title, action) {
        const item = document.createElement("button");
        item.textContent = mark;
        item.setAttribute("aria-label", label);
        item.title = title;
        item.onmousedown = e => e.preventDefault(); // Enter keeps moving after a click.
        item.onclick = action;
        bar.append(item);
      }
      button("↑", ui("Previous match"), ui("Previous (Shift+Enter)"), () => step(-1));
      button("↓", ui("Next match"), ui("Next (Enter)"), () => step(1));
      button("×", ui("Close search"), ui("Close (Esc)"), close);
      bar.addEventListener("paste", e => e.stopPropagation());
      document.body.appendChild(bar);
      observer = new MutationObserver(refresh);
    }
    if (bar.hidden) {
      previous = document.activeElement;
      bar.hidden = false;
      observer.observe(root,{subtree:true,childList:true,characterData:true,attributeFilter:["hidden"]});
      search(true);
    }
    field.focus({preventScroll:true});
    field.select();
  };
  if (root?.matches("pre.source")) {
    document.getElementById("toggle-preview")?.addEventListener("click", () => {
      if (bar && !bar.hidden) close();
    });
  }
  document.addEventListener("keydown", e => {
    if ((e.metaKey || e.ctrlKey) && !e.altKey && !e.shiftKey && (e.code === "KeyF" || e.key.toLowerCase() === "f")) {
      e.preventDefault();
      window.mdviewFind();
      return;
    }
    if (!bar || bar.hidden) return;
    // A search keystroke must never send a draft, stop a run or reject an approval card.
    if (bar.contains(e.target)) e.stopImmediatePropagation();
    if (e.isComposing || e.keyCode === 229) return;
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopImmediatePropagation();
      close();
    } else if (e.target === field && e.key === "Enter" && !e.metaKey && !e.ctrlKey && !e.altKey) {
      e.preventDefault();
      step(e.shiftKey ? -1 : 1);
    }
  }, true);
})();
