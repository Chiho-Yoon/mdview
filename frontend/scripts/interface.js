// A static, bundled dictionary. Never look up document text, file names, chat titles or messages.
const ui = (key, ...args) => {
  const text = Object.hasOwn(globalThis.mdviewStrings, key) ? globalThis.mdviewStrings[key] : key;
  return args.length ? text.replace(/\{(\d+)\}/g, (match, i) => args[i] ?? match) : text;
};

// Run before rendering user content. Only app-owned controls are eligible.
// Explicit option values and data attributes keep API identifiers independent of labels.
function translateControls(root = document) {
  if (document.documentElement.lang !== "ko") return;
  const controls = [
    ".sync button", "#mdview-refresh span", ".up", ".cols button", ".dir .c-type",
    ".note:not(.row)", "#usage-panel header", "#usage-panel header span", ".crumbs .tools a",
    "#save-button", "#save-status", "#cancel-link", "#toggle-preview", "#toggle-preview + small", ".missing h2",
    ".missing .way", ".missing > p", "#m-tabs button", "#split-head button", "#split-list span",
    ".chat-toolbar a", ".chat-filters button", ".chat-filter-select option", ".trash-summary",
    "#empty-trash", ".chat-row button", ".chat-row .badge", "#chat-empty", "#chat-empty a",
    "#chat-empty strong", "#chat-title", "#chat-send", "#chat-stop", "#chat-mode option", "#chat-model option[value=default]"
  ];
  root.querySelectorAll(controls.join(",")).forEach(node => {
    for (const part of node.childNodes) {
      if (part.nodeType !== Node.TEXT_NODE) continue;
      const key = part.data.trim();
      if (key && Object.hasOwn(globalThis.mdviewStrings, key)) part.data = part.data.replace(key, () => ui(key));
    }
  });
  const attrs = "button, iframe, select, option, input, textarea, [role=separator], #mode-panel, #effort-panel, .newchat, .chat-filters, #usage-panel";
  root.querySelectorAll(attrs).forEach(node => {
    for (const name of ["title","aria-label","placeholder"]) {
      const key = node.getAttribute(name);
      if (key && Object.hasOwn(globalThis.mdviewStrings,key)) node.setAttribute(name,ui(key));
    }
  });
}
