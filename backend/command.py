"""One-shot native control plane. Never expose these operations on the HTTP listener."""
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
from workspace import store, tools
from git import source
from research import layout
from documents import files

MODES = {"codexMode": ["plan", "read-only", "workspace-write", "auto-review"],
         "claudeMode": ["manual", "plan", "acceptEdits", "auto"]}


def info():
    prefs = store.settings()
    providers = []
    for tool in ("codex", "claude", "gh", "git"):
        try:
            exe = store.executable(tool)
            if exe == "/usr/bin/git" and subprocess.run(["/usr/bin/xcode-select", "-p"], capture_output=True).returncode:
                exe = ""
        except ValueError:
            exe = ""
        providers.append(dict(name=tool, path=exe, enabled=bool(exe and prefs.get(tool + "Enabled"))))
    return dict(recent=store.workspaces(), tools=providers, language=prefs.get("language",""),
                setupComplete=prefs.get("setupComplete") is True, settings={k: str(prefs[k]) for k in
                [*MODES, "codexModel", "claudeModel"] if k in prefs},
                structure=prefs.get("structure", layout.builtin()), builtin=layout.builtin())


def perform(req):
    op = req["op"]
    if op == "info":
        return info()
    if op == "configure":
        values = req["values"]
        for k, value in values.items():
            if k == "language" and value in ("en", "ko"):
                continue
            if k == "setupComplete" and type(value) is bool:
                continue
            if k in MODES and value in MODES[k]:
                continue
            if k in ("codexModel", "claudeModel") and isinstance(value, str) and len(value) <= 128:
                continue
            raise ValueError("Invalid default setting.")
        if "language" in values:
            # A reset follows the chosen UI language. A custom layout is kept verbatim.
            if store.settings().get("structure") == layout.builtin():
                values["structure"] = layout.builtin(values["language"])
        store.configure(**values)
        return {}
    if op == "interview":
        return dict(prompt=layout.assistant_prompt(store.settings().get("structure",layout.builtin())))
    if op == "tool":
        return tools.action(req)
    if op == "default":
        store.configure(structure=layout.validate(req["layout"]))
        return {}
    if op in ("open", "reconnect"):
        return store.register(req["path"], req.get("id") if op == "reconnect" else None)
    if op in ("new", "clone", "checkFolder"):
        parent = Path(req["parent"]).resolve(strict=True)
        root = parent / layout.name(req["name"])
        if parent == store.support() or store.support() in parent.parents:
            raise ValueError("Choose a different location.")
        if not parent.is_dir() or not os.access(parent,os.W_OK | os.X_OK):
            raise ValueError("Choose a folder where you can create files.")
        if root.exists() or root.is_symlink():
            raise ValueError("This name is already taken. Choose another name or use the existing folder.")
        if op == "checkFolder":
            return dict(path=str(root))
        if op == "clone":
            source.clone(root, req["url"])
            return store.register(root)
        root.mkdir()
        entry = store.register(root)
        # Only a newly created, empty directory starts trusted.
        return store.trust(entry["id"], True)
    wid = req["id"]
    if op == "trust":
        return store.trust(wid, req["enabled"])
    if op == "hideRecent":
        store.hide_recent(wid)
        return {}
    entry = store.workspace(wid, trusted=op in ("git", "interviewSession"))
    os.environ["MDVIEW_WORKSPACE"] = wid
    data = store.data_for(wid)
    root = Path(entry["root"])
    if op == "document":
        return dict(url=files.create(root,req["path"]))
    if op == "storage":
        return dict(path=str(data), size=sum(f.stat().st_size for f in data.rglob("*")
                                              if not f.is_symlink() and f.is_file()))
    if op == "git":
        with store.locked(data / "source"):
            return source.action(root, req)
    with store.locked(data / "research"):
        if op == "interviewSession":
            provider = req.get("provider")
            if provider not in ("codex","claude") or not store.connected(provider):
                raise ValueError("Connect an assistant to start the interview.")
            path = data / "interviews.json"
            sessions = store.read(path, {})
            history = sessions.setdefault(provider, [])
            if req.get("restart") is True or not history:
                sid = str(uuid.uuid4())
                history.append(("c0de0001" if provider == "codex" else "00ab0001") + sid[8:])
                store.write(path, sessions)
            return dict(sid=history[-1])
        current = store.read(data / "layout.json", None)
        if op == "projects":
            candidate = None
            if not current:
                try:
                    source_path = layout.safe(root, "templates/structure.json")
                    if source_path.is_file():
                        candidate = layout.validate(layout.read_text(source_path))
                except (ValueError, OSError, RuntimeError):
                    pass
            return dict(structure=current, candidate=candidate, items=layout.projects(root, current) if current else [])
        if op in ("preview", "apply"):
            changes = layout.set_layout(root, data, req["layout"])
            if op == "apply":
                if req.get("expected") != changes:
                    raise ValueError("The workspace changed. Preview the structure again.")
                layout.set_layout(root, data, req["layout"], apply=True)
            elif "Create  README.md" in changes:
                return dict(changes=changes, readme=layout.contents(layout.validate(req["layout"]))["README.md"])
            return dict(changes=changes)
        if op == "project" and current:
            layout.change(root, layout.validate(current), req["action"], req["name"], req.get("newName", ""))
            return {}
    raise ValueError("Set up the research workspace first.")


if __name__ == "__main__":
    os.umask(0o077)
    store.local_dir(store.support())
    try:
        result = perform(json.load(sys.stdin))
        print(json.dumps({"result": result}))
    except subprocess.TimeoutExpired:
        print(json.dumps({"error": "The operation timed out. Check your connection and refresh before retrying."}))
    except subprocess.CalledProcessError:
        print(json.dumps({"error": "Could not complete setup. Check the installation and network connection."}))
    except (KeyError, ValueError, TypeError, OSError, RuntimeError) as exc:
        print(json.dumps({"error": str(exc)}))
