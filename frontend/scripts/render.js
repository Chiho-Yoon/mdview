function mdviewMath(src, display) {
  // output "html": without the hidden MathML copy. That copy is positioned outside the scrolling box of
  // a wide formula, and on iOS Safari it made the whole page wider than the window (measured 2026-12-12).
  return katex.renderToString(src, { displayMode: display, throwOnError: false, strict: false, output: "html" });
}
function mdviewMathExtensions(chat) {
  // Chat replies also use \(..\) and \[..\]. In documents, \[ is an ordinary escaped bracket.
  var blockStart = chat ? /(^|\n) {0,3}(\$\$|```math|\\\[)/ : /(^|\n) {0,3}(\$\$|```math)/;
  var inlineStart = chat ? /\$|\\\(|\\\[/ : /\$/;
  return [
    { name: "mathBlock", level: "block",
      start: function (s) { var m = s.match(blockStart); return m ? m.index + m[1].length : undefined; },
      tokenizer: function (s) {
        var m = /^ {0,3}```math[ \t]*\n([\s\S]*?)\n {0,3}```[ \t]*(?:\n+|$)/.exec(s)
             || /^ {0,3}\$\$([\s\S]+?)\$\$[ \t]*(?:\n+|$)/.exec(s)
             || (chat ? /^ {0,3}\\\[([\s\S]+?)\\\][ \t]*(?:\n+|$)/.exec(s) : null);
        if (m) return { type: "mathBlock", raw: m[0], text: m[1].trim() };
      },
      renderer: function (t) { return mdviewMath(t.text, true) + "\n"; } },
    { name: "mathInline", level: "inline",
      start: function (s) { var i = s.search(inlineStart); return i < 0 ? undefined : i; },
      tokenizer: function (s) {
        var m;
        if (chat) {
          m = /^\\\(([\s\S]+?)\\\)/.exec(s);
          if (m) return { type: "mathInline", raw: m[0], text: m[1], display: false };
          m = /^\\\[([\s\S]+?)\\\]/.exec(s);
          if (m) return { type: "mathInline", raw: m[0], text: m[1].trim(), display: true };
        }
        m = /^\$`([^`\n]+?)`\$/.exec(s);
        if (m) return { type: "mathInline", raw: m[0], text: m[1], display: false };
        m = /^\$\$([^$]+?)\$\$/.exec(s);
        if (m) return { type: "mathInline", raw: m[0], text: m[1].trim(), display: true };
        m = /^\$(?![\s$])((?:\\.|[^$\\\n])+?)\$(?!\d)/.exec(s);
        if (chat && m && /[\/:]$/.test(m[1])) return;  // $WORK/$SCRATCH is two shell variables
        if (m && !/\s$/.test(m[1])) return { type: "mathInline", raw: m[0], text: m[1], display: false };
      },
      renderer: function (t) { return mdviewMath(t.text, t.display); } }
  ];
}
// A table cell holding only a short piece of plain text (a status, a date, a number) stays on one
// line. Otherwise a long neighbouring column squeezes it until it wraps after every character.
function mdviewShortCells(html) {
  return html.replace(/<(td|th)((?:\s[^>]*)?)>([^<]{1,16})<\/\1>/g, '<$1$2 class="nw">$3</$1>');
}
function mdviewRender(source) {
  marked.use({ gfm: true, extensions: mdviewMathExtensions(false) });
  const clean = DOMPurify.sanitize(marked.parse(source), {
    USE_PROFILES:{html:true,svg:true},
    FORBID_TAGS:["style","form","input","button","textarea","select","iframe","object","embed","foreignObject","animate","set"],
    SANITIZE_NAMED_PROPS:true
  });
  return mdviewShortCells(clean);
}
// Never load images from chat automatically. Local images get a link to the viewer.
// A path quoted in a chat (in backticks or as a link target) opens that file or folder: beside the chat
// when the chat is in the panel (CHAT_JS asks the layout), otherwise, or with Cmd held, in a new window.
// The server resolves it against the repository, the chat's folder and its parents (OPEN_PATH).
// Only inferred paths in code spans need a conservative extension list.
var MDVIEW_PATH_EXT = /\.(md|markdown|png|jpe?g|gif|svg|webp|pdf|py|sh|sbatch|toml|tex|txt|out|err|log|json|csv|dat|html?|css|js|ya?ml)$/i;
function mdviewLinkPath(href) {
  // Marked passes both <a b.html> and a%20b.html. Decode once before openHref encodes the query.
  var p = String(href || "").split(/[?#]/, 1)[0];
  try { p = decodeURIComponent(p); } catch (_) { /* literal percent in a filename */ }
  p = p.trim().replace(/:\d+(:\d+)?$/, "");
  if (!p || /^(?:[a-z][\w+.-]*:|\/\/|[~$])/i.test(p) || /[\\\x00-\x1f]/.test(p)) return null;
  return p;
}
function mdviewPathOf(text) {
  var t = String(text).trim().replace(/[.,;)]+$/, "").replace(/:\d+(:\d+)?$/, "");
  if (!t || /\s/.test(t) || /^[~$]/.test(t) || /:\/\//.test(t) || /[*?<>|"']/.test(t)) return null;
  if (t.indexOf("/") < 0) return null;  // a bare file name is too often not a file of this repository
  if (MDVIEW_PATH_EXT.test(t) || t.charAt(t.length - 1) === "/") return t;
  return null;
}
function mdviewChatRenderer(dir) {
  function esc(t) { return String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); }
  function openHref(p) { return "/__mdview/open?p=" + encodeURIComponent(p) + "&dir=" + encodeURIComponent(dir || ""); }
  function fileLink(href, label) {
    var p = mdviewLinkPath(href);
    if (p === null || dir === undefined) return label;
    return '<a class="path-link" href="' + esc(openHref(p)) + '" target="_blank" rel="noopener">' + label + '</a>';
  }
  var md = new marked.Marked({ gfm: true });
  md.use({ extensions: mdviewMathExtensions(true), renderer: {
    html: function (t) { return esc(t); },
    image: function (href, title, text) {
      return fileLink(href, esc(text || "[image]"));
    },
    codespan: function (code) {
      var p = mdviewPathOf(code.replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'"));
      if (p === null || dir === undefined) return "<code>" + code + "</code>";
      return '<a class="path-link" href="' + esc(openHref(p)) + '" target="_blank" rel="noopener" title="' + esc(ui("Open beside the chat (Cmd+click: new window)")) + '"><code>' + code + "</code></a>";
    },
    link: function (href, title, text) {
      // Marked already rendered code and images in the label. Strip their
      // inferred links so only the explicit destination wins. Raw HTML is escaped.
      text = text.replace(/<a class="path-link" [^>]*>|<\/a>/g, "");
      if (!/^https?:\/\//i.test(href || "")) return fileLink(href, text);
      return '<a href="' + esc(href) + '" target="_blank" rel="noopener noreferrer">' + text + "</a>";
    } } });
  return function (source) { return mdviewShortCells(DOMPurify.sanitize(md.parse(source), {ADD_ATTR:["target","rel"],SANITIZE_NAMED_PROPS:true})); };
}
