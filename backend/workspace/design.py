"""Temporary design chats. Only the native setup flow can register or retire one."""
import contextlib
import shutil
import time
import uuid

from workspace import store

WIZARD = ("codex", "claude")


def begin(req):
    provider = req["provider"]
    if provider not in WIZARD or not store.connected(provider):
        raise ValueError("Connect an assistant to start the interview.")
    key = provider
    if req["op"] == "designSession":
        if req["mode"] not in ("plan", "chat"):
            raise ValueError("Invalid setup mode.")
        key = ("default" if req.get("editDefault") else "workspace") + "-" + req["mode"] + "-" + provider
    data = store.state()
    with store.locked(data, "lock"):
        path = data / "interviews.json"
        sessions = store.read(path, {})
        history = sessions.setdefault(key, [])
        if req.get("restart") is True or not history:
            prefix = "c0de0001" if provider == "codex" else "00ab0001"
            history.append(prefix + str(uuid.uuid4())[8:])
            store.write(path, sessions)
        return dict(sid=history[-1])


def finish(sid):
    """Commit the cleanup intent after a successful apply/save, under the chat send lock."""
    data = store.state()
    with store.locked(data, "lock"):
        path = data / "interviews.json"
        sessions = store.read(path, {})
        source = next((k for k, ids in sessions.items() if k != "pending" and sid in ids), None)
        if source is None:
            return
        # The wizard allows switching providers and starting over during one design.
        # Independent default/shortcut conversations have their own lifetimes.
        keys = WIZARD if source in WIZARD else (source,)
        pending = sessions.setdefault("pending", [])
        for key in keys:
            pending.extend(sessions.pop(key, []))
        store.write(path, sessions)
        collect()


def collect():
    """Caller holds the workspace chat lock. Retry unfinished cleanup after runner exit or relaunch."""
    data = store.state()
    path = data / "interviews.json"
    sessions = store.read(path, {})
    pending = sessions.get("pending", [])
    if not pending:
        return
    for sid in pending.copy():
        try:
            if (not isinstance(sid, str) or not sid.startswith(("c0de0001-", "00ab0001-"))
                    or str(uuid.UUID(sid)) != sid):
                continue
            run, uploads = (data / name / sid for name in ("runs", "uploads"))
            if any(folder.resolve() != folder for folder in (run, uploads)):
                continue
            claim = run / "runner.json"
            if claim.exists() and time.time() - claim.lstat().st_mtime < 30:
                # Use the runners' own shutdown mechanism. Never delete under a writer.
                for flag in ("shutdown", "stop"):
                    with contextlib.suppress(FileExistsError):
                        (run / flag).touch(exist_ok=False, mode=0o600)
                continue
            for name in ("titles.json", "trash.json", "index.json"):
                cached = store.read(data / name, {})
                records = cached.get("sessions", {}) if name == "index.json" else cached
                if sid in records:
                    del records[sid]
                    store.write(data / name, cached)
            with store.locked(data):
                prefs = data / "preferences.json"
                values = store.read(prefs, {})
                kept = {k: v for k, v in values.items() if store.chat_preference_owner(k) != sid}
                if len(kept) != len(values):
                    store.write(prefs, kept)
            for folder in (uploads, run):
                if folder.is_dir():
                    shutil.rmtree(folder)
            pending.remove(sid)
        except (OSError, RuntimeError, ValueError):
            continue
    if not pending:
        sessions.pop("pending")
    if sessions:
        store.write(path, sessions)
    else:
        path.unlink(missing_ok=True)
