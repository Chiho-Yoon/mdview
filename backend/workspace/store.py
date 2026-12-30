"""A workspace is a local directory identity, never a file supplied by a checkout."""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import re
import tempfile
import uuid


def support():
    return Path(os.environ.get("MDVIEW_SUPPORT") or Path.home() / "Library/Application Support/MDView").resolve()


def local_dir(path):
    if path.is_symlink() or path.resolve() != path.absolute():
        raise ValueError("Unexpected link in application data.")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


@contextlib.contextmanager
def locked(path, filename=".lock"):
    with (local_dir(path) / filename).open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def read(path, default):
    if path.is_symlink():
        raise ValueError("Unexpected configuration link.")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def write(path, value):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as out:
        json.dump(value, out, ensure_ascii=False, indent=2)
        out.write("\n")
    os.replace(out.name, path)


def settings():
    return read(support() / "settings.json", {})


def configure(**updates):
    with locked(support()):
        current = settings()
        current.update(updates)
        write(support() / "settings.json", current)
        return current


def workspaces():
    return read(support() / "workspaces.json", [])


def identity(root):
    st = root.stat()
    if not root.is_dir() or not os.access(root, os.R_OK | os.X_OK):
        raise ValueError("Choose a readable folder.")
    return [st.st_dev, st.st_ino, getattr(st, "st_birthtime", 0)]


def data_for(wid):
    if not re.fullmatch(r"[a-f0-9]{32}", wid):
        raise ValueError("Invalid workspace ID.")
    return local_dir(support() / "workspaces" / wid)


def register(path, reconnect=None):
    root = Path(path).expanduser().resolve(strict=True)
    if root == Path("/") or root == support() or support() in root.parents:
        raise ValueError("Choose a project folder outside mdview application data.")
    ident = identity(root)
    with locked(support()):
        entries = workspaces()
        same = next((w for w in entries if w["identity"] == ident), None)
        if reconnect and (not same or same["id"] != reconnect):
            raise ValueError("This is a different directory. Open it as a new workspace to keep conversations separate.")
        entry = same or dict(id=uuid.uuid4().hex, identity=ident, trusted=False)
        entry.pop("hidden", None)
        if entry.get("root") != str(root):
            entry.update(root=str(root), trusted=False)
        data_for(entry["id"])
        write(support() / "workspaces.json", [entry] + [w for w in entries if w != entry])
        return entry


def workspace(wid, trusted=False):
    entry = next((w for w in workspaces() if w["id"] == wid), None)
    if not entry:
        raise ValueError("Open this workspace again.")
    root = Path(entry["root"])
    if root.resolve() != root or identity(root) != entry["identity"]:
        raise ValueError("The folder moved or was replaced. Reconnect it in Settings.")
    if trusted and not entry["trusted"]:
        raise ValueError("Trust this folder before using AI or Git.")
    return entry


def trust(wid, enabled):
    with locked(support()):
        entry = workspace(wid)
        entry["trusted"] = enabled is True
        write(support() / "workspaces.json", [entry if w["id"] == wid else w for w in workspaces()])
    return entry


def hide_recent(wid):
    with locked(support()):
        entries = workspaces()
        for item in entries:
            if item["id"] == wid:
                item["hidden"] = True
                break
        else:
            raise ValueError("Unknown workspace.")
        write(support() / "workspaces.json", entries)


def state():
    return data_for(os.environ["MDVIEW_WORKSPACE"])


def is_interview(sid):
    sessions = read(state() / "interviews.json", {})
    return any(sid in sessions.get(provider, []) for provider in ("codex", "claude"))


def chat_preference_owner(key):
    # Shared model defaults have no suffix. Chat mode, model and effort belong
    # only to the view that is opening the corresponding conversation.
    match = re.match(r"mdview-(?:chat-mode|chat-model-(?:Codex|Claude)|tuning)-([0-9a-f-]{36})(?:-|$)", key)
    return match[1] if match else ""


def design_ids():
    return {sid for history in read(state() / "interviews.json", {}).values() for sid in history}


def pending_design(sid):
    return sid in read(state() / "interviews.json", {}).get("pending", [])


def connected(name):
    """Called even from long-lived chat processes. Recheck on each request."""
    try:
        entry = workspace(os.environ["MDVIEW_WORKSPACE"], trusted=True)
        return bool(entry and settings().get(name + "Enabled"))
    except (KeyError, ValueError, OSError):
        return False


def executable(name):
    import shutil
    if name not in ("claude", "codex", "git", "gh"):
        raise ValueError("Unknown tool.")
    path = settings().get(name + "Path") or shutil.which(name)
    if not path or not os.path.isabs(path) or not os.access(path, os.X_OK) or not Path(path).is_file():
        raise ValueError(f"Set up {name} in Settings first.")
    return path


def provider(name):
    if not connected(name):
        raise ValueError("Trust this folder and connect the assistant in Settings first.")
    return executable(name)
