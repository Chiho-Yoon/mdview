"""Local JSON chat adapter and detached per-conversation runner."""
import argparse
import base64
import binascii
import collections
from pathlib import Path
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import codex_chat
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from workspace import design, store
import overlap

PROJECTS = os.path.join(os.getenv("CLAUDE_CONFIG_DIR", os.path.expanduser("~/.claude")), "projects")
SID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
INDEX_VERSION = 1
RUNNER_VERSION = 17  # 8: shutdown. 10: tasks. 11: files. 13: Enter queues like the terminal. 14-17: send now
MODELS = ("default", "opus", "fable", "sonnet", "haiku")
MODES = ("manual", "acceptEdits", "plan", "auto")
IMAGE_TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}
IMAGE_MEDIA = {ext: media for media, ext in IMAGE_TYPES.items()}
IMAGE_NAME = re.compile(r"^[0-9a-f]{64}\.(png|jpg|gif|webp)$")
MAX_IMAGES = 5
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_FILES = 5
MAX_FILE_BYTES = 15 * 1024 * 1024
MAX_FILES_TOTAL = 20 * 1024 * 1024
HEARTBEAT = 5
STALE = 30  # seconds without a heartbeat before a runner counts as gone
RECENT = 120  # seconds since a session changed, when no runner of ours explains the change
IDLE_EXIT = 20 * 60
PERMISSION_EXIT = 4 * 3600
TEXT_CLIP = 6000
PERMISSION_CLIP = 50000
DELTA_FLUSH = 0.12
POLL = 0.25
VIEWER_PROMPT = (
    "The user reads this chat in a viewer that typesets LaTeX. In chat replies, write every "
    "mathematical expression in LaTeX, with $...$ inline and $$...$$ on its own lines for "
    "display math. This applies to chat replies only; files you write keep their own conventions. "
    "In user messages, <mdview-file> marks a file the user attached: its content is the file's path "
    "on this machine, so read it when the request needs it. <mdview-paste> holds text the user pasted."
)
HIDDEN_TAGS = re.compile(
    r"<(system-reminder|local-command-stdout|local-command-stderr|local-command-caveat|"
    r"task-notification|command-message|command-args)>.*?</\1>", re.S)
COMMAND_TAG = re.compile(r"<command-name>(.*?)</command-name>", re.S)


def clip(value, limit):
    if isinstance(value, str):
        if len(value) <= limit:
            return value
        return value[:limit] + "\n… (%d characters omitted)" % (len(value) - limit)
    if isinstance(value, list):
        return [clip(v, limit) for v in value]
    if isinstance(value, dict):
        return {k: clip(v, limit) for k, v in value.items()}
    return value


def valid_sid(sid):
    if not isinstance(sid, str) or not SID_RE.match(sid):
        raise ValueError("bad session id")
    return sid


def safe_dir(root, rel):
    if not isinstance(rel, str) or "\0" in rel:
        raise ValueError("bad folder")
    full = os.path.realpath(os.path.join(root, rel.lstrip("/")))
    if full != root and not full.startswith(root + os.sep):
        raise ValueError("folder is outside the root")
    if (any(part.startswith(".") for part in Path(full).relative_to(root).parts)
            or store.support() == Path(full) or store.support() in Path(full).parents or not os.path.isdir(full)):
        raise ValueError("no such folder")
    return full


def transcript_path(sid):
    if not (store.state() / "runs" / valid_sid(sid) / "origin.json").is_file():
        return None
    return find_transcript(sid)


def find_transcript(sid):
    matches = list(Path(PROJECTS).resolve().glob("*/" + valid_sid(sid) + ".jsonl"))
    if len(matches) == 1 and matches[0].resolve() == matches[0]:
        return str(matches[0])
    return None


def session_start_dir(path, cwds):
    """The folder the session was started in, which --resume needs. Its name is the storage folder's."""
    encoded = os.path.basename(os.path.dirname(path))
    for cwd in cwds:
        if re.sub(r"[^a-zA-Z0-9]", "-", cwd) == encoded and os.path.isdir(cwd):
            return cwd
    return None


def changed_elsewhere(path, rdir):
    """True if the session file changed just now, and not because of a runner of ours."""
    changed = os.path.getmtime(path)
    if time.time() - changed >= RECENT:
        return False
    try:
        return os.path.getmtime(os.path.join(rdir, "events.jsonl")) < changed - 3
    except OSError:
        return True


def run_dir(root, sid):
    return os.path.join(store.state(), "runs", sid)


def runner_alive(rdir):
    try:
        return time.time() - os.path.getmtime(os.path.join(rdir, "runner.json")) < STALE
    except OSError:
        return False


def file_size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def write_json_atomic(path, data):
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def text_of(content):
    """The plain text of a message or tool result, with images as a placeholder."""
    if isinstance(content, str):
        return content
    out = []
    for block in content if isinstance(content, list) else []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text":
            out.append(block.get("text", ""))
        elif block.get("type") in ("image", "document"):
            out.append("[attachment: %s]" % block["type"])
    return "\n".join(out)


def visible_user_text(text):
    """What the person typed, without the tags the harness adds around it."""
    command = COMMAND_TAG.search(text)
    if command:
        return command.group(1).strip()
    return HIDDEN_TAGS.sub("", text).strip()


# ---------- session index ----------

def update_record(rec, entry):
    kind = entry.get("type")
    cwd = entry.get("cwd")
    if cwd:
        if cwd not in rec["cwds"]:
            rec["cwds"].append(cwd)
        if not rec["start"]:
            rec["start"] = cwd
    if kind == "ai-title" and entry.get("aiTitle"):
        rec["title"] = entry["aiTitle"]
    elif kind == "custom-title" and entry.get("customTitle"):
        rec["custom"] = entry["customTitle"]
    elif kind in ("user", "assistant") and not entry.get("isSidechain"):
        rec["count"] += 1
        if kind == "user" and not rec["prompt"] and not entry.get("isMeta"):
            content = entry.get("message", {}).get("content")
            text = visible_user_text(text_of(content)) if not isinstance(content, list) \
                or any(isinstance(b, dict) and b.get("type") == "text" for b in content) else ""
            text = re.sub(r"<mdview-paste[^>]*>.*?</mdview-paste>", "[pasted text]", text, flags=re.S)
            rec["prompt"] = re.sub(r"<mdview-file name=\"([^\"]*)\"[^>]*>[^<]*</mdview-file>", r"[\1]", text)[:200]


def scan_session(path, rec):
    """Bring one record up to date, reading only what was added since the last time."""
    size = file_size(path)
    if rec is None or size < rec["offset"]:
        rec = {"offset": 0, "cwds": [], "start": "", "title": "", "custom": "", "prompt": "", "count": 0}
    if size == rec["offset"]:
        return rec
    with open(path, "rb") as f:
        f.seek(rec["offset"])
        for line in f:
            if not line.endswith(b"\n"):
                break
            rec["offset"] += len(line)
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict):
                update_record(rec, entry)
    return rec


def load_index(root):
    path = os.path.join(store.state(), "index.json")
    index = {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if data.get("version") == INDEX_VERSION:
            index = data["sessions"]
    except (OSError, ValueError, KeyError):
        pass
    fresh = {}
    hidden = store.design_ids()
    for mark in (store.state() / "runs").glob("*/origin.json"):
        sid = mark.parent.name
        if sid in hidden or not SID_RE.fullmatch(sid) or sid.startswith(codex_chat.PREFIX):
            continue
        session = transcript_path(sid)
        if not session:
            continue
        rec = scan_session(session, index.get(sid))
        if any(c == root or c.startswith(root + os.sep) for c in rec["cwds"]):
            rec["path"] = session
            fresh[sid] = rec
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_json_atomic(path, {"version": INDEX_VERSION, "sessions": fresh})
    return fresh


# ---------- list and load ----------

TRASH_AGE = 30 * 86400


def trash_records(root):
    try:
        data = json.loads((store.state() / "trash.json").read_text())
    except FileNotFoundError:
        return {}
    # Legacy lists have no timestamps. Start their grace period under the root lock.
    return dict.fromkeys(data) if isinstance(data, list) else data


def save_trash(root, records):
    write_json_atomic(store.state() / "trash.json", records)


def checked_path(path):
    # Never follow a link from a workspace or CLI session into unrelated files.
    if path.resolve() != path.absolute():
        raise ValueError("Unexpected link in chat storage")
    return path


def trash_entry(root, sid):
    return dict(at=time.time())


def purge(root, records, targets):
    """Under the same lock as send/restore. Check the exact generation confirmed."""
    titles = chat_titles(root)
    removed = []
    for sid, stamp in targets.items():
        entry = records.get(sid)
        if not entry or entry["at"] != stamp:
            continue
        try:
            folder = checked_path(Path(run_dir(root, valid_sid(sid))))
            uploads = checked_path(store.state() / "uploads" / sid)
            if runner_alive(folder):
                continue
            for directory in (uploads, folder):
                if directory.is_dir():
                    shutil.rmtree(directory)
        except (OSError, KeyError, ValueError, TypeError):
            continue
        removed.append(sid)
        titles.pop(sid, None)
        del records[sid]
    if removed:
        save_trash(root, records)
        write_json_atomic(store.state() / "titles.json", titles)
        load_index(root)  # Drop cached Claude titles and prompt excerpts.
    return dict(ok=len(removed) == len(targets), removed=removed)


def clean_trash(root):
    records = trash_records(root)
    legacy = [sid for sid, entry in records.items() if entry is None]
    if legacy:
        for sid in legacy:
            records[sid] = trash_entry(root, valid_sid(sid))
        save_trash(root, records)
    due = {sid: entry["at"] for sid, entry in records.items() if entry["at"] + TRASH_AGE <= time.time()}
    return purge(root, records, due) if due else dict(ok=True, removed=[])


def chat_titles(root):
    try:
        return json.loads((store.state() / "titles.json").read_text())
    except FileNotFoundError:
        return {}


def update_chat(root, req, sid):
    listing = op_list(root, {"dir": req.get("dir", ""), "trash": req["kind"] in ("restore", "purge")})
    if req["kind"] == "purge":
        targets = req.get("targets")
        allowed = {s["id"] for s in listing["sessions"] if not s["live"]}
        if not isinstance(targets, dict) or sid not in targets or not allowed.issuperset(targets):
            return dict(ok=False, error="not_found")
        return purge(root, trash_records(root), targets)
    session = next((s for s in listing["sessions"] if s["id"] == sid), None)
    if not session:
        return dict(ok=False, error="not_found")
    if req["kind"] == "rename":
        title = req.get("title")
        if not isinstance(title, str):
            raise ValueError("Expected a chat title")
        title = " ".join(title.split())
        if len(title) > 160:
            raise ValueError("Title exceeds 160 characters")
        titles = chat_titles(root)
        if title:
            titles[sid] = title
        else:
            titles.pop(sid, None)
        write_json_atomic(store.state() / "titles.json", titles)
        return dict(ok=True, title=title or session["title"])
    if session["live"]:
        return dict(ok=False, error="running")
    records = trash_records(root)
    if req["kind"] == "trash":
        records[sid] = trash_entry(root, sid)
    else:
        del records[sid]
    save_trash(root, records)
    return dict(ok=True)


def op_list(root, req):
    target = safe_dir(root, req.get("dir", ""))
    prefix = target.rstrip(os.sep) + os.sep
    sessions = []
    for sid, rec in load_index(root).items():
        if rec["count"] == 0 or not any(c == target or c.startswith(prefix) for c in rec["cwds"]):
            continue
        mtime = os.path.getmtime(rec["path"])
        live = runner_alive(run_dir(root, sid))
        sessions.append({
            "id": sid, "title": rec["custom"] or rec["title"] or rec["prompt"][:60] or "(untitled)",
            "prompt": rec["prompt"], "time": mtime, "count": rec["count"], "live": live,
            "recent": not live and time.time() - mtime < RECENT})
    # A move or normal CLI retention can invalidate --resume. Keep messages
    # recorded by this app readable without importing other sessions.
    indexed = {s["id"] for s in sessions}
    for metadata in (store.state() / "runs").glob("*/display.json"):
        sid = metadata.parent.name
        if sid in indexed or not SID_RE.fullmatch(sid) or sid.startswith(codex_chat.PREFIX):
            continue
        item = store.read(metadata, {})
        cwd = os.path.normpath(os.path.join(root, item.get("dir", "")))
        if cwd != target and not cwd.startswith(prefix):
            continue
        sessions.append(dict(id=sid,title=item.get("title","Chat"),prompt=item.get("title",""),
                             time=metadata.stat().st_mtime,count=item.get("count",0),
                             live=runner_alive(metadata.parent),recent=False))
    sessions.extend(codex_chat.sessions(sys.modules[__name__], root, req))
    deleted = trash_records(root)
    hidden = store.design_ids()
    sessions = [s for s in sessions if s["id"] not in hidden and (s["id"] in deleted) == bool(req.get("trash"))]
    if req.get("trash"):
        for session in sessions:
            entry = deleted[session["id"]]
            session["stamp"] = entry["at"]
            session["expires"] = entry["at"] + TRASH_AGE
    sessions.sort(key=lambda s: -s["time"])
    return {"ok": True, "sessions": sessions}


def queued_item(entry, offset):
    """A message added while a turn was running, which the CLI stores as an attachment."""
    attachment = entry.get("attachment")
    if not isinstance(attachment, dict) or attachment.get("type") != "queued_command":
        return None
    prompt, images = attachment.get("prompt"), []
    if isinstance(prompt, list):
        images = ["t:%d:%d" % (offset, i) for i, b in enumerate(prompt)
                  if isinstance(b, dict) and b.get("type") == "image"]
        prompt = [b for b in prompt if not (isinstance(b, dict) and b.get("type") == "image")]
    text = visible_user_text(text_of(prompt))
    return {"k": "user", "t": text, "images": images} if text or images else None


def transcript_items(path, limit_bytes):
    """Turn a session file into display items, the same kinds the live events use."""
    items, seen = [], set()
    remaining = limit_bytes
    next_offset = 0
    with open(path, "rb") as f:
        for line in f:
            line_offset, next_offset = next_offset, next_offset + len(line)
            if remaining is not None:
                remaining -= len(line)
                if remaining < 0:
                    break
            if not line.endswith(b"\n"):
                break
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if not isinstance(entry, dict):
                continue
            if entry.get("type") == "attachment" and not entry.get("isSidechain"):
                item = queued_item(entry, line_offset)
                if item:
                    items.append(item)
                continue
            if entry.get("type") not in ("user", "assistant"):
                continue
            if entry.get("isSidechain") or entry.get("isMeta") or entry.get("uuid") in seen:
                continue
            seen.add(entry.get("uuid"))
            content = entry.get("message", {}).get("content")
            if entry["type"] == "assistant":
                for block in content if isinstance(content, list) else []:
                    if block.get("type") == "text" and block.get("text"):
                        items.append({"k": "text", "t": block["text"]})
                    elif block.get("type") == "tool_use":
                        items.append({"k": "tool", "id": block.get("id"), "name": block.get("name"),
                                      "input": clip(block.get("input"), TEXT_CLIP)})
                continue
            if entry.get("isCompactSummary"):
                items.append({"k": "note", "t": "The earlier conversation was summarized here."})
                continue
            images = []
            if isinstance(content, list):
                for index, block in enumerate(content):
                    if isinstance(block, dict) and block.get("type") == "tool_result":
                        items.append({"k": "result", "id": block.get("tool_use_id"),
                                      "err": bool(block.get("is_error")),
                                      "t": clip(text_of(block.get("content")), TEXT_CLIP)})
                    elif isinstance(block, dict) and block.get("type") == "image":
                        images.append("t:%d:%d" % (line_offset, index))
                content = [b for b in content if not (isinstance(b, dict) and b.get("type") == "image")]
            text = visible_user_text(text_of(content))
            if (text or images) and text != "/model":  # the model menu leaves these lines behind
                items.append({"k": "user", "t": text, "images": images})
    return items


def last_turn_start(events):
    """Byte offset and transcript size of the last turn_start event."""
    found, offset = None, 0
    try:
        with open(events, "rb") as f:
            for line in f:
                if line.startswith(b'{"k": "turn_start"'):
                    found = (offset, json.loads(line).get("size", 0))
                offset += len(line)
    except (OSError, ValueError):
        pass
    return found


def kept_limits(root, model=None):
    """The limits last heard of, as kept on disk: those of `model`, or without one those kept last.
    The five-hour limit is the account's, the same for every model, so it comes from whichever model
    heard of it last. A window that has ended since starts again empty."""
    try:
        with open(os.path.join(store.state(), "limits.json"), encoding="utf-8") as f:
            every = json.load(f)
        kept = every.get(model) if model else None
        if not kept and not model:
            kept = max(every.values(), key=lambda one: one.get("at", 0), default=None)
        if not kept or not kept.get("w"):
            return None
        limits, reset, five = dict(kept["w"]), kept.get("r"), kept.get("f")
        heard = [one for one in every.values() if isinstance(one, dict) and "five_hour" in (one.get("w") or {})]
        if heard:
            last = max(heard, key=lambda one: one.get("at", 0))
            limits["five_hour"], five = last["w"]["five_hour"], last.get("f")
        now = time.time()
        if reset and reset <= now:
            # The week has ended since: its count began again at nothing, and it ends a whole
            # number of weeks after the end that was kept.
            limits.update({name: 0 for name in limits if name.startswith("seven_day")})
            reset += 7 * 86400 * ((now - reset) // (7 * 86400) + 1)
        if five and five <= now:
            # The five hours have ended: nothing used since, and the next window starts with the next message.
            limits["five_hour"], five = 0, None
        return {"w": limits, "r": reset, "f": five}
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        return None


def last_meter(events):
    """The token count the last turn ended on, and the model last named, from a chat's events."""
    count, model = 0, None
    try:
        with open(events, "rb") as f:
            for line in f:
                if line.startswith(b'{"k": "meter"'):
                    count = json.loads(line).get("n", 0)
                elif line.startswith(b'{"k": "turn_start"') and b'"keep": true' not in line:
                    count = 0
                elif line.startswith(b'{"k": "model"'):
                    model = json.loads(line).get("name")
    except (OSError, ValueError):
        pass
    return count, model


def saved_display(folder, limit, stop=None):
    info = store.read(Path(folder) / "display.json", {})
    history = Path(folder) / "display.jsonl"
    if not info or not history.is_file() or history.is_symlink():
        return None
    items = collections.deque(maxlen=limit)
    total = 0
    with history.open() as stream:
        for line in stream:
            if total == stop:
                break
            if line.endswith("\n"):
                items.append(json.loads(line))
                total += 1
    return dict(ok=True, archived=True, items=list(items), title=info["title"], dir=info["dir"],
                omitted=max(0,total-limit), live=False, new=False, offset=0, recent=False)


def op_load(root, req):
    sid = valid_sid(req.get("sid"))
    limit = max(1, min(int(req.get("limit", 400)), 20000))
    rdir = run_dir(root, sid)
    live = runner_alive(rdir)
    path = transcript_path(sid)
    if not path and sid in store.design_ids():
        # Temporary Claude chats have no external transcript. Replay previous
        # processes from our display log and stream the live process from byte 0.
        prior = store.read(Path(rdir) / "origin.json", {}).get("prior", 0) if live else None
        saved = saved_display(rdir, limit, prior)
        if saved:
            return dict(saved, archived=False, live=live, recap=not live)
        if live:
            return dict(ok=True, items=[], live=True, offset=0, new=False)
    if not live and not path:
        archived = saved_display(rdir, limit)
        if archived:
            return archived
    cut, offset = None, 0
    events = os.path.join(rdir, "events.jsonl")
    if live:
        # History stops where the current turn began; the events replay the rest.
        turn = last_turn_start(events)
        if turn:
            offset, cut = turn
        else:
            offset = file_size(events)
    items = transcript_items(path, cut) if path else []
    title = ""
    if path:
        rec = scan_session(path, None) if file_size(path) < 8 * 1024 * 1024 else None
        if rec is None:
            rec = load_index(root).get(sid, {})
        title = rec.get("custom") or rec.get("title") or rec.get("prompt", "")[:60]
    recent = bool(path) and not live and changed_elsewhere(path, rdir)
    # What the meter shows before any event of a process: the last count and the limits kept on disk.
    count, model = last_meter(events)
    limits = kept_limits(root, model) or kept_limits(root)
    return {"ok": True, "meter": count, "limits": limits, "model": model, "behind": None, "items": items[-limit:], "omitted": max(0, len(items) - limit), "title": title,
            "live": live, "offset": offset, "recent": recent, "new": path is None}


def op_image(root, req):
    """One image, by a reference from a load item (t:OFFSET:INDEX) or a live event (f:NAME)."""
    sid = valid_sid(req.get("sid"))
    ref = req.get("ref")
    if not isinstance(ref, str):
        raise ValueError("bad image reference")
    if ref.startswith("f:") and IMAGE_NAME.match(ref[2:]):
        with open(os.path.join(run_dir(root, sid), "images", ref[2:]), "rb") as f:
            data = base64.b64encode(f.read()).decode()
        return {"ok": True, "media": IMAGE_MEDIA[ref.rsplit(".", 1)[1]], "data": data}
    match = re.match(r"^t:(\d+):(\d+)$", ref)
    path = transcript_path(sid)
    if not match or not path:
        raise ValueError("bad image reference")
    with open(path, "rb") as f:
        f.seek(int(match.group(1)))
        entry = json.loads(f.readline())
    blocks = entry["message"]["content"] if "message" in entry else entry["attachment"]["prompt"]
    block = blocks[int(match.group(2))]
    source = block["source"]
    if block.get("type") != "image" or source.get("type") != "base64":
        raise ValueError("not an image")
    return {"ok": True, "media": source["media_type"], "data": source["data"]}


# ---------- follow ----------

def op_follow(root, req):
    """Print events after a byte offset until the runner ends. Never returns a final document."""
    sid = valid_sid(req.get("sid"))
    offset = int(req.get("offset", 0))
    rdir = run_dir(root, sid)
    events = os.path.join(rdir, "events.jsonl")
    last_ping = last_check = time.time()
    interval = 0.08 if sid.startswith(codex_chat.PREFIX) else POLL

    def out(obj):
        sys.stdout.write(json.dumps(obj) + "\n")
        sys.stdout.flush()

    while True:
        size = file_size(events)
        if size < offset:
            out({"reset": True})
            return
        if size > offset:
            with open(events, "rb") as f:
                f.seek(offset)
                chunk = f.read()
            for line in chunk.splitlines(keepends=True):
                if not line.endswith(b"\n"):
                    break
                offset += len(line)
                event = json.loads(line)
                out({"o": offset, "e": event})
                if event.get("k") == "exit":
                    return
            continue
        now = time.time()
        if now - last_ping > 10:
            last_ping = now
            out({"ping": 1})
        if now - last_check > HEARTBEAT:
            last_check = now
            if not runner_alive(rdir) and file_size(events) == offset:
                out({"o": offset, "e": {"k": "dead"}})
                return
        time.sleep(interval)


# ---------- send ----------

def claim_runner(rdir, directory=".", event_offset=0):
    """Become the one owner of this session. Returns False if a live runner already has it."""
    claim = os.path.join(rdir, "runner.json")
    os.makedirs(rdir, exist_ok=True)
    if not runner_alive(rdir):
        try:
            os.remove(claim)
        except OSError:
            pass
    try:
        fd = os.open(claim, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w") as f:
        json.dump({"host": os.uname().nodename, "started": time.time(), "version": RUNNER_VERSION,
                   "dir": directory, "event_offset": event_offset}, f)
    return True


def runner_current(rdir, provider):
    changed = store.settings().get(provider + "ChangedAt", 0)
    if not changed:
        return True
    claim = store.read(Path(rdir) / "runner.json", {})
    return isinstance(claim, dict) and claim.get("started", 0) >= changed


def runner_version(rdir):
    try:
        with open(os.path.join(rdir, "runner.json"), encoding="utf-8") as f:
            return json.load(f).get("version", 1)
    except (OSError, ValueError):
        return 1


def decode_images(images):
    """Check pasted images. Returns (media type, bytes) pairs; raises ValueError if one is bad."""
    if images is None:
        return []
    if not isinstance(images, list) or len(images) > MAX_IMAGES:
        raise ValueError("You can send up to %d images at once." % MAX_IMAGES)
    decoded = []
    for image in images:
        if not isinstance(image, dict) or image.get("media") not in IMAGE_TYPES:
            raise ValueError("This image format is not supported.")
        try:
            data = base64.b64decode(image.get("data", ""), validate=True)
        except (binascii.Error, TypeError, ValueError):
            raise ValueError("The image data is damaged.")
        if not data or len(data) > MAX_IMAGE_BYTES:
            raise ValueError("The image is empty or larger than 5 MB.")
        decoded.append((image["media"], data))
    return decoded


def human_size(n):
    for unit in ("B", "KB", "MB"):
        if n < 1024 or unit == "MB":
            return ("%d %s" % (n, unit)) if unit == "B" else ("%.1f %s" % (n, unit))
        n /= 1024.0


def decode_files(files):
    """Check attached files. Returns (safe name, bytes) pairs; raises ValueError if one is bad."""
    if files is None:
        return []
    if not isinstance(files, list) or len(files) > MAX_FILES:
        raise ValueError("You can attach up to %d files at once." % MAX_FILES)
    decoded, total = [], 0
    for item in files:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            raise ValueError("A file is missing its name.")
        try:
            data = base64.b64decode(item.get("data", ""), validate=True)
        except (binascii.Error, TypeError, ValueError):
            raise ValueError("The data of %s is damaged." % item["name"][:100])
        total += len(data)
        if len(data) > MAX_FILE_BYTES or total > MAX_FILES_TOTAL:
            raise ValueError("Attachments are limited to 15 MB each and 20 MB together.")
        name = re.sub(r"[^\w.+()\- ]", "_", os.path.basename(item["name"]))[:100].strip(" .") or "file"
        decoded.append((name, data))
    return decoded


def store_files(root, sid, files):
    """Save attached files where Claude can read them, and return the notes for the message."""
    folder = os.path.join(store.state(), "uploads", sid)
    os.makedirs(folder, exist_ok=True)
    stamp, notes = time.strftime("%Y%m%d-%H%M%S"), []
    for name, data in files:
        path, n = os.path.join(folder, "%s-%s" % (stamp, name)), 2
        while os.path.exists(path):
            path, n = os.path.join(folder, "%s-%d-%s" % (stamp, n, name)), n + 1
        with open(path, "wb") as f:
            f.write(data)
        notes.append('<mdview-file name="%s" size="%s">%s</mdview-file>' % (name, human_size(len(data)), path))
    return notes


def store_images(rdir, images):
    """Save images next to the run, and return what the runner needs to find them."""
    folder = os.path.join(rdir, "images")
    os.makedirs(folder, exist_ok=True)
    stored = []
    for media, data in images:
        name = "%s.%s" % (hashlib.sha256(data).hexdigest(), IMAGE_TYPES[media])
        with open(os.path.join(folder, name), "wb") as f:
            f.write(data)
        stored.append({"file": name, "media": media})
    return stored


def append_line(path, obj):
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj) + "\n")


def op_send(root, req):
    sid = valid_sid(req.get("sid"))
    kind = req.get("kind")
    rdir = run_dir(root, sid)
    inbox = os.path.join(rdir, "inbox.jsonl")
    events = os.path.join(rdir, "events.jsonl")
    if kind in ("perm", "interrupt", "mode", "promote", "shutdown", "sendnow", "unqueue"):
        if kind == "mode" and req.get("mode") not in MODES:
            raise ValueError("Unknown permission mode.")
        if not runner_alive(rdir):
            return {"ok": False, "error": "not_running"}
        message = {"kind": kind}
        if kind == "perm":
            for field in ("id", "behavior", "always", "message", "answers"):
                if field in req:
                    message[field] = req[field]
        elif kind == "mode":
            message["mode"] = req["mode"]
        elif kind == "sendnow" and req.get("id") is not None:
            message["id"] = str(req["id"])
        append_line(inbox, message)
        return {"ok": True, "offset": file_size(events), "old_runner": runner_version(rdir) < RUNNER_VERSION}
    images = decode_images(req.get("images"))
    files = decode_files(req.get("files"))
    if kind != "user" or not isinstance(req.get("text"), str) or not (req["text"].strip() or images or files):
        raise ValueError("bad message")
    text = req["text"]
    if files:
        notes = "\n".join(store_files(root, sid, files))
        text = text.rstrip() + "\n\n" + notes if text.strip() else notes
    message = {"kind": "user", "text": text}
    if req.get("model") is not None:
        if req["model"] not in MODELS:
            raise ValueError("Unknown model.")
        message["model"] = req["model"]
    if req.get("mode") is not None:
        if req["mode"] not in MODES:
            raise ValueError("Unknown permission mode.")
        message["mode"] = req["mode"]
    if req.get("steer"):
        message["steer"] = True
    if req.get("now"):
        message["now"] = True
    if runner_alive(rdir):
        if images and runner_version(rdir) < 2:
            return {"ok": False, "error": "restart_needed"}
        if images:
            message["images"] = store_images(rdir, images)
        append_line(inbox, message)
        return {"ok": True, "offset": file_size(events), "running": True,
                "old_runner": runner_version(rdir) < RUNNER_VERSION}

    path = transcript_path(sid)
    if not path and find_transcript(sid):
        raise ValueError("This session is owned by another application.")
    if not path and (Path(rdir)/"display.json").exists() and sid not in store.design_ids():
        raise ValueError("This saved chat is read-only. Start a new chat.")
    if path:
        if not req.get("force") and changed_elsewhere(path, rdir):
            return {"ok": False, "error": "in_use"}
        cwd = session_start_dir(path, scan_session(path, None)["cwds"])
        if cwd is None:
            return {"ok": False, "error": "no_cwd"}
    else:
        cwd = safe_dir(root, req.get("dir", ""))
    if not claim_runner(rdir, os.path.relpath(cwd, root)):
        if images:
            message["images"] = store_images(rdir, images)
        append_line(inbox, message)
        return {"ok": True, "offset": file_size(events), "running": True}
    prior = store.read(Path(rdir) / "display.json", {}).get("count", 0)
    write_json_atomic(Path(rdir) / "origin.json", dict(dir=os.path.relpath(cwd, root), prior=prior))
    if images:
        message["images"] = store_images(rdir, images)
    with open(inbox, "w", encoding="utf-8") as f:
        f.write(json.dumps(message) + "\n")
    open(events, "w").close()
    runner = [sys.executable, "-I", "-B", os.path.abspath(__file__), "--root", root, "--runner", sid, "--cwd", cwd]
    if path:
        runner.append("--resume")
    # Keep the local launcher PATH without sourcing a login shell.
    with open(os.path.join(rdir, "runner.err"), "ab") as err:
        subprocess.Popen(runner,
                         cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err,
                         start_new_session=True)
    return {"ok": True, "offset": 0}


# ---------- runner ----------

class Runner:
    def __init__(self, root, sid, cwd, resume):
        self.rdir = run_dir(root, sid)
        self.edits = overlap.TurnEdits(sys.modules[__name__], root, self.rdir, cwd, self.emit)
        self.sid = sid
        self.interview = store.is_interview(sid)
        self.design = sid in store.design_ids()
        self.claim = os.path.join(self.rdir, "runner.json")
        self.limits_file = os.path.join(store.state(), "limits.json")  # per model: the limits last heard of
        self.root = root
        self.emit_lock = threading.Lock()
        self.events = open(os.path.join(self.rdir, "events.jsonl"), "a", encoding="utf-8")
        self.inbox_path = os.path.join(self.rdir, "inbox.jsonl")
        self.inbox_offset = 0
        self.transcript = transcript_path(sid)
        self.pending = {}  # permission requests waiting for an answer
        self.queue = collections.deque()  # messages waiting for the current turn to end
        self.busy = False
        self.ready_at = 0.0
        self.deltas = []
        self.last_flush = 0.0
        self.turn_tokens = 0  # output tokens of the finished messages of this turn (the viewer's meter)
        self.message_chars = 0  # characters streamed in the message being written, for an estimate
        self.meter_at = 0.0
        self.message_started = None  # when the message being written began; None between messages
        self.token_pace = 60.0  # output tokens a second, learned from the finished messages
        self.cut_short = False  # an interrupt was sent in this turn
        self.meter_sent = None
        self.limits_seen = None
        self.keep_meter = False  # a message sent with Ctrl+Enter stopped the turn: the meter goes on counting
        self.last_activity = time.time()
        self.control_id = 0
        self.model = None  # what this viewer last asked for
        self.model_seen = None
        self.mode = None  # the permission mode the CLI is in, as the menu names it
        self.mode_seen = None
        self.queue_id = 0
        self.steering = []  # messages the CLI holds until the running tools finish
        self.set_aside = []  # waiting messages taken out of the CLI's queue while another is read first
        self.cancels = {}  # control request id -> the message it takes out
        self.open_tools = set()  # tool calls of the main thread that have not returned
        self.step_in_tools = set()
        self.step_in_until = 0.0
        self.step_in_tries = 0
        self.tasks = set()  # background work that will start a new turn when it ends
        self.stopping = False
        self.stop_at = 0.0
        command = [store.provider("claude"), "-p", "--permission-mode", "plan" if self.interview else "manual",
                   "--verbose", "--input-format", "stream-json",
                   "--output-format", "stream-json", "--include-partial-messages",
                   "--permission-prompt-tool", "stdio", "--permission-prompts", "host",
                   "--append-system-prompt", VIEWER_PROMPT]
        self.recap = []
        if self.design:
            command.append("--no-session-persistence")
            saved = saved_display(self.rdir, 80) if not resume else None
            if saved:
                self.recap = [dict(role="user" if item["k"] == "user" else "assistant", text=item["t"])
                              for item in saved["items"] if item["k"] in ("user", "text") and item.get("t")]
        command += ["--resume", sid] if resume else ["--session-id", sid]
        uploads = os.path.join(store.state(), "uploads", sid)
        os.makedirs(uploads, exist_ok=True)
        command += ["--add-dir", uploads]  # attached files can be read without a permission card
        env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE" and not k.startswith("CLAUDE_CODE_")}
        env["PATH"] = os.path.expanduser("~/.local/bin") + os.pathsep + env.get("PATH", "")
        self.stderr = os.path.join(self.rdir, "claude.err")
        with open(self.stderr, "wb") as err:
            self.proc = subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=err, encoding="utf-8", errors="replace", bufsize=1)
        self.lines = queue.Queue()
        threading.Thread(target=self.read_stdout, daemon=True).start()

    def read_stdout(self):
        for line in self.proc.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def emit(self, kind, **fields):
        if kind == "done" or (kind == "turn_start" and not fields.get("keep")):
            self.edits.reset()
        event = {"k": kind}
        event.update(fields)
        with self.emit_lock:  # a thread aside may name the model again
            self.events.write(json.dumps(event) + "\n")
            self.events.flush()
            if kind in ("turn_start", "text", "tool", "result", "note") or (kind=="done" and fields.get("err")):
                self.record_display(event)

    def record_display(self, event):
        # Save messages as displayed, never CLI configuration or login data.
        if event["k"] == "turn_start":
            if not event["t"] and not event.get("images"):
                return
            event = dict(k="user",t=event["t"],images=event.get("images",[]))
        elif event["k"] == "done":
            event = dict(k="note",t=event.get("text") or "Turn failed.")
        folder = Path(self.rdir)
        meta = store.read(folder / "display.json", {})
        if not meta:
            origin = store.read(folder / "origin.json", {})
            meta = dict(title=event.get("t","")[:60] or "Chat",dir=origin.get("dir","."),count=0)
        meta["count"] += 1
        append_line(folder / "display.jsonl", event)
        store.write(folder / "display.json", meta)

    def write(self, obj):
        try:
            self.proc.stdin.write(json.dumps(obj) + "\n")
            self.proc.stdin.flush()
        except (BrokenPipeError, ValueError, OSError):
            pass

    def show_limits(self):
        """At the start of a turn, show the limits last heard of. The service sends them only with a reply,
        late in a long one, so a turn starts from what was last kept on disk."""
        # Read from disk at every turn: every process keeps what it hears there, and the five-hour limit
        # may have been heard of since in another chat or with another model.
        if self.model_seen:
            self.limits_seen = kept_limits(os.path.dirname(os.path.dirname(self.limits_file)), self.model_seen) or self.limits_seen
        if self.limits_seen:
            self.emit("limits", **self.limits_seen)

    def keep_limits(self):
        if not runner_current(self.rdir, "claude"):
            return
        try:
            try:
                with open(self.limits_file, encoding="utf-8") as f:
                    kept = json.load(f)
            except (OSError, ValueError):
                kept = {}
            if isinstance(kept, dict) and self.model_seen:
                kept[self.model_seen] = dict(self.limits_seen, at=time.time())  # at: which model was heard of last
                write_json_atomic(self.limits_file, kept)
        except OSError:
            pass

    def meter(self, force=False, first=False):
        """Tell the viewer how many output tokens this turn has used, at most once a second. The first
        count of a turn goes out at once, before any token: it tells the page that this process counts,
        so the horse waits for tokens instead of running as it does for a process from before the meter."""
        if first:
            self.meter_sent = None
        # Thinking uses tokens without sending any text, and text comes in a few large pieces. So while a
        # message is being written the count goes on at the pace of the messages before, a little under it.
        guess = int((time.time() - self.message_started) * self.token_pace * 0.9) if self.message_started else 0
        n = self.turn_tokens + max(self.message_chars // 3, guess)
        if n != self.meter_sent and (force or time.time() - self.meter_at >= 1.0):
            self.meter_sent, self.meter_at = n, time.time()
            self.emit("meter", n=n)

    def flush_deltas(self):
        if self.deltas:
            self.emit("d", t="".join(self.deltas))
            self.deltas = []
        self.last_flush = time.time()

    def answer(self, request_id, response):
        self.write({"type": "control_response", "response": {
            "subtype": "success", "request_id": request_id, "response": response}})

    def handle(self, m):
        self.last_activity = time.time()
        kind = m.get("type")
        if kind == "control_request":
            return self.handle_control(m)
        if kind == "control_response":
            response = m.get("response") or {}
            entry = self.cancels.pop(response.get("request_id"), None)
            cancelled = response.get("subtype") == "success" and (response.get("response") or {}).get("cancelled")
            if entry is not None and not cancelled and entry in self.set_aside:
                # The CLI had taken it already, so Claude gets it with the chosen message after all.
                self.set_aside.remove(entry)
                self.steering.append(entry)
            return None
        if kind == "control_cancel_request":
            request_id = m.get("request_id")
            if self.pending.pop(request_id, None) is not None:
                self.emit("perm_done", id=request_id, behavior="cancelled")
            return None
        if kind == "assistant":
            for block in m.get("message", {}).get("content", []):
                if block.get("type") == "tool_use":
                    self.edits.claude(block.get("name"), block.get("input"))
        if m.get("parent_tool_use_id"):
            return None  # work inside a subagent stays folded away, as in the terminal
        if kind == "stream_event":
            event = m.get("event", {})
            if event.get("type") == "content_block_delta":
                delta = event.get("delta", {})
                if delta.get("type") == "text_delta":
                    self.deltas.append(delta.get("text", ""))
                self.message_chars += len(delta.get("text") or delta.get("thinking") or delta.get("partial_json") or "")
                self.meter()
            elif event.get("type") == "message_start":
                self.message_started = time.time()
            elif event.get("type") == "message_delta":
                # The count of a finished message is exact and replaces the estimate made while it streamed.
                # A message cut short by an interrupt keeps only the few tokens counted at its start, so
                # there the estimate stays where it was if it is higher: the count stops where it stood.
                tokens = (event.get("usage") or {}).get("output_tokens") or 0
                if self.cut_short:
                    tokens = max(tokens, self.message_chars // 3, (self.meter_sent or 0) - self.turn_tokens)
                elif self.message_started and tokens >= 20 and time.time() - self.message_started >= 1:
                    self.token_pace = 0.5 * self.token_pace + 0.5 * tokens / (time.time() - self.message_started)
                self.message_started = None
                self.turn_tokens += tokens
                self.message_chars = 0
                self.meter(force=True)
            return None
        if kind == "rate_limit_event":
            windows = (m.get("rate_limit_info") or {}).get("unifiedWindows") or {}
            limits = {name: w.get("utilization") for name, w in windows.items() if isinstance(w, dict)}
            resets = [w.get("resetsAt") for name, w in windows.items()
                      if isinstance(w, dict) and name.startswith("seven_day") and w.get("resetsAt")]
            if limits:
                # r is when the weekly limit resets, in seconds since the epoch; f when the five-hour one does.
                five = windows.get("five_hour") if isinstance(windows.get("five_hour"), dict) else {}
                self.limits_seen = {"w": limits, "r": max(resets) if resets else None, "f": five.get("resetsAt")}
                self.emit("limits", **self.limits_seen)
                self.keep_limits()
            return None
        if kind == "system" and m.get("permissionMode"):
            self.note_mode(m["permissionMode"])
        if kind == "assistant":
            self.flush_deltas()
            for block in m.get("message", {}).get("content", []):
                if block.get("type") == "text":
                    self.emit("text", t=block.get("text", ""))
                elif block.get("type") == "tool_use":
                    self.open_tools.add(block.get("id"))
                    self.emit("tool", id=block.get("id"), name=block.get("name"),
                              input=clip(block.get("input"), TEXT_CLIP))
        elif kind == "user":
            content = m.get("message", {}).get("content")
            for block in content if isinstance(content, list) else []:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    self.emit("result", id=block.get("tool_use_id"), err=bool(block.get("is_error")),
                              t=clip(text_of(block.get("content")), TEXT_CLIP))
                    self.open_tools.discard(block.get("tool_use_id"))
                    # The CLI passes the messages it holds to Claude together with the tool results.
                    for held in self.steering:
                        self.emit("promoted", id=held["id"])
                        self.keep_meter = False  # read within the turn, which goes on
                    self.steering = []
                    self.put_back()
        elif kind == "system" and m.get("subtype") == "init":
            if m.get("model") and m["model"] != self.model_seen:
                self.model_seen = m["model"]
                self.emit("model", name=m["model"], behind=None)
                self.limits_seen = None  # the limits are those of a model
            self.show_limits()
            if not self.busy:
                # The CLI started a turn by itself: a background task ended, or an addition came too late.
                self.busy = True
                held, self.steering = self.steering, []
                self.emit("turn_start", ids=[h["id"] for h in held], size=self.transcript_size(),
                          t="\n\n".join(h["text"] for h in held if h["text"].strip()),
                          images=[i for h in held for i in h["images"]], keep=self.keep_meter)
                self.keep_meter = False
                self.meter(force=True, first=True)
                self.put_back()
        elif kind == "system" and m.get("subtype") in ("task_started", "task_notification"):
            if m["subtype"] == "task_started":
                self.tasks.add(m.get("task_id"))
            else:
                self.tasks.discard(m.get("task_id"))
            self.emit("tasks", n=len(self.tasks))
        elif kind == "system" and m.get("subtype") == "status":
            # "compacting" while the CLI summarizes a long conversation, which can take minutes; null after.
            if m.get("status") == "compacting" or "compact_result" in m:
                self.emit("status", s=m.get("status"))
        elif kind == "system" and m.get("subtype") == "compact_boundary":
            self.emit("note", t="The earlier conversation was summarized here.")
        elif kind == "result":
            self.flush_deltas()
            self.emit("done", subtype=m.get("subtype"), err=bool(m.get("is_error")),
                      text=clip(m.get("result") or "", TEXT_CLIP) if m.get("is_error") else "",
                      cost=m.get("total_cost_usd"))
            self.busy = False
            self.message_started = None
            self.cut_short = False
            if self.keep_meter:
                self.turn_tokens += self.message_chars // 3  # the stopped message never gave its count
                self.message_chars = 0
            else:
                self.turn_tokens = self.message_chars = 0
                self.meter_sent = None
            self.put_back()
            self.open_tools.clear()
            self.ready_at = time.time() + 0.5  # lets the CLI finish writing the session file
        return None

    def handle_control(self, m):
        request = m.get("request", {})
        request_id = m.get("request_id")
        if request.get("subtype") != "can_use_tool":
            self.write({"type": "control_response", "response": {
                "subtype": "error", "request_id": request_id, "error": "not supported by this viewer"}})
            return
        self.flush_deltas()
        self.edits.claude(request.get("tool_name"), request.get("input"))
        self.pending[request_id] = request
        self.emit("perm", id=request_id, tool=request.get("tool_name"), label=request.get("display_name"),
                  desc=request.get("description"), input=clip(request.get("input"), PERMISSION_CLIP),
                  sugg=request.get("permission_suggestions") or [])

    def handle_inbox(self, message):
        self.last_activity = time.time()
        kind = message.get("kind")
        if kind == "user":
            self.queue_id += 1
            message["id"] = "q%d" % self.queue_id
            if self.busy:
                # Like Enter in the terminal: the CLI holds the message until the running tools finish.
                self.emit("queued", id=message["id"], t=message["text"], now=bool(message.get("now")),
                          images=["f:" + i["file"] for i in message.get("images", [])])
                self.steer(message)
                if message.get("now"):
                    self.step_in()
            else:
                if self.queue:
                    self.emit("queued", id=message["id"], t=message["text"],
                              images=["f:" + i["file"] for i in message.get("images", [])])
                self.queue.append(message)
        elif kind == "sendnow" and self.busy:
            self.step_in(message.get("id"))
        elif kind == "interrupt":
            self.control({"subtype": "interrupt"})
        elif kind == "mode":
            self.set_mode(message.get("mode"))
        elif kind == "shutdown" and not self.stopping:
            self.stopping = True
            self.stop_at = time.time() + 5
            self.proc.terminate()
        elif kind == "perm":
            request = self.pending.pop(message.get("id"), None)
            if request is None:
                return  # already answered, for example from a second window
            if self.interview and request.get("tool_name") != "AskUserQuestion":
                message["behavior"] = "deny"
            if message.get("behavior") == "allow":
                updated = dict(request.get("input") or {})
                if isinstance(message.get("answers"), dict):
                    updated["answers"] = message["answers"]
                response = {"behavior": "allow", "updatedInput": updated}
                if message.get("always") and request.get("permission_suggestions"):
                    # The suggestions are one set, like the terminal's "don't ask again" option.
                    response["updatedPermissions"] = request["permission_suggestions"]
                self.emit("perm_done", id=message["id"], behavior="allow")
            else:
                reason = message.get("message") or "The user rejected this in the viewer."
                response = {"behavior": "deny", "message": str(reason)}
                self.emit("perm_done", id=message["id"], behavior="deny")
            self.answer(message["id"], response)

    def poll_inbox(self):
        try:
            with open(self.inbox_path, "rb") as f:
                f.seek(self.inbox_offset)
                chunk = f.read()
        except OSError:
            return
        for line in chunk.splitlines(keepends=True):
            if not line.endswith(b"\n"):
                break
            self.inbox_offset += len(line)
            try:
                self.handle_inbox(json.loads(line))
            except (ValueError, KeyError, TypeError):
                continue

    def start_next_turn(self):
        store.provider("claude")
        message = self.queue.popleft()
        text = message["text"]
        content, refs = self.content_of(message)
        if self.recap:
            context = json.dumps(self.recap, ensure_ascii=False)
            content.insert(0, {"type":"text", "text":"Earlier template design conversation for context:\n" + context[-60000:]})
            self.recap = []
        if message.get("model") and message["model"] != self.model:
            self.model = message["model"]
            self.control({"subtype": "set_model", "model": self.model})
        self.set_mode(message.get("mode"))
        self.emit("turn_start", ids=message.get("ids") or [message.get("id")], size=self.transcript_size(),
                  t=text, images=refs, keep=self.keep_meter)
        self.keep_meter = False
        self.meter(force=True, first=True)
        self.busy = True
        self.write({"type": "user", "message": {"role": "user", "content": content}})

    def step_in(self, target=None):
        """Have Claude read one waiting message now: the one named, or else the newest. Running commands
        move to the background and keep going, as with Ctrl+Enter in the terminal; with nothing that
        can move, the turn is stopped instead. The other waiting messages are taken out of the CLI's
        queue for the moment, so they keep waiting, and go back in once the chosen one has been read."""
        chosen = [h for h in self.steering if h["id"] == target] if target else self.steering[-1:]
        if not chosen:
            return
        self.keep_meter = True
        for other in [h for h in self.steering if h is not chosen[0]]:
            self.steering.remove(other)
            self.set_aside.append(other)
            self.cancels[self.control({"subtype": "cancel_async_message", "message_uuid": other["uuid"]})] = other
        if self.open_tools:
            self.control({"subtype": "background_tasks"})
            self.step_in_tools = set(self.open_tools)
            self.step_in_tries = 0
            self.step_in_until = time.time() + 1
        else:
            self.control({"subtype": "interrupt"})

    def put_back(self):
        """Give the CLI the messages that step_in set aside. They wait again, in their old order."""
        waiting, self.set_aside = self.set_aside, []
        for entry in waiting:
            self.hand_over(entry)

    def hand_over(self, entry):
        entry["uuid"] = str(uuid.uuid4())
        self.steering.append(entry)
        self.write({"type": "user", "uuid": entry["uuid"], "message": {"role": "user", "content": entry["content"]}})

    def steer(self, message):
        """Hand a message to the CLI during a turn. It reads it when the running tools finish."""
        content, refs = self.content_of(message)
        self.set_mode(message.get("mode"))
        self.hand_over({"id": message["id"], "text": message["text"], "images": refs, "content": content})

    def set_mode(self, mode):
        if self.interview:
            mode = "plan"
        if mode in MODES and mode != self.mode:
            self.mode = mode
            self.control({"subtype": "set_permission_mode", "mode": mode})

    def note_mode(self, reported):
        """The CLI changes mode on its own too, for example when a plan is approved."""
        self.mode = "manual" if reported == "default" else reported
        if self.interview and self.mode != "plan":
            self.set_mode("plan")
        if self.mode != self.mode_seen:
            self.mode_seen = self.mode
            self.emit("mode", name=self.mode)

    def control(self, request):
        if request.get("subtype") == "interrupt":
            self.cut_short = True  # the message being written will not get its real count
        self.control_id += 1
        request_id = "mdview-%d" % self.control_id
        self.write({"type": "control_request", "request_id": request_id, "request": request})
        return request_id

    def transcript_size(self):
        self.transcript = self.transcript or transcript_path(self.sid)
        return file_size(self.transcript) if self.transcript else 0

    def content_of(self, message):
        """The API content blocks of a message, and references the page can show its images by."""
        text = message["text"]
        content, refs = [], []
        for image in message.get("images", []):
            with open(os.path.join(self.rdir, "images", image["file"]), "rb") as f:
                data = base64.b64encode(f.read()).decode()
            content.append({"type": "image", "source": {"type": "base64", "media_type": image["media"], "data": data}})
            refs.append("f:" + image["file"])
        if text.strip():
            content.append({"type": "text", "text": text})
        return content, refs

    def idle_too_long(self):
        limit = PERMISSION_EXIT if self.pending or self.tasks else IDLE_EXIT
        if self.busy and not self.pending:
            return False
        return not self.queue and time.time() - self.last_activity > limit

    def run(self):
        last_beat = last_poll = 0.0
        closing = False
        while True:
            try:
                line = self.lines.get(timeout=POLL / 2)
            except queue.Empty:
                line = ""
            if line is None:
                break
            if line:
                try:
                    message = json.loads(line)
                except ValueError:
                    message = None
                if isinstance(message, dict):
                    self.handle(message)
            now = time.time()
            if self.deltas and now - self.last_flush >= DELTA_FLUSH:
                self.flush_deltas()
            if self.message_started:
                self.meter()
            if now - last_poll >= POLL:
                last_poll = now
                self.poll_inbox()
                if self.design and (Path(self.rdir) / "shutdown").exists():
                    self.queue.clear()
                    self.handle_inbox({"kind": "shutdown"})
            if not self.busy and self.queue and now >= self.ready_at:
                if not store.connected("claude") or not runner_current(self.rdir, "claude"):
                    self.queue.clear()
                    self.stopping = True
                    self.emit("note", t="Assistant disconnected. Queued requests were cancelled.")
                    self.proc.terminate()
                else:
                    self.start_next_turn()
            if now - last_beat >= HEARTBEAT:
                last_beat = now
                try:
                    os.utime(self.claim, None)
                except OSError:
                    pass
            if self.step_in_until and now >= self.step_in_until:
                if not self.step_in_tools & self.open_tools:
                    self.step_in_until = 0.0
                elif self.step_in_tries < 6:
                    # The command may not have started yet when the first request arrived, so ask again.
                    self.step_in_tries += 1
                    self.step_in_until = now + 1
                    self.control({"subtype": "background_tasks"})
                else:  # a tool that cannot move to the background
                    self.step_in_until = 0.0
                    self.control({"subtype": "interrupt"})
            if self.stopping and now >= self.stop_at:
                self.proc.kill()
                break
            if not closing and self.idle_too_long():
                closing = True
                self.proc.stdin.close()
        self.flush_deltas()
        code = 0 if self.stopping and self.proc.wait() is not None else self.proc.wait()
        detail = ""
        if code != 0:
            try:
                with open(self.stderr, encoding="utf-8", errors="replace") as f:
                    detail = f.read()[-800:]
            except OSError:
                pass
        self.emit("exit", code=code, detail=detail, stopped=self.stopping)
        try:
            os.remove(self.claim)
        except OSError:
            pass


def dispatch(root, request, sid, operation):
    if sid and (store.pending_design(sid) or (request.get("design") and sid not in store.design_ids())):
        return dict(ok=False, error="design_finished")
    trashed = bool(sid and sid in trash_records(root))
    if trashed and request["op"] not in ("load", "image"):
        return dict(ok=False, error="trashed")
    result = dispatch_session(root, request, sid, operation)
    if trashed and request["op"] == "load" and result.get("ok"):
        if result.get("new"):
            return dict(ok=False, error="not_found")
        result.update(trashed=True, live=False, recent=False)
    return result


def dispatch_session(root, request, sid, operation):
    if request["op"] == "send" and request.get("kind") not in ("interrupt", "shutdown"):
        provider = "codex" if sid.startswith(codex_chat.PREFIX) else "claude"
        interview = store.is_interview(sid)
        if interview:
            if request.get("kind") in ("mode", "user"):
                if request.get("mode") != "plan" or request.get("implement"):
                    return dict(ok=False, error="plan_only")
            if request.get("kind") == "perm":
                request.pop("always", None)
                if provider == "codex" and request.get("behavior") in ("allow", "similar"):
                    return dict(ok=False, error="plan_only")
        changed = store.settings().get(provider + "ChangedAt", 0)
        if request.get("connection", 0) != changed:
            return dict(ok=False, error="account_changed")
        folder = run_dir(root, sid)
        if runner_alive(folder) and not runner_current(folder, provider):
            return dict(ok=False, error="previous_account")
        if request.get("startInterview") and request.get("kind") == "user":
            # User sends are serialized across windows. A retry after a lost reply
            # must not queue the entire interview prompt as another turn.
            if not interview or request.get("images") or request.get("files"):
                return dict(ok=False, error="invalid_interview")
            existing = ((Path(folder) / "codex.json").exists() if provider == "codex"
                        else transcript_path(sid) or (Path(folder) / "display.json").exists())
            if existing or runner_alive(folder):
                return dict(ok=False, error="interview_started")
        store.provider(provider)
    if sid.startswith(codex_chat.PREFIX) and request["op"] in ("load", "send"):
        return codex_chat.rpc(sys.modules[__name__], root, request)
    else:
        if sid and not sid.startswith(codex_chat.PREFIX):
            path = transcript_path(sid)
            if path:
                cwd = session_start_dir(path, scan_session(path, None)["cwds"])
                if not cwd or os.path.commonpath([root, os.path.realpath(cwd)]) != root:
                    if request["op"] == "load":
                        saved = saved_display(run_dir(root,sid),max(1,min(int(request.get("limit",400)),20000)))
                        if saved:
                            return saved
                    raise ValueError("Session outside this workspace.")
                if request["op"] == "load":
                    return dict(operation(root, request), dir=os.path.relpath(os.path.realpath(cwd), root))
        return operation(root, request)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", required=True)
    ap.add_argument("--runner")
    ap.add_argument("--cwd")
    ap.add_argument("--resume", action="store_true")
    args = ap.parse_args()
    root = os.path.realpath(args.root)
    if store.workspace(os.environ["MDVIEW_WORKSPACE"])["root"] != root:
        raise ValueError("The workspace location changed. Reopen this window.")
    os.umask(0o077)
    if args.runner:
        sid = valid_sid(args.runner)
        try:
            if store.pending_design(sid):
                (Path(run_dir(root, sid)) / "runner.json").unlink(missing_ok=True)
                return
            if sid.startswith(codex_chat.PREFIX):
                codex_chat.run(sys.modules[__name__], root, args.runner)
            else:
                Runner(root, sid, args.cwd, args.resume).run()
        finally:
            if store.pending_design(args.runner):
                with codex_chat.lock(store.state()):
                    design.collect()
        return
    try:
        request = json.loads(sys.stdin.readline())
        if request["op"] == "cleanup":
            with codex_chat.lock(store.state()):
                design.collect()
                print(json.dumps(clean_trash(root)))
            return
        operation = {"list": op_list, "load": op_load, "follow": op_follow, "send": op_send,
                     "image": op_image}[request["op"]]
        sid = valid_sid(request["sid"]) if request["op"] != "list" else ""
        if request["op"] == "list" or (request["op"] == "send" and request.get("kind") in
                                       ("trash", "restore", "purge", "rename", "user")):
            # Serialize the live check with starting either CLI from another tab.
            with codex_chat.lock(store.state()):
                if request["op"] == "list":
                    design.collect()
                    clean_trash(root)
                    result = op_list(root, request)
                elif request["kind"] == "user":
                    result = dispatch(root, request, sid, operation)
                else:
                    result = update_chat(root, request, sid)
        else:
            result = dispatch(root, request, sid, operation)
        # Apply display titles only at the viewer boundary. Keep original titles
        # available for reset, including titles inferred from Claude transcripts.
        if request["op"] in ("list", "load") and result.get("ok"):
            titles = chat_titles(root)
            if request["op"] == "list":
                for session in result["sessions"]:
                    session["title"] = titles.get(session["id"], session["title"])
            elif sid in titles:
                result["title"] = titles[sid]
    except BrokenPipeError:
        os._exit(0)
    except (ValueError, KeyError, TypeError, OSError) as e:
        result = {"ok": False, "error": "bad_request", "detail": str(e)}
    if result is not None:
        print(json.dumps(result))


if __name__ == "__main__":
    main()
