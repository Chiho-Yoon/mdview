"""Single-workspace HTTP server. Started with a private pipe by the Mac app."""
import base64
import functools
import hashlib
import html
import json
import math
import mimetypes
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import uuid
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from workspace import store, language
from workspace.language import text as tr
from research.layout import assistant_prompt, builtin
from documents.files import EDIT_EXT, resolve, asset, save

FRONT = Path(__file__).resolve().parents[2] / "frontend"


def script(name):
    return (FRONT / "scripts" / (name + ".js")).read_text()


MD_EXT = {".md", ".markdown"}
HTML_EXT = {".html", ".htm"}
INLINE_RAW = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".pdf"}
MAX_TEXT = 2 * 1024 * 1024
MAX_LIST = 2000
FINDER_PATH = "/__mdview/finder"
PREF_PATH = "/__mdview/preferences"
SAVE_PATH = "/__mdview/save"
CONFLICT_EXIT = 10
SPLIT_PATH = "/__mdview/split"
CHATS_PATH = "/__mdview/chats"
CHAT_PATH = "/__mdview/chat"
CHAT_LOAD = "/__mdview/chat/load"
CHAT_EVENTS = "/__mdview/chat/events"
CHAT_SEND = "/__mdview/chat/send"
CHAT_IMAGE = "/__mdview/chat/image"
CHAT_SEEN = "/__mdview/chat/seen"
OPEN_PATH = "/__mdview/open"  # a path quoted in a chat, resolved to a page of the viewer
CHAT_IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}
CHAT_IMAGE_REF = re.compile(r"^(t:\d+:\d+|f:[0-9a-f]{64}\.(png|jpg|gif|webp))$")
CHAT_SEND_TIMEOUT = 180  # enough for several pasted images over a slow connection
CHAT_TIMEOUT = 60
ALERT_DELAY = 1.5  # seconds; a card answered sooner, or one replayed already answered, makes no alert
CHAT_MAX_BODY = 32 * 1024 * 1024
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
CSS = (FRONT / "styles/viewer.css").read_text()

DOC_SHAPE = "M6 2h8l6 6v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2z"
ICONS = {
    "dir": ("#4a90d9", "M3 6a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"),
    "text": ("#7d8fa3", DOC_SHAPE + "M8 12h8v1.5H8zM8 16h8v1.5H8z"),
    "image": ("#3fa66b", "M4 4h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2zM5 17h14l-4-5-2.5 3-3.5-4.5zM16.5 7.5a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3z"),
    "code": ("#a371f7", "M8.6 6 3 12l5.6 6 1.4-1.4L5.8 12 10 7.4zM15.4 6 14 7.4l4.2 4.6-4.2 4.6 1.4 1.4L21 12z"),
    "pdf": ("#e5534b", DOC_SHAPE),
    "file": ("#8b949e", DOC_SHAPE),
}
ICON_KINDS = {
    "text": {".md", ".markdown", ".txt", ".tex", ".rst", ".log", ".out", ".err", ".csv", ".dat"},
    "image": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"},
    "code": {".py", ".sh", ".sbatch", ".toml", ".json", ".yaml", ".yml", ".js", ".html", ".css", ".c", ".h", ".cpp",
             ".f", ".f90", ".jl", ".m", ".ipynb"},
    "pdf": {".pdf"},
}



def codex_options(controls=None, defaults=None):
    """Only expose display names and IDs from the user's current CLI catalog."""
    home = os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex")
    try:
        with open(os.path.join(home, "models_cache.json"), encoding="utf-8") as f:
            models = json.load(f)["models"]
    except (OSError, ValueError, TypeError, KeyError):
        try:
            raw = subprocess.check_output([store.provider("codex"), "debug", "models", "--bundled"],
                                          stderr=subprocess.DEVNULL, timeout=4)
            models = json.loads(raw)["models"]
        except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError):
            models = []
    settings = {}
    try:
        with open(os.path.join(home, "config.toml"), encoding="utf-8") as f:
            for line in f:
                if line.lstrip().startswith("["):
                    break
                match = re.match(r"""^\s*(model|model_reasoning_effort|service_tier|approvals_reviewer)\s*=\s*["']([^"']+)["']""", line)
                if match:
                    settings[match[1]] = match[2]
    except (OSError, UnicodeError):
        pass

    options = {}
    for item in models if isinstance(models, list) else []:
        if not isinstance(item, dict) or item.get("visibility") != "list":
            continue
        slug = item.get("slug")
        if isinstance(slug, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}", slug):
            match = re.fullmatch(r"gpt-(\d+(?:\.\d+)*)-(astra|sol|terra|luna)", slug)
            label = (f"{match[1]} {match[2].title()}" if match else str(item.get("display_name") or slug))
            options[slug] = html.escape(label)
            if controls is not None:
                levels = [r.get("effort") for r in item.get("supported_reasoning_levels") or []
                          if isinstance(r, dict) and isinstance(r.get("effort"), str)]
                preferred = settings.get("model_reasoning_effort")
                if preferred not in levels:
                    preferred = item.get("default_reasoning_level")
                fast = ("fast" in (item.get("additional_speed_tiers") or []) or
                        any(isinstance(t, dict) and t.get("id") in ("priority", "fast")
                            for t in item.get("service_tiers") or []))
                controls[slug] = dict(levels=levels, effort=preferred, fast=fast,
                                      enabled=fast and settings.get("service_tier") in ("priority", "fast"))
    if not options:
        return ""
    configured = settings.get("model")
    default = configured if configured in options else next(iter(options))
    return "".join(f'<option value="{slug}"{" selected" if slug == default else ""}>{label}</option>'
                   for slug, label in options.items())


def file_icon(name, is_dir):
    kind = "dir" if is_dir else next(
        (k for k, exts in ICON_KINDS.items() if os.path.splitext(name)[1].lower() in exts), "file")
    color, path = ICONS[kind]
    return (f'<svg class="ic" viewBox="0 0 24 24" aria-hidden="true">'
            f'<path fill="{color}" fill-rule="evenodd" d="{path}"/></svg>')


REFRESH_ICON = (
    '<svg aria-hidden="true" class="ic" viewBox="0 0 20 20" fill="none" stroke="currentColor" '
    'stroke-linecap="round" stroke-linejoin="round" stroke-width="2">'
    '<path d="M16.8 8A7 7 0 1 0 16.6 13M16.8 3v5h-5"/></svg>'
)
LIST_ICON = (
    '<svg aria-hidden="true" class="ic" viewBox="0 0 20 20" fill="currentColor">'
    '<path d="M7.5 5H18M7.5 10H18M7.5 15H18" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>'
    '<circle cx="2.8" cy="5" r="1.5"/><circle cx="2.8" cy="10" r="1.5"/><circle cx="2.8" cy="15" r="1.5"/></svg>'
)
END_ICON = (
    '<svg aria-hidden="true" class="ic" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round">'
    '<path d="M4.5 4.5l11 11M15.5 4.5l-11 11"/></svg>'
)


@functools.lru_cache(maxsize=1)
def finder_icon():
    """Render this Mac's Finder icon once, without packaging a copy in MDView."""
    source = "/System/Library/CoreServices/Finder.app/Contents/Resources/Finder.icns"
    try:
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "finder.png"
            subprocess.run(["/usr/bin/sips", "-s", "format", "png", "-Z", "64", source, "--out", str(png)],
                           check=True, timeout=3, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
            data = base64.b64encode(png.read_bytes()).decode("ascii")
            return f'<img class="ic finder" alt="" src="data:image/png;base64,{data}">'
    except (OSError, subprocess.SubprocessError):
        return file_icon("", True)


NAV_HEAD = ('<div class="cols"><button class="nm" data-sort="name">Name<i class="grip"></i></button>'
            '<button class="c-date" data-sort="mtime" data-col="date">Modified</button>'
            '<button class="c-type" data-sort="type" data-col="type">Type</button>'
            '<button class="c-size" data-sort="size" data-col="size">Size</button></div>')


def nav_up(rel):
    if not rel:
        return '<a class="up" role="link" aria-disabled="true">↑ Up</a>'
    parent = os.path.dirname(rel)
    target = url_of(parent) + ("/" if parent else "")
    return f'<a class="up" href="{html.escape(target)}">↑ Up</a>'


def nav_row(name, is_dir, size, mtime, href=None, current=False):
    """One line of the file list. The data attributes are what the page sorts by."""
    ext = "" if is_dir else os.path.splitext(name)[1].lstrip(".").lower()
    when = full = ""
    if mtime:
        stamp = time.localtime(mtime)
        full = time.strftime("%Y-%m-%d %H:%M:%S", stamp)
        when = time.strftime("%m-%d %H:%M" if stamp.tm_year == time.localtime().tm_year else "%Y-%m-%d", stamp)
    known = size is not None and not is_dir
    cells = (f'<span class="nm">{file_icon(name, is_dir)}{html.escape(name)}</span>'
             f'<span class="c-date" title="{full}">{when}</span>'
             f'<span class="c-type">{"Folder" if is_dir else html.escape(ext[:6]) or "file"}</span>'
             f'<span class="c-size">{human_size(size) if known else ""}</span>')
    attrs = (f'data-name="{html.escape(name.lower())}" data-mtime="{mtime or ""}" data-type="{html.escape(ext)}" '
             f'data-size="{size if known else -1}" data-dir="{int(is_dir)}" title="{html.escape(name)}"')
    cls = "row" + (" dir" if is_dir else "") + (" on" if current else "")
    if href is None:
        return f'<div class="{cls} note" {attrs}>{cells}</div>'
    return f'<a class="{cls}" href="{html.escape(href)}" {attrs}>{cells}</a>'


# Runs in the browser (also used by the node test). Math is tokenized before Markdown
# emphasis, so underscores and backslashes inside it stay intact; code spans stay literal.
RENDER_JS = script("render")
INTERFACE_JS = script("interface")


class PageKeys:
    def __init__(self):
        self.token = secrets.token_urlsafe(24)
        self.approval_key = secrets.token_hex(32)


FIND_JS = script("find")
EDITOR_JS = script("editor")



HORSE_FRAMES = json.loads((FRONT / "scripts/horse.json").read_text())

CHAT_LIST_JS = script("chat_list")

CHAT_JS = script("chat").replace("__METER__", script("meter").replace("__HORSE__", json.dumps(HORSE_FRAMES)))
INTERVIEW_JS = script("interview") + "\n" + script("chat").replace("__METER__", """
  function previewCodexLook() {}
  function setModelLook() {}
  function setMeter() {}
""")


NAV_BAR = ('<div id="nav-bar" role="separator" aria-orientation="vertical" tabindex="0" '
           'aria-label="Resize the file list" title="Drag to resize. Click to collapse or expand."></div>')

# The split window outlives document navigation. Keep one poller and the latest
# snapshot there, without retaining references to previous document frames.
USAGE_SOURCE_JS = script("usage_source")

USAGE_PANEL_JS = USAGE_SOURCE_JS + script("usage_panel")


PAGE_JS = script("page")


SPLIT_JS = USAGE_SOURCE_JS + script("split")


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def url_of(rel):
    return "/" + urllib.parse.quote(rel.replace(os.sep, "/"))


def previous_codex_limits(root):
    """One-time fallback for runs predating the workspace-wide snapshot."""
    runs = os.path.join(store.state(), "runs")
    files = []
    try:
        for name in os.listdir(runs):
            if not name.startswith("c0de0001-"):
                continue
            path = os.path.join(runs, name, "events.jsonl")
            if os.path.isfile(path):
                files.append((os.path.getmtime(path), path))
    except OSError:
        return {}
    for _, path in sorted(files, reverse=True)[:8]:
        try:
            with open(path, "rb") as stream:
                stream.seek(max(0, os.fstat(stream.fileno()).st_size - 262144))
                for line in reversed(stream.read().splitlines()):
                    if b'"limits"' in line and len(line) < 4096:
                        try:
                            event = json.loads(line)
                        except ValueError:
                            continue
                        if isinstance(event, dict) and event.get("k") == "limits":
                            return event
        except OSError:
            continue
    return {}


def claude_usage_snapshot(text, now):
    """Parse only the shared session and Fable week from Claude Code /usage."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    record = {"at": now, "w": {}}
    for line in text.splitlines():
        match = re.match(r"^(Current session|Current week \(Fable\)):\s*(\d+(?:\.\d+)?)% used\b", line)
        if not match or not 0 <= float(match[2]) <= 100:
            continue
        key, field = ("five_hour", "f") if match[1] == "Current session" else ("seven_day", "r")
        record["w"][key] = float(match[2]) / 100
        reset = re.search(r"resets (\w{3} \d{1,2}) at (\d{1,2}(?::\d{2})?[ap]m) \(([^)]+)\)", line)
        if reset:
            try:
                zone = ZoneInfo(reset[3])
                year = datetime.fromtimestamp(now, zone).year
                fmt = "%Y %b %d at %I:%M%p" if ":" in reset[2] else "%Y %b %d at %I%p"
                for y in (year, year + 1):
                    stamp = datetime.strptime(f"{y} {reset[1]} at {reset[2]}", fmt).replace(tzinfo=zone).timestamp()
                    if now < stamp <= now + 8 * 86400:
                        record[field] = stamp
                        break
            except (KeyError, ValueError):
                pass
    return record


def query_claude_usage():
    # Never persist the CLI report: it may include unrelated project and session names.
    try:
        with tempfile.TemporaryDirectory() as cwd:
            raw = subprocess.check_output(
                [store.provider("claude"), "-p", "--model", "fable", "--no-session-persistence", "--tools", "",
                 "--strict-mcp-config", "--setting-sources", "user", "--output-format", "json", "/usage"],
                cwd=cwd, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=12)
        reply = json.loads(raw)
        if isinstance(reply, dict) and not reply.get("is_error") and isinstance(reply.get("result"), str):
            return claude_usage_snapshot(reply["result"], time.time())
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return {}


def remaining_usage(root, startup=None):
    def load(name):
        try:
            with open(os.path.join(store.state(), name), encoding="utf-8") as stream:
                data = json.load(stream)
                return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    now = time.time()
    result = {"codex": {}, "claude": {}}
    settings = store.settings()
    codex = load("codex-limits.json") or previous_codex_limits(root)
    claude = load("limits.json")
    for provider, records in (("codex", [codex]), ("claude", [startup, *claude.values()])):
        for window, field, prefix in (("7d", "r", "seven_day"), ("5h", "f", "five_hour")):
            candidates = []
            # Session usage is shared. Other models' weekly quotas are unrelated.
            samples = records
            if provider == "claude" and field == "r":
                samples = [startup, *(v for k, v in claude.items() if re.match(r"^(claude-)?fable(-|$)", k))]
            for record in samples:
                if not isinstance(record, dict) or not isinstance(record.get("w"), dict):
                    continue
                used = [v for k, v in record["w"].items()
                        if (k == prefix or (field == "r" and k.startswith("seven_day_")))
                        and type(v) in (int, float) and 0 <= v <= 1]
                at, reset = record.get("at", 0), record.get(field)
                if used and type(at) in (float, int) and settings.get(provider + "ChangedAt", 0) <= at < now + 60:
                    candidates.append((at, max(used), reset))
            if not candidates:
                continue
            at, used, reset = max(candidates, key=lambda row: row[0])
            if reset is not None:
                if type(reset) not in (int, float) or not now < reset < 1e11:
                    continue
            elif now - at > (7 * 86400 if field == "r" else 18000):
                continue
            result[provider][window] = dict(left=round(100 * (1 - used), 2), reset=reset, at=at)
    return result


class Handler(BaseHTTPRequestHandler):
    startup_usage = None
    usage_ready = None

    @classmethod
    def refresh_startup_usage(cls):
        try:
            cls.startup_usage = query_claude_usage()
        finally:
            cls.usage_ready.set()

    root = "."
    sync = None
    save_cmd = None
    save_lock = threading.Lock()
    chat_cmd = None
    live = False  # FOLDER holds the originals (the viewer runs where the files are): no sync, direct saves
    access_key = None
    port = 8765
    native_alerts = False
    alert_lock = threading.Lock()
    alert_timers = {}
    alerted = set()
    fetch_lock = threading.Lock()
    server_version = "mdview"
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    # ---------- path checks ----------
    def resolve(self, url_path):
        return resolve(self.root, url_path)


    def gate(self):
        for part in self.headers.get("Cookie", "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == "mdview_key" and self.access_key and secrets.compare_digest(value.encode(), self.access_key.encode()):
                try:
                    if store.workspace(os.environ["MDVIEW_WORKSPACE"])["root"] == self.root:
                        return False
                except (KeyError, ValueError, OSError):
                    pass
        self.send_bytes(b"Reopen this workspace in MDView.", "text/plain", 403)
        return True

    def host_allowed(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.port}"

    # ---------- responses ----------
    def send_bytes(self, body, ctype, code=200, csp=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-cache")
        if csp:
            self.send_header("Content-Security-Policy", csp)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def storage(self, nonce, chat_sid=""):
        prefs = store.read(store.state() / "preferences.json", {})
        visible = {key: value for key, value in prefs.items() if store.chat_preference_owner(key) in ("", chat_sid)}
        saved = json.dumps(visible).replace("<", r"\u003c")
        code = script("preferences").replace("__TOKEN__", json.dumps(self.sync.token)).replace("__SAVED__", saved)
        messages = json.dumps(language.catalog(language.current()), ensure_ascii=False).replace("<", r"\u003c")
        return (f'<script nonce="{nonce}">window.mdviewStrings={messages};\n'
                f'{INTERFACE_JS}\n{code}</script>')

    def send_page(self, title, nav, crumbs, content, script="", plain_script="", embed=False, code=200, chat_sid=""):
        nonce = secrets.token_urlsafe(16)
        csp = ("default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline' 'self'; "
               f"font-src 'self' data:; script-src 'nonce-{nonce}'; "
               "frame-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
        libs = ""
        if script:
            libs = (
                '<link rel="stylesheet" href="/__mdview/assets/katex.min.css">'
                f'<script nonce="{nonce}" src="/__mdview/assets/katex.min.js"></script>'
                f'<script nonce="{nonce}" src="/__mdview/assets/marked.min.js"></script>'
                f'<script nonce="{nonce}" src="/__mdview/assets/purify.min.js"></script>'
                f'<script nonce="{nonce}">{RENDER_JS}</script>'
                f'<script nonce="{nonce}">{script}</script>'
            )
        if plain_script:
            libs += f'<script nonce="{nonce}">{plain_script}</script>'
        if not embed:
            hint = "Refresh file list" if 'id="editor"' in content else "Refresh document and file list"
            finder = ""
            if self.local_mac():
                finder = (f'<button id="mdview-finder" data-token="{self.sync.token}" '
                          f'title="Show this folder in Finder">{finder_icon()}Open in Finder</button>')
            nav = (f'<div class="sync"><button id="mdview-refresh" title="{hint}" aria-label="Refresh">'
                   f'{REFRESH_ICON}<span>Refresh</span></button>{finder}</div>' + nav)
        nav_class = ""
        if not embed and self.live and self.chat_cmd and self.sync:
            nav_class = ' class="has-usage"'
            # Draw cached bars before waiting for Markdown and math libraries.
            libs = f'<script nonce="{nonce}">{USAGE_PANEL_JS}</script>' + libs
            nav += (f'<section id="usage-panel" data-token="{self.sync.token}" aria-label="Remaining Quota">'
                    '<header>Remaining Quota<span>Resets in</span></header>'
                    '<button data-provider="codex">Codex<small>7d</small><i><em></em></i><b>—</b><time>—</time></button>'
                    '<div data-provider="claude" data-period="7d">Fable<small>7d</small><i><em></em></i><b>—</b><time>—</time></div>'
                    '<div data-provider="claude" data-period="5h">Claude<small>5h</small><i><em></em></i><b>—</b><time>—</time></div></section>')
        early = ""
        if not embed:
            early = f'<script nonce="{nonce}">{self.early_script()}</script>'
            libs += f'<script nonce="{nonce}">{PAGE_JS}</script>'
        if any(marker in content for marker in ('<article id="md">', '<article id="chat-log">', '<article class="chatpane">', '<pre class="source">')):
            libs += f'<script nonce="{nonce}">{FIND_JS}</script>'
        inner = f'<main><div class="crumbs">{crumbs}</div>{content}</main>'
        page = (
            f'<!doctype html><html lang="{language.current()}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{html.escape(title)}</title><style>{CSS}</style>{self.storage(nonce, chat_sid)}{early}</head>"
            + (f'<body class="embed">{inner}' if embed else f'<body><div class="wrap"><nav{nav_class}>{nav}</nav>{NAV_BAR}{inner}</div>')
            + f'<script nonce="{nonce}">translateControls()</script>{libs}</body></html>'
        )
        self.send_bytes(page.encode(), "text/html; charset=utf-8", code=code, csp=csp)

    def early_script(self):
        """Runs before the first paint: the saved list width, and moving into the chat layout."""
        script = ("try{var w=parseFloat(localStorage.getItem('mdview-nav-width'));"
                  "if(w>0){document.documentElement.style.setProperty('--nav-width',w+'px');}}catch(e){}"
                  "if(window.top!==window){document.documentElement.classList.add('mdv-split');}"
                  "try{if(window.top.innerWidth<=760){document.documentElement.classList.add('mdv-phone');}}catch(e){}"
                  "try{if(localStorage.getItem('mdview-nav-collapsed')){document.documentElement.classList.add('mdv-nav-collapsed');}}catch(e){}"
                  "try{var c=parseFloat(localStorage.getItem('mdview-name-width'));"
                  "if(c>0){document.documentElement.style.setProperty('--c-name',c+'px');}}catch(e){}"
                  # Which columns show, in the chosen order: a column that would be cut by more than a
                  # third is left out, with every column after it. PAGE_JS calls this again on each change.
                  "window.mdviewOrder=['date','type','size'];"
                  "try{var o=(localStorage.getItem('mdview-col-order')||'').split(',');"
                  "if(o.slice().sort().join()==='date,size,type'){window.mdviewOrder=o;}}catch(e){}"
                  "window.mdviewFit=function(a,m){var W={date:84,type:46,size:62},o=window.mdviewOrder,"
                  "e=document.documentElement,r=a-36-(m||190),x=0,g=m?m+'px':'minmax(0,1fr)',ok=true;"
                  "for(var i=0;i<o.length;i++){var k=o[i],v=W[k];"
                  "if(ok&&r-x>=10+v*2/3){x+=10+v;g+=' '+v+'px';e.classList.add('mdv-'+k);}"
                  "else{ok=false;e.classList.remove('mdv-'+k);}"
                  "e.style.setProperty('--o-'+k,i+1);}"
                  "e.style.setProperty('--mdv-grid',g);};"
                  "window.mdviewFit(w>0?w:280,c>0?c:0);")
        if self.chat_cmd and self.sync:
            # Inside the layout, opening the chat panel does not reload the document.
            script += ("if(window.top===window&&!location.search){location.replace("
                       + json.dumps(SPLIT_PATH + "?closed=1&doc=") + "+encodeURIComponent(location.pathname));}")
        return script

    def not_found(self):
        self.send_bytes(b"Not found\n", "text/plain; charset=utf-8", 404)

    def missing(self, url_path, query=""):
        """A page for a link that leads nowhere: it names the path and offers ways out. Only a page that
        the browser navigates to gets it; an image or a raw file that is missing stays a plain 404."""
        if "raw" in urllib.parse.parse_qs(query) or "text/html" not in self.headers.get("Accept", ""):
            return self.not_found()
        shown = urllib.parse.unquote(url_path)
        # The nearest folder above the path that does exist: its file list goes on the left.
        near_full, near_rel = self.root, ""
        parts = [p for p in shown.split("/") if p]
        for i in range(len(parts) - 1, 0, -1):
            found = self.resolve("/" + "/".join(parts[:i]))
            if found and os.path.isdir(found[0]):
                near_full, near_rel = found
                break
        # No button for the nearest folder: the file list on the left already shows it.
        links = ['<a class="way" id="missing-back" href="/" hidden>‹ Back</a>', '<a class="way" href="/">Go to root</a>']
        body = ('<article class="missing"><h2>This path does not exist</h2>'
                f'<p><code>{html.escape(shown)}</code></p>'
                '<p>The link that led here points to a file or folder that is not there: it may have been '
                'moved, renamed or deleted, or the link was mistyped.</p>'
                f'<p class="ways">{"".join(links)}</p></article>')
        script = ("(function(){var b=document.getElementById('missing-back');"
                  "if(b&&history.length>1){b.hidden=false;"
                  "b.addEventListener('click',function(e){e.preventDefault();history.back();});}})();")
        self.send_page(tr("Not found"), self.nav(near_full), self.crumbs(near_rel) if near_rel else f'<a href="/">{tr("root")}</a>',
                       body, plain_script=script, code=404)

    # ---------- page parts ----------
    def listing(self, directory):
        items = []
        private = store.support()
        with os.scandir(directory) as it:
            for e in it:
                if not e.name.startswith(".") and not e.is_symlink() and Path(e.path) != private:
                    try:
                        is_dir = e.is_dir()
                        info = e.stat()
                    except OSError:
                        continue
                    items.append((not is_dir, e.name.lower(), e.name, is_dir, info.st_size, info.st_mtime))
        rel = os.path.relpath(directory, self.root)
        rel = "" if rel == "." else rel
        items.sort()
        return items

    def nav(self, directory, current="", items=None):
        rel = os.path.relpath(directory, self.root)
        rel = "" if rel == "." else rel
        out = [nav_up(rel)]
        if items is None:
            items = self.listing(directory)
        if items:
            out.append(NAV_HEAD)
        for _, _, name, is_dir, size, mtime in items[:MAX_LIST]:
            href = url_of(os.path.join(rel, name)) + ("/" if is_dir else "")
            out.append(nav_row(name, is_dir, size, mtime, href, name == current))
        if len(items) > MAX_LIST:
            out.append(f'<div class="note">{tr("{0} more",len(items) - MAX_LIST)}</div>')
        if not items:
            out.append('<div class="note">Empty</div>')
        return "".join(out)

    def crumbs(self, rel):
        parts = [p for p in rel.split(os.sep) if p]
        out = [f'<a href="/">{tr("root")}</a>']
        for i, part in enumerate(parts):
            sub = os.sep.join(parts[: i + 1])
            is_last = i == len(parts) - 1
            if is_last:
                out.append(html.escape(part))
            else:
                out.append(f'<a href="{html.escape(url_of(sub))}/">{html.escape(part)}</a>')
        return " / ".join(out)

    def markdown_parts(self, path):
        with open(path, encoding="utf-8", errors="replace") as f:
            source = f.read()
        data = json.dumps(source).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
        script = (
            f"var el=document.getElementById('md');var src={data};"
            "try{el.innerHTML=mdviewRender(src);"
            "el.querySelectorAll('img[src]').forEach(function(img){"
            # Keep inline icons in the text flow and respect explicit alignment.
            "const block=img.closest('p,figure,div');"
            "if(block && el.contains(block) && !block.closest('[align]') && "
            "(block.matches('figure') || !block.textContent.trim())) block.classList.add('mdview-figure');"
            "if(img.closest('picture')) return;"
            "const url=new URL(img.src,location.href);"
            "if(url.origin!==location.origin || !/[.](png|jpe?g|webp)$/i.test(url.pathname)) return;"
            "const picture=document.createElement('picture'), dark=document.createElement('source');"
            "url.searchParams.set('mdview-theme','dark');"
            "dark.media='(prefers-color-scheme: dark)';dark.srcset=url.href;"
            "img.replaceWith(picture);picture.append(dark,img);"
            "});}"
            "catch(e){el.innerHTML='<p class=\"error\"></p>';el.firstChild.textContent=ui('Rendering failed');"
            "var p=document.createElement('pre');p.textContent=src;el.appendChild(p);}"
        )
        return f'<article id="md">{tr("Loading…")}</article>', script

    # ---------- chat ----------
    @classmethod
    def cleanup_trash(cls):
        while True:
            result = cls.chat_rpc({"op": "cleanup"})
            if not result or not result.get("ok"):
                print("Some expired chats could not be deleted.", file=sys.stderr)
            time.sleep(3600)

    @classmethod
    def chat_rpc(cls, request, timeout=CHAT_TIMEOUT):
        """Ask mdview-chat.py on the server. Returns its answer, or None if it could not be reached."""
        try:
            result = subprocess.run(cls.chat_cmd, input=json.dumps(request).encode() + b"\n",
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
            answer = json.loads(result.stdout)
        except (OSError, subprocess.TimeoutExpired, ValueError) as e:
            print(f"{time.strftime('%H:%M:%S')} chat failed: {e}", file=sys.stderr, flush=True)
            return None
        return answer if isinstance(answer, dict) else None

    def chat_send(self, reply):
        self.close_connection = True
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return reply(400, ok=False)
        if not 0 <= length <= CHAT_MAX_BODY:
            return reply(413, ok=False, error="too_large")
        try:
            request = json.loads(self.rfile.read(length))
        except ValueError:
            return reply(400, ok=False)
        if not isinstance(request, dict) or not UUID_RE.match(str(request.get("sid", ""))):
            return reply(400, ok=False)
        request["op"] = "send"
        if request["sid"].startswith("c0de0001-"):
            request["_approval_key"] = self.sync.approval_key
        answer = self.chat_rpc(request, CHAT_SEND_TIMEOUT if request.get("images") else CHAT_TIMEOUT)
        if answer is None:
            return reply(502, ok=False, error="unreachable")
        reply(200, **answer)

    def chat_seen(self, reply):
        """The person is looking at this permission card, so it needs no desktop alert."""
        self.close_connection = True
        try:
            request = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", "")), 4096)))
            key = (str(request["sid"]), request["id"])
        except (ValueError, KeyError, TypeError):
            return reply(400, ok=False)
        with self.alert_lock:
            self.alerted.add(key)
            timer = self.alert_timers.pop(key, None)
            if timer:
                timer.cancel()
        reply(200, ok=True)

    def open_candidates(self, text, base):
        """Repository paths that a path quoted in a chat may mean, most likely first."""
        p = text.replace("\\", "/").strip()
        if p.startswith("/"):
            absolute = Path(p)
            if absolute.is_relative_to(self.root):
                return [absolute.relative_to(self.root).as_posix()]
            # Support links relative to the workspace root. Never silently
            # substitute an unrelated file with a matching basename.
            return [p.lstrip("/")]
        p = p[2:] if p.startswith("./") else p
        folder = base.replace(os.sep, "/").strip("/")
        # For a bare name prefer the chat's own file to e.g. the root README.
        out = [p] if "/" in p else []
        while folder:                                   # the chat's folder and its parents
            out.append(folder + "/" + p)
            folder = folder.rpartition("/")[0]
        if "/" not in p:
            out.append(p)
        return out

    def open_exists(self, rel):
        found = self.resolve(url_of(rel))
        return bool(found and found[1] and os.path.exists(found[0]))

    def open_location(self, text, base):
        """The viewer page of a path quoted in a chat, or None if nothing in the repository matches."""
        candidates = self.open_candidates(text, base)
        target = next((c for c in candidates if self.open_exists(c)), None)
        if target is None:
            return None
        full, rel = self.resolve(url_of(target))
        return url_of(rel) + ("/" if os.path.isdir(full) or text.endswith("/") else "")

    def serve_open(self, query):
        """Redirect a path quoted in a chat to its page, or say that it was not found."""
        text = query.get("p", [""])[0][:1000]
        location = self.open_location(text, query.get("dir", [""])[0])
        if location is None:
            return self.send_page(tr("Not found"), "", "",
                                  f'<article><p>{tr("No file or folder in this workspace matches that path.")} '
                                  f'<code>{html.escape(text)}</code></p></article>')
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def chat_folder(self, query):
        """Return (absolute path, relative path) of the ?dir= folder, or None."""
        found = self.resolve(url_of(query.get("dir", [""])[0]))
        if found is None:
            return None
        rel = found[1]
        while rel and (not os.path.isdir(os.path.join(self.root, rel))):
            rel = os.path.dirname(rel)
        return os.path.join(self.root, rel) if rel else self.root, rel

    def serve_chat(self, path, query):
        if not self.chat_cmd or not self.sync:
            return self.not_found()
        if path == CHAT_LOAD:
            return self.serve_chat_load(query)
        if path == CHAT_EVENTS:
            return self.serve_chat_events(query)
        if path == CHAT_IMAGE:
            return self.serve_chat_image(query)
        folder = self.chat_folder(query)
        if folder is None:
            return self.not_found()
        if path == CHATS_PATH:
            return self.serve_chat_list(*folder, trash=query.get("trash") == ["1"],
                                        welcome=query.get("welcome", [""])[0])
        if path == CHAT_PATH:
            return self.serve_chat_page(*folder, query)
        return self.not_found()

    def chat_button(self, folder, doc):
        """Link that opens this page beside the chat panel of a folder."""
        if not self.chat_cmd:
            return ""
        name = folder.replace(os.sep, "/")
        link = SPLIT_PATH + "?" + urllib.parse.urlencode({"dir": name, "doc": doc})
        return (f'<span class="tools"><a class="chat-open" data-dir="{html.escape(name)}" '
                f'href="{html.escape(link)}" target="_top">Chat</a></span>')

    def folder_of(self, doc):
        """The folder whose chats belong beside this document."""
        found = self.resolve(doc)
        if found is None:
            return ""
        rel = found[1] if os.path.isdir(found[0]) else os.path.dirname(found[1])
        return rel

    def serve_split(self, query):
        """The document on the left and the chat panel on the right, each in its own frame."""
        if not self.chat_cmd or not self.sync:
            return self.not_found()
        requested = urllib.parse.urlsplit(query.get("doc", ["/"])[0])
        doc = requested.path or "/"
        if doc.startswith("//") or doc.startswith("/__mdview") or self.resolve(doc) is None:
            doc = "/"
        if "p" in query:  # a path from a chat, for a new window that shows it beside the same chat
            doc = self.open_location(query["p"][0][:1000], query.get("dir", [""])[0]) or doc
        if "dir" in query:
            folder = self.chat_folder(query)
            if folder is None:
                return self.not_found()
            rel = folder[1]
        else:
            rel = self.folder_of(doc)
        if requested.query == "edit=1" and doc == requested.path:
            doc += "?edit=1"
        chat = urllib.parse.urlsplit(query.get("chat", [""])[0])
        if chat.path in (CHATS_PATH, CHAT_PATH):
            pane = chat.path + "?" + chat.query
        else:
            pane = CHATS_PATH + "?" + urllib.parse.urlencode({"dir": rel})
        buttons = popup = ""
        script = SPLIT_JS
        closed = "closed" in query
        source = "" if closed else f'src="{html.escape(pane)}" '
        nonce = secrets.token_urlsafe(16)
        csp = (f"default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-{nonce}'; frame-src 'self'; connect-src 'self'; "
               "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        page = (
            f'<!doctype html><html lang="{language.current()}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>Chat · {html.escape(rel or 'root')}</title><style>{CSS}</style>{self.storage(nonce)}</head><body class=\"splitpage\">"
            '<nav id="m-tabs"><button data-m="files">Files</button><button data-m="doc">Doc</button>'
            '<button data-m="chat">Chat</button></nav>'
            f'<div class="split{" closed" if closed else ""}" id="split">'
            f'<div id="split-doc"><iframe id="doc-frame" src="{html.escape(doc)}" title="Document"></iframe></div>'
            '<div id="split-bar" role="separator" aria-orientation="vertical" tabindex="0" '
            'aria-label="Resize the chat panel" title="Drag to resize. Click to hide or show the chat."></div>'
            '<div id="split-chat"><div id="split-head">'
            f'<button id="split-folder" hidden>{file_icon("", True)}Go to Folder</button>'
            f'<button id="split-kill" hidden>{END_ICON}End Process</button>'
            '<button id="split-back" hidden title="Back to what the panel showed before">‹ Back</button>'
            '<button id="split-up" hidden title="Chats of the folder above">↑ Up</button>'
            f'{buttons}<button id="split-list">{LIST_ICON}<span>Chat List</span></button></div>'
            f'<iframe id="chat-frame" {source}data-pane="{html.escape(pane)}" title="Chat"></iframe></div></div>'
            f'{popup}<script nonce="{nonce}">translateControls();\n{script}</script>'
            f'<script nonce="{nonce}">{FIND_JS}</script></body></html>'
        )
        self.send_bytes(page.encode(), "text/html; charset=utf-8", csp=csp)

    def chat_href(self, rel, **fields):
        return CHAT_PATH + "?" + urllib.parse.urlencode(dict(fields, dir=rel))

    def project_invitation(self, research, enabled, trusted):
        if not enabled:
            note = tr("The + button opens assistant setup. You can also keep working offline.")
        elif not trusted:
            note = tr("Use + to review folder trust before starting a chat. You can also keep working offline.")
        elif research:
            note = tr("Try the example in the README. Review the requested changes before granting write access.")
        else:
            note = tr("Share your goal and ask which notes would help you pick up the work in a new chat.")
        return ('<aside class="project-invite" aria-labelledby="project-invite-title">'
                f'<strong id="project-invite-title">{tr("Start your first project")}</strong>'
                f'<p>{tr("Click + beside Codex or Claude above. Tell the assistant the project name and what you want to do.")}</p>'
                f'<p>{note}</p></aside>')

    def serve_chat_list(self, full, rel, trash=False, welcome=""):
        directory = rel.replace(os.sep, "/")
        answer = self.chat_rpc({"op": "list", "dir": directory, "trash": trash})
        link = CHATS_PATH + "?" + urllib.parse.urlencode({"dir": directory})
        heading = tr("Trash" if trash else "Chat List")
        head = f'<div id="chat-title">{heading} · {html.escape(rel or tr("root"))}</div>'
        head += '<div class="chat-actions chat-toolbar">'
        if trash:
            head += f'<a href="{html.escape(link)}">‹ Chat List</a>'
        else:
            prefs = store.settings()
            enabled = {p for p in ("codex", "claude") if prefs.get(p + "Enabled")}
            trusted = store.workspace(os.environ["MDVIEW_WORKSPACE"])["trusted"]
            for name in ("Codex", "Claude"):
                provider = name.lower()
                if provider not in enabled:
                    href, label = "mdview://assistants", tr("Set up {0}", name)
                elif not trusted:
                    href, label = f"mdview://trust/{provider}", tr("Review folder trust to chat with {0}", name)
                else:
                    href, label = self.chat_href(rel, new=provider), tr("New {0} chat", name)
                # Native actions must target the top-level navigation delegate. WebKit
                # blocks custom schemes inside frames under frame-src 'self'.
                target = ' target="_top"' if href.startswith("mdview:") else ""
                label = html.escape(label)
                head += (f'<a class="newchat" href="{html.escape(href)}"{target} title="{label}" aria-label="{label}">'
                         f'＋<span class="provider {provider}" aria-hidden="true"></span></a>')
        if answer and answer.get("ok"):
            names = ("All", "Codex", "Claude")
            filters = "".join(f'<button data-filter="{name}">{name}</button>' for name in names)
            options = "".join(f'<option value="{name}">{name}</option>' for name in names)
            head += (f'<div class="chat-filters" role="group" aria-label="Filter chats">{filters}</div>'
                     f'<select class="chat-filter-select" aria-label="Filter chats">{options}</select>')
        if not trash:
            head += f'<a class="trash-link" href="{html.escape(link)}&amp;trash=1">Trash</a>'
        head += '</div>'
        show_guide = not trash and not rel and welcome in ("research", "empty")
        if show_guide:
            readme = any((Path(full) / f).is_file() for f in ("README.md", "readme.md"))
            head += self.project_invitation(welcome == "research" and readme, enabled, trusted)
        if not answer or not answer.get("ok"):
            body = "<p>" + tr("Could not load local chats. Reopen the workspace or check its location in Settings.") + "</p>"
        else:
            if trash:
                head += ('<div class="trash-summary">MDView records expire after 30 days. CLI originals are retained.'
                         '<button id="empty-trash" title="Delete visible chats in Trash">Empty Trash</button></div>')
            rows = []
            for s in answer["sessions"]:
                sid = html.escape(s["id"])
                href = html.escape(self.chat_href(rel, sid=s["id"]))
                when = time.strftime("%Y-%m-%d %H:%M", time.localtime(s["time"]))
                provider = "Codex" if s.get("provider") == "Codex" else "Claude"
                stamp = expiry_html = ""
                if trash:
                    stamp = f' data-stamp="{float(s["stamp"])}"'
                    seconds = s["expires"] - time.time()
                    days = math.ceil(seconds / 86400)
                    expiry = (tr("Deletion paused") if seconds <= 0 else tr("Deletes in less than a day") if seconds < 86400
                              else tr("Deletes in {0} day" if days == 1 else "Deletes in {0} days",days))
                    expiry_html = f'<span class="chat-expiry">· {expiry}</span>'
                info = (f'<span class="provider {provider.lower()}" role="img" aria-label="{provider}" title="{provider}"></span>'
                        f'<span class="chat-name">{html.escape(s["title"])}</span>'
                        f'<div class="meta"><span class="chat-details">{when} · {tr("{0} messages",s["count"])}</span>{expiry_html}</div>')
                if trash:
                    action = ('<div class="trash-buttons"><button data-action="restore">Restore</button>'
                              '<button data-action="purge">Delete</button></div>')
                else:
                    action = ('<button data-action="trash" title="Move to Trash" aria-label="Move chat to Trash">'
                              '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
                              'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
                              '<path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7M14 10v7"/></svg></button>')
                if s["live"]:
                    action = '<span class="badge">Running</span>'
                if not trash:
                    action = ('<button data-action="rename" title="Rename chat" aria-label="Rename chat">'
                              '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
                              'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
                              '<path d="M4 16L17 3a2.8 2.8 0 0 1 4 4L8 20l-5 1zM14 6l4 4"/></svg></button>') + action
                entry = f'<a class="chat-info" href="{href}">{info}</a>'
                rows.append(f'<div class="chat-row" data-provider="{provider}" data-sid="{sid}"{stamp}>{entry}{action}</div>')
            empty = "No matching chats in Trash." if trash else "No matching chats in this folder."
            if show_guide and not rows:
                empty = ""
            elif not rows and not trash:
                if trusted and enabled:
                    empty = "Choose an assistant above to start a conversation in this folder."
                elif enabled:
                    empty = '<a target="_top" href="mdview://trust">Trust this folder</a> to start a conversation here.'
                else:
                    empty = ('<strong>Chat beside your documents</strong><br>'
                             '<a target="_top" href="mdview://assistants">Set up an AI assistant</a> when you’re ready. '
                             'You can read and edit files without an account.')
            body = ('<div id="chat-feedback" class="chat-feedback" role="status"></div>'
                    '<div class="chatlist">' + "".join(rows) + f'</div><p id="chat-empty" hidden>{empty}</p>')
        cfg = json.dumps(dict(send=CHAT_SEND, token=self.sync.token, dir=directory)).replace("<", "\\u003c")
        self.send_page("Chat", "", "", f'<article class="chatpane">{head}{body}</article>',
                       plain_script="const cfg = " + cfg + ";" + CHAT_LIST_JS, embed=True)

    def serve_chat_page(self, full, rel, query):
        if "new" in query or not UUID_RE.match(query.get("sid", [""])[0]):
            self.send_response(302)
            sid = str(uuid.uuid4())
            if query.get("new") == ["codex"]:
                sid = "c0de0001-" + sid[9:]
            self.send_header("Location", self.chat_href(rel, sid=sid))
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        try:
            limit = max(1, int(query.get("limit", ["400"])[0]))
        except ValueError:
            limit = 400
        is_codex = query["sid"][0].startswith("c0de0001-")
        controls = {}
        prefs = store.settings()
        provider = "codex" if is_codex else "claude"
        allowed = store.connected(provider)
        defaults = dict(defaultMode=prefs.get(provider + "Mode", "read-only" if is_codex else "manual"),
                        defaultModel=prefs.get(provider + "Model", ""), connected=allowed,
                        connection=prefs.get(provider + "ChangedAt", 0))
        # The session belongs to this workspace and is created on the native side.
        # The native wizard can resume an unfinished interview only in Plan.
        sid = query["sid"][0]
        if store.pending_design(sid):
            return self.not_found()
        interview = store.is_interview(sid)
        if sid in store.design_ids():
            defaults["design"] = True
        elif query.get("design") == ["1"]:
            return self.not_found()
        if query.get("interview") == ["1"] and not interview:
            return self.not_found()
        if interview:
            defaults.update(interview=True, defaultMode="plan",
                            starter=assistant_prompt(prefs.get("structure", builtin())))
        elif query.get("setup", [""])[0] in ("plan", "chat"):
            defaults["defaultMode"] = "plan" if query["setup"][0] == "plan" else ("read-only" if is_codex else "manual")
            defaults["starter"] = assistant_prompt(prefs.get("structure", builtin()), plan=query["setup"][0] == "plan")
        model_menu = codex_options(controls, defaults) if is_codex and allowed else ""
        spinner = '<span id="chat-spin" hidden>✻</span>'
        if is_codex:
            spinner = '<span id="chat-spin" class="provider codex" hidden aria-hidden="true"></span>'
        config = json.dumps({**defaults, "codex": is_codex, "controls": controls, "sid": query["sid"][0], "dir": rel.replace(os.sep, "/"), "token": self.sync.token,
                             "limit": limit, "load": CHAT_LOAD, "events": CHAT_EVENTS, "image": CHAT_IMAGE, "seen": CHAT_SEEN,
                             "send": CHAT_SEND}).replace("<", "\\u003c")
        claude_models = (
            '<option value="default">Default</option>'
            '<option value="opus">Opus 5.5</option><option value="fable">Fable 5.2</option>'
            '<option value="sonnet">Sonnet 5.5</option><option value="haiku">Haiku 5.5</option>'
        )
        body = (
            '<div id="chat-title">Loading…</div><div id="chat-banner"></div>'
            '<article id="chat-log"></article>'
            f'<div id="composer"><div id="chat-activity"><span id="chat-say">{spinner}<span id="chat-status"></span></span></div><div id="chat-attach"></div><textarea id="chat-input" placeholder="Message (Enter to send, Shift+Enter for a new line, paste or drop files)"></textarea>'
            '<div class="row"><button id="chat-send">Send</button>'
            f'<select id="chat-model" title="Model, applied from the next message">{claude_models}</select>'
            '<select id="chat-mode" title="Permission mode"><option value="manual">Manual</option>'
            '<option value="acceptEdits">Accept edits</option><option value="plan">Plan</option>'
            '<option value="auto">Auto</option></select>'
            '<span id="meter" role="img"><canvas id="meter-horse"></canvas><canvas id="meter-digits"></canvas>'
            '<span id="meter-watch"><canvas id="watch-frames"></canvas></span></span>'
            '<button id="chat-stop" hidden>Stop</button><span id="chat-model-now"></span>'
            '</div></div>'
        )
        if interview:
            models = (model_menu or '<option value="default">Default</option>') if is_codex else claude_models
            body = (
                f'<div id="interview-controls"><span class="provider {provider}" aria-hidden="true"></span>'
                f'<strong>{"OpenAI Codex" if is_codex else "Claude Code"}</strong>'
                '<span class="plan-badge">Plan</span>'
                f'<label for="chat-model">{tr("Model")}</label><select id="chat-model">{models}</select>'
                '<select id="chat-mode" disabled hidden><option value="plan" selected>Plan</option></select>'
                '<span id="chat-model-now"></span></div>'
                '<div id="chat-title" role="status">Loading…</div><div id="chat-banner"></div>'
                '<article id="chat-log"></article>'
                f'<div id="composer"><div id="chat-activity"><span id="chat-say">{spinner}<span id="chat-status"></span></span></div>'
                '<div id="chat-attach"></div><div class="row">'
                '<textarea id="chat-input" disabled placeholder="Message (Enter to send, Shift+Enter for a new line, paste or drop files)"></textarea>'
                '<button id="chat-stop" hidden>Stop</button><button id="chat-send" disabled>Send</button>'
                '</div></div>'
            )
        elif is_codex:
            a, b = body.index('<select id="chat-model"'), body.index('<span id="meter"')
            bolt = ('<svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">'
                    '<path d="M8.6 1.1C9.4.1 11 .7 10.8 2L10 6h3.2c1 0 1.5 1.1.8 1.9l-6.6 7c-.9 1-2.4.3-2.2-1L6 10H2.8c-1 0-1.5-1.1-.8-1.9z"/></svg>')
            body = (body[:a] +
                    '<button type="button" id="effort-btn" title="Select effort" aria-expanded="false" aria-controls="effort-panel">'
                    + bolt + '<span id="effort-model">Codex</span><span id="effort-current"></span></button>'
                    '<div id="effort-panel" role="group" aria-label="Model, effort and speed" hidden>'
                    '<div class="effort-head"><button type="button" id="fast-btn" aria-label="Fast mode" aria-pressed="false" '
                    'title="Fast mode may increase usage">' + bolt + '</button>'
                    '<div><output id="effort-value" for="effort-range"></output><div class="effort-model-menu">'
                    '<span id="effort-choice"></span><select id="chat-model" aria-label="Codex model">' + model_menu + '</select></div></div>'
                    '<button type="button" id="effort-reset" title="Reset effort and Fast for this model" aria-label="Reset effort and Fast">'
                    '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
                    '<path d="M2 2v4h4M2.2 6A6 6 0 1 1 2 9"/></svg></button></div>'
                    '<div class="effort-track" id="effort-track"><div id="effort-stops" aria-hidden="true"></div>'
                    '<input id="effort-range" type="range" aria-label="Reasoning effort" min="0" step="1" value="0"></div></div>'
                    '<button type="button" id="mode-btn" aria-label="Permissions" aria-haspopup="menu" '
                    'aria-controls="mode-panel" aria-expanded="false"></button>'
                    '<div id="mode-panel" role="menu" aria-label="Permissions for the next message" hidden></div>'
                    '<select id="chat-mode" aria-label="Codex permissions" hidden>'
                    '<option value="workspace-write">Workspace write</option>'
                    '<option value="read-only" selected>Read only</option>'
                    '<option value="plan" title="Codex Plan mode · read-only">Plan</option>'
                    '<option value="auto-review" title="Workspace write with automatic approval review">Auto review</option>'
                    '<option value="full-access" title="Runs commands without Codex sandboxing or approval prompts">Full access</option></select>' + body[b:])
        code = INTERVIEW_JS if interview else CHAT_JS
        self.send_page("Chat", "", "", body, code.replace("__CONFIG__", config), embed=True, chat_sid=sid)

    def serve_chat_load(self, query):
        sid = query.get("sid", [""])[0]
        if not UUID_RE.match(sid):
            return self.send_bytes(b'{"ok":false}', "application/json", 400)
        try:
            limit = int(query.get("limit", ["400"])[0])
        except ValueError:
            limit = 400
        answer = self.chat_rpc({"op": "load", "sid": sid, "limit": limit})
        if answer is None:
            return self.send_bytes(b'{"ok":false,"error":"unreachable"}', "application/json", 502)
        # A parent folder lists descendant chats. Only a new chat starts in the list's folder.
        directory = answer.pop("dir", None)
        if directory is None and answer.get("new"):
            directory = query.get("dir", [""])[0]
        if answer.get("ok") and isinstance(directory, str):
            found = self.resolve(url_of("" if directory == "." else directory))
            if found:
                answer["folder"] = url_of(found[1]) + ("/" if found[1] else "")
        self.send_bytes(json.dumps(answer).encode(), "application/json")

    def serve_chat_image(self, query):
        sid, ref = query.get("sid", [""])[0], query.get("ref", [""])[0]
        if not UUID_RE.match(sid) or not CHAT_IMAGE_REF.match(ref):
            return self.send_bytes(b"Bad request\n", "text/plain; charset=utf-8", 400)
        answer = self.chat_rpc({"op": "image", "sid": sid, "ref": ref})
        if not answer or not answer.get("ok") or answer.get("media") not in CHAT_IMAGE_TYPES:
            return self.not_found()
        try:
            data = base64.b64decode(answer["data"], validate=True)
        except (KeyError, TypeError, ValueError):
            return self.not_found()
        self.send_bytes(data, answer["media"], csp="default-src 'none'; sandbox")

    @classmethod
    def watch_for_prompt(cls, sid, line):
        """Plan a desktop alert for a permission card, unless it is answered right away."""
        if b'"perm' not in line:
            return
        try:
            event = json.loads(line).get("e") or {}
        except ValueError:
            return
        cls.schedule_prompt(sid, event)

    @classmethod
    def schedule_prompt(cls, sid, event, generation=None):
        if not isinstance(event, dict) or not isinstance(event.get("id"), (str, int)):
            return
        key = (sid, event["id"])
        with cls.alert_lock:
            if event.get("k") == "perm_done":
                cls.alerted.add(key)
                timer = cls.alert_timers.pop(key, None)
                if timer:
                    timer.cancel()
            elif event.get("k") == "perm" and key not in cls.alerted and key not in cls.alert_timers:
                timer = threading.Timer(ALERT_DELAY, cls.send_alert, (key, event, generation))
                timer.daemon = True
                cls.alert_timers[key] = timer
                timer.start()

    @classmethod
    def scan_prompts(cls, cursors):
        """Follow live runners without relying on a WebKit view or an SSE connection."""
        runs = store.state() / "runs"
        active = set()
        if not runs.is_dir() or runs.is_symlink():
            cursors.clear()
            return
        # A notification would expose the temporary prompt in Notification Center
        # and open a second copy outside the wizard when clicked.
        designs = store.design_ids()
        for folder in runs.iterdir():
            sid = folder.name
            if sid in designs or not UUID_RE.fullmatch(sid) or folder.is_symlink():
                continue
            if sid.startswith("c0de0001-"):
                # Async cards can outlive the runner, including very short turns.
                pending = folder / "questions.json"
                try:
                    if pending.is_file() and not pending.is_symlink():
                        for ident, created in json.loads(pending.read_text()).items():
                            if time.time() - created < 60:
                                cls.schedule_prompt(sid, dict(k="perm", tool="AskUserQuestion",
                                                              id=ident, asyncQuestion=True))
                except (OSError, ValueError, TypeError, AttributeError):
                    pass
            claim, events = folder / "runner.json", folder / "events.jsonl"
            try:
                info = claim.stat()
                if time.time() - info.st_mtime >= 30 or claim.is_symlink() or events.is_symlink() or not events.is_file():
                    continue
                active.add(sid)
                generation, offset = cursors.get(sid, (None, 0))
                size = events.stat().st_size
                if generation != info.st_ino:
                    # Codex appends to the same log across runs, Claude starts a fresh one.
                    offset = json.loads(claim.read_text()).get("event_offset", 0)
                    if not isinstance(offset, int) or not 0 <= offset <= size:
                        offset = 0
                    cursors[sid] = (info.st_ino, offset)
                if offset > size:
                    offset = 0
                if offset == size:
                    continue
                with events.open("rb") as stream:
                    stream.seek(offset)
                    for line in stream:
                        if not line.endswith(b"\n"):
                            break
                        offset += len(line)
                        if not line.startswith(b'{"k": "perm'):
                            continue
                        try:
                            event = json.loads(line)
                        except ValueError:
                            continue
                        if event.get("k") == "perm" and sid.startswith("c0de0001-"):
                            ident = event.get("id")
                            if not isinstance(ident, str) or not re.fullmatch("[0-9a-f]{32}", ident):
                                continue
                            if not (folder / ("approval-" + ident + ".json")).is_file():
                                continue
                        cls.schedule_prompt(sid, event, info.st_ino)
                    cursors[sid] = (info.st_ino, offset)
            except (OSError, ValueError, TypeError):
                continue
        for sid in cursors.keys() - active:
            del cursors[sid]

    @classmethod
    def monitor_prompts(cls):
        cursors = {}
        while True:
            try:
                cls.scan_prompts(cursors)
            except OSError:
                pass
            time.sleep(0.5)

    @classmethod
    def alert_context(cls, sid):
        base = store.state()
        folder = base / "runs" / sid
        def read(path):
            try:
                data = json.loads(path.read_text()) if not path.is_symlink() else {}
                return data if isinstance(data, dict) else {}
            except (ValueError, OSError):
                return {}
        title = read(base / "titles.json").get(sid)
        if sid.startswith("c0de0001-"):
            meta = read(folder / "codex.json")
            title = title or meta.get("title")
            directory = meta.get("dir", "")
        else:
            directory = read(folder / "runner.json").get("dir", "")
            if not title:
                rec = read(base / "index.json").get("sessions", {}).get(sid, {})
                title = rec.get("custom") or rec.get("title") or rec.get("prompt")
            if not title:
                try:
                    with (folder / "events.jsonl").open("rb") as stream:
                        for line in stream:
                            if line.startswith(b'{"k": "turn_start"'):
                                title = json.loads(line).get("t")
                                break
                except (OSError, ValueError):
                    pass
        return " ".join(str(title or "").split())[:65], "" if directory == "." else directory

    @classmethod
    def send_alert(cls, key, event, generation=None):
        with cls.alert_lock:
            if cls.alert_timers.pop(key, None) is None:
                return
            if len(cls.alerted) > 2000:
                cls.alerted.clear()
            cls.alerted.add(key)
        provider = "Codex" if key[0].startswith("c0de0001-") else "Claude"
        title = provider + (" has a question" if event.get("tool") == "AskUserQuestion" else " needs permission")
        details = event.get("input") if isinstance(event.get("input"), dict) else {}
        body = " · ".join(x for x in (event.get("label") or event.get("tool"), details.get("description")
                                      or event.get("desc") or "") if x)[:180]
        body = " ".join(body.split())
        if cls.native_alerts:
            folder = store.state() / "runs" / key[0]
            try:
                if event.get("asyncQuestion"):
                    pending = folder / "questions.json"
                    if pending.is_symlink() or key[1] not in json.loads(pending.read_text()):
                        return
                else:
                    claim = (folder / "runner.json").stat()
                    if claim.st_ino != generation or time.time() - claim.st_mtime >= 30:
                        return
                if provider == "Codex" and not event.get("asyncQuestion"):
                    approval = folder / ("approval-" + key[1] + ".json")
                    if approval.is_symlink() or not json.loads(approval.read_text()).get("challenge"):
                        return
            except (OSError, ValueError):
                return
            name, directory = cls.alert_context(key[0])
            question = event.get("tool") == "AskUserQuestion"
            title = tr("{0} has a question" if question else "{0} needs permission",provider) + " · " + (name or key[0][-8:])
            if question:
                body = tr("Select an option or enter your answer.")
            # Only the app's private stdout pipe carries these records after the startup URL.
            chat = CHAT_PATH + "?" + urllib.parse.urlencode(dict(sid=key[0], dir=directory, notification=1),
                                                             quote_via=urllib.parse.quote)
            with cls.alert_lock:
                print(json.dumps(dict(title=title, body=body, chat=chat)), flush=True)
            return

    def serve_chat_events(self, query):
        """Relay live events to the browser for as long as the page and the Claude run last."""
        sid = query.get("sid", [""])[0]
        try:
            offset = int(query.get("offset", ["0"])[0])
        except ValueError:
            offset = -1
        if not UUID_RE.match(sid) or offset < 0:
            return self.send_bytes(b"Bad request\n", "text/plain; charset=utf-8", 400)
        self.close_connection = True
        try:
            proc = subprocess.Popen(self.chat_cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL)
        except OSError:
            return self.send_bytes(b"Unavailable\n", "text/plain; charset=utf-8", 502)
        try:
            proc.stdin.write(json.dumps({"op": "follow", "sid": sid, "offset": offset}).encode() + b"\n")
            proc.stdin.close()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            for line in proc.stdout:
                if not self.native_alerts:
                    self.watch_for_prompt(sid, line)
                self.wfile.write(b"data: " + line.rstrip(b"\n") + b"\n\n")
                self.wfile.flush()
        except OSError:
            pass  # the browser went away
        finally:
            proc.kill()
            proc.wait()
            proc.stdout.close()
            proc.stdin.close()

    # ---------- routes ----------
    def do_HEAD(self):
        self.do_GET()

    def local_mac(self):
        return (self.live and self.sync
                and self.client_address[0] == "127.0.0.1" and sys.platform == "darwin")

    def do_POST(self):
        def reply(code, **fields):
            self.send_bytes(json.dumps(fields).encode(), "application/json", code)

        route = urllib.parse.urlsplit(self.path).path
        # Several answers below go out before the body is read. The connection is closed after every
        # POST, so that what was not read is never taken for the start of the next request.
        self.close_connection = True
        if self.headers.get("Origin", "http://" + self.headers.get("Host","")) != "http://" + self.headers.get("Host",""):
            return reply(403, ok=False)
        if self.host_allowed() and self.gate():
            return
        if not self.host_allowed() or route not in (SAVE_PATH, CHAT_SEND, CHAT_SEEN, PREF_PATH, FINDER_PATH) or not self.sync:
            return reply(403, ok=False)
        # Another website can send a POST here, but it cannot read this token from our pages.
        token = self.headers.get("X-Mdview-Token", "")
        if not secrets.compare_digest(token.encode(), self.sync.token.encode()):
            return reply(403, ok=False, error="stale_page")  # the page was loaded before a restart
        if route == FINDER_PATH:
            if (not self.local_mac() or self.path != route
                    or self.headers.get("Origin") != "http://" + self.headers["Host"]
                    or self.headers.get_content_type() != "text/plain"):
                return reply(403, ok=False)
            size = self.headers.get("Content-Length", "")
            if not re.fullmatch(r"[0-9]{1,5}", size) or not 0 < int(size) <= 16384:
                return reply(400, ok=False)
            path = self.rfile.read(int(size))
            if not path.startswith(b"/") or not path.isascii():
                return reply(400, ok=False)
            found = self.resolve(path.decode("ascii"))
            if not found or not os.path.exists(found[0]):
                return reply(404, ok=False)
            directory = found[0] if os.path.isdir(found[0]) else os.path.dirname(found[0])
            try:
                subprocess.run(["/usr/bin/open", "-a", "Finder", directory],
                               check=True, timeout=5, stdin=subprocess.DEVNULL)
            except (OSError, subprocess.SubprocessError):
                return reply(500, ok=False)
            return reply(200, ok=True)
        if route == PREF_PATH:
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size < 16384:
                    raise ValueError()
                key, value = json.loads(self.rfile.read(size))
                if not re.fullmatch(r"mdview-[a-zA-Z0-9/.:_-]{1,250}", key) or not (value is None or isinstance(value, str)):
                    raise ValueError()
                with store.locked(store.state()):
                    prefs = store.state() / "preferences.json"
                    options = store.read(prefs, {})
                    if value is None:
                        options.pop(key, None)
                    else:
                        options[key] = value
                    store.write(prefs, options)
                return reply(200, ok=True)
            except (TypeError, ValueError, OSError):
                return reply(400, ok=False)
        if route == CHAT_SEND:
            return self.chat_send(reply)
        if route == CHAT_SEEN:
            return self.chat_seen(reply)
        if not self.save_cmd:
            return reply(403, ok=False)
        self.close_connection = True
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return reply(400, ok=False)
        if not 0 <= length <= 2 * MAX_TEXT:
            return reply(413, ok=False, error="too_large")
        try:
            req = json.loads(self.rfile.read(length))
            rel_url, base, content = req["path"], req["base"], req["content"]
            data = content.encode("utf-8")
        except (ValueError, KeyError, TypeError, AttributeError):
            return reply(400, ok=False)
        found = self.resolve(rel_url)
        if found is None or not os.path.isfile(found[0]) or not self.editable(found[0]):
            return reply(403, ok=False, error="not_editable")
        if len(data) > MAX_TEXT:
            return reply(413, ok=False, error="too_large")
        if not (isinstance(base, str) and len(base) == 64 and all(c in "0123456789abcdef" for c in base)):
            return reply(400, ok=False)
        with self.save_lock:
            code = save(self.root, found[1], base, data)
        if code == CONFLICT_EXIT:
            return reply(409, ok=False, error="conflict")
        if code != 0:
            return reply(502, ok=False, error="save_failed")
        reply(200, ok=True, synced=True)

    def editable(self, full):
        """Editable means a small UTF-8 text file with LF line endings."""
        if not self.save_cmd or os.path.splitext(full)[1].lower() not in EDIT_EXT:
            return False
        if os.path.islink(full) or os.path.getsize(full) > MAX_TEXT:
            return False
        try:
            with open(full, "rb") as f:
                data = f.read()
            data.decode("utf-8")
        except (OSError, UnicodeDecodeError):
            return False
        return b"\r" not in data and b"\0" not in data

    def edit_button(self, full, rel):
        if not self.editable(full):
            return ""
        return f'<span class="tools"><a href="{html.escape(url_of(rel))}?edit=1">Edit</a></span>'

    def serve_editor(self, full, rel):
        with open(full, "rb") as f:
            data = f.read()
        base = hashlib.sha256(data).hexdigest()
        view = html.escape(url_of(rel))
        config = json.dumps({"path": url_of(rel), "base": base, "token": self.sync.token,
                             "save": SAVE_PATH, "view": url_of(rel)}).replace("<", "\\u003c")
        script = EDITOR_JS.replace("__CONFIG__", config)
        body = (
            '<div class="editbar"><span id="save-status" role="status">Save with Cmd+S</span>'
            '<div class="edit-actions"><button id="save-button">Save</button>'
            f'<a href="{view}" id="cancel-link">Cancel</a></div></div>'
            f'<textarea class="editor" id="editor" spellcheck="false">\n{html.escape(data.decode("utf-8"))}</textarea>'
        )
        self.send_page(os.path.basename(full), self.nav(os.path.dirname(full), os.path.basename(full)),
                       self.crumbs(rel), body, plain_script=script)

    def do_GET(self):
        if not self.host_allowed():
            return self.send_bytes(b"Forbidden\n", "text/plain; charset=utf-8", 403)
        if self.gate():
            return
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.path == "/__mdview/usage":
            if not (self.live and self.chat_cmd and self.sync
                    and self.client_address[0] == "127.0.0.1"
                    and secrets.compare_digest(self.headers.get("X-Mdview-Token", "").encode(), self.sync.token.encode())):
                return self.not_found()
            if self.usage_ready is not None:
                self.usage_ready.wait(2)
            info = remaining_usage(self.root, self.startup_usage) if any(store.connected(p) for p in ("codex","claude")) else {}
            for name in ("codex","claude"):
                if not store.connected(name):
                    info[name] = {}
            return self.send_bytes(json.dumps(info).encode(), "application/json")
        if parsed.path.startswith("/__mdview/assets/"):
            vendor = asset(FRONT, parsed.path[len("/__mdview/assets/"):])
            if not vendor:
                return self.not_found()
            return self.send_bytes(*vendor)
        if parsed.path == SPLIT_PATH:
            return self.serve_split(urllib.parse.parse_qs(parsed.query))
        if parsed.path.startswith("/__mdview/chat"):
            return self.serve_chat(parsed.path, urllib.parse.parse_qs(parsed.query))
        if parsed.path == OPEN_PATH:
            return self.serve_open(urllib.parse.parse_qs(parsed.query))
        found = self.resolve(parsed.path)
        if found is None:
            return self.missing(parsed.path, parsed.query)
        full, rel = found
        try:
            if os.path.isdir(full):
                return self.serve_dir(parsed.path, full, rel)
            if os.path.isfile(full):
                query = urllib.parse.parse_qs(parsed.query)
                if "edit" in query and self.editable(full):
                    return self.serve_editor(full, rel)
                raw = "raw" in query
                if query.get("mdview-theme") == ["dark"]:
                    stem, ext = os.path.splitext(full)
                    if ext.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                        variant = stem + ".dark" + ext
                        if not stem.endswith(".dark") and os.path.isfile(variant) and not os.path.islink(variant):
                            full = variant
                        raw = True
                return self.serve_file(full, rel, raw, preview=query.get("mdview-preview") == ["1"])
        except (FileNotFoundError, NotADirectoryError):
            pass
        except PermissionError:
            return self.send_bytes(b"Permission denied\n", "text/plain; charset=utf-8", 403)
        return self.missing(parsed.path, parsed.query)

    def serve_dir(self, url_path, full, rel):
        if not url_path.endswith("/"):
            self.send_response(301)
            self.send_header("Location", url_of(rel) + "/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        readme = next((n for n in ("README.md", "STATUS.md", "README.ko.md") if self.resolve(url_of(os.path.join(rel,n))) and os.path.isfile(os.path.join(full,n))), None)
        items = self.listing(full)
        content, script = ('<article><p>Choose a file on the left or '
                           '<a target="_top" href="mdview://document">create a new document</a>.</p></article>'), ""
        if language.current() == "ko":
            content = '<article><p>왼쪽에서 파일을 선택하거나 <a target="_top" href="mdview://document">새 문서를 만드세요</a>.</p></article>'
        crumbs = self.crumbs(rel)
        if readme and os.path.getsize(os.path.join(full, readme)) <= MAX_TEXT:
            content, script = self.markdown_parts(os.path.join(full, readme))
            crumbs = self.edit_button(os.path.join(full, readme), os.path.join(rel, readme)) + crumbs
        elif not rel and not items:
            content = (
                '<article class="workspace-intro">'
                f'<h2>{tr("Start with one note")}</h2>'
                f'<p>{tr("Write down your goal, a decision and the next step. You can read and edit this note offline.")}</p>'
                f'<a class="start-note" target="_top" href="mdview://document">{tr("Create a document")}</a>'
                f'<h3>{tr("When you start a new chat")}</h3>'
                f'<p>{tr("Tell the assistant which note to read. For example, if you named it Notes.md, try asking this.")}</p>'
                f'<blockquote>{tr("Read Notes.md and suggest the next step. Ask me if anything is unclear.")}</blockquote>'
                f'<p><a target="_top" href="mdview://research">{tr("Explore research templates")}</a></p></article>')
        crumbs = self.chat_button(rel, url_of(rel) + ("/" if rel else "")) + crumbs
        self.send_page(rel or tr("root"), self.nav(full,items=items), crumbs, content, script)

    def serve_file(self, full, rel, raw, preview=False):
        ext = os.path.splitext(full)[1].lower()
        if raw or (ext in INLINE_RAW and "text/html" not in self.headers.get("Accept", "")):
            return self.serve_raw(full, ext)
        if preview and ext in HTML_EXT:
            # Enforce an opaque origin even when the frame URL is opened directly.
            with open(full, "rb") as f:
                data = f.read(MAX_TEXT + 1)
            if len(data) > MAX_TEXT or b"\0" in data[:8192]:
                return self.send_bytes(b"Preview unavailable", "text/plain", 415)
            return self.send_bytes(data, "text/html; charset=utf-8", csp=(
                "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; "
                "style-src 'unsafe-inline'; img-src data:; font-src data:; media-src data:; "
                "base-uri 'none'; form-action 'none'; frame-ancestors 'self'"))
        nav = self.nav(os.path.dirname(full), os.path.basename(full))
        tools = self.chat_button(self.folder_of(url_of(rel)), url_of(rel)) + self.edit_button(full, rel)
        crumbs = tools + self.crumbs(rel)
        send = self.send_page
        title = os.path.basename(full)
        href = html.escape(url_of(rel))
        if ext in MD_EXT and os.path.getsize(full) <= MAX_TEXT:
            content, script = self.markdown_parts(full)
            return send(title, nav, crumbs, content, script)
        if ext == ".pdf":
            return send(title, nav, crumbs, f'<iframe class="viewer" src="{href}?raw=1" data-pdf="{href}?raw=1"></iframe>')
        if ext in INLINE_RAW:
            image = f'<img class="preview" src="{href}?raw=1" alt="{html.escape(title)}">'
            if ext in (".png", ".jpg", ".jpeg", ".webp"):
                image = ('<picture><source media="(prefers-color-scheme: dark)" '
                         f'srcset="{href}?raw=1&amp;mdview-theme=dark">{image}</picture>')
            return send(title, nav, crumbs, image)
        size = os.path.getsize(full)
        if size > MAX_TEXT:
            body = f'<p>{tr("This file is too large to show ({0}).",human_size(size))} <a href="{href}?raw=1">{tr("Download")}</a></p>'
            return send(title, nav, crumbs, body)
        with open(full, "rb") as f:
            data = f.read()
        if b"\0" in data[:8192]:
            body = f'<p>{tr("This is a binary file ({0}).",human_size(size))} <a href="{href}?raw=1">{tr("Download")}</a></p>'
            return send(title, nav, crumbs, body)
        text = html.escape(data.decode("utf-8", errors="replace"))
        source = f'<pre class="source">{text}</pre>'
        if ext in HTML_EXT:
            return send(title, nav, crumbs,
                        '<button id="toggle-preview" type="button">Preview</button> '
                        '<small>Runs scripts in an isolated preview.</small>'
                        f'<iframe id="html-preview" title="HTML preview" sandbox="allow-scripts" '
                        f'data-url="{href}?mdview-preview=1" hidden></iframe>' + source,
                        plain_script="""
            document.getElementById("toggle-preview").onclick = function() {
              const frame = document.getElementById("html-preview");
              const show = frame.hidden;
              if (show) frame.src = frame.dataset.url;
              else frame.removeAttribute("src");
              frame.hidden = !show;
              frame.nextElementSibling.hidden = show;
              this.textContent = ui(show ? "Source" : "Preview");
            };
            """)
        send(title, nav, crumbs, source)

    def serve_raw(self, full, ext):
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json", "application/xml"):
            ctype = "text/plain; charset=utf-8"  # never run served HTML or scripts as a page
        if ext == ".svg":
            ctype = "image/svg+xml"
        csp = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox"
        if ext == ".pdf":
            csp = None  # the browser's PDF viewer does not load in a sandbox
        with open(full, "rb") as f:
            self.send_bytes(f.read(), ctype, csp=csp)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # A browser closes idle connections whenever it likes; that is not worth a traceback.
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return
        super().handle_error(request, client_address)


def main():
    os.umask(0o077)
    wid = sys.argv[1]
    os.environ["MDVIEW_WORKSPACE"] = wid
    root = store.workspace(wid)["root"]
    Handler.root = root
    Handler.live = True
    Handler.save_cmd = ["local"]
    Handler.sync = PageKeys()
    Handler.chat_cmd = [sys.executable, "-I", "-B", str(Path(__file__).resolve().parents[1] / "chat/mdview-chat.py"), "--root", root]
    Handler.access_key = secrets.token_hex(32)
    Handler.native_alerts = True
    server = Server(("127.0.0.1", 0), Handler)
    Handler.port = server.server_address[1]
    print(json.dumps(dict(port=Handler.port, key=Handler.access_key)), flush=True)
    for task in (Handler.cleanup_trash, Handler.monitor_prompts):
        threading.Thread(target=task, daemon=True).start()
    if store.connected("claude"):
        Handler.usage_ready = threading.Event()
        threading.Thread(target=Handler.refresh_startup_usage, daemon=True).start()

    def parent():
        # The app holds stdin open. Do not strand an HTTP listener if it crashes.
        sys.stdin.buffer.read()
        server.shutdown()
    threading.Thread(target=parent, daemon=True).start()
    with server:
        server.serve_forever()


if __name__ == "__main__":
    main()
