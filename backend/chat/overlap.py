"""Report overlapping edits in this workspace without locking user files."""
import json
from pathlib import Path
import codex_chat


def writers(api, folder):
    runs = api.store.state() / "runs"
    for path in runs.glob("*/writer.json"):
        if not api.runner_alive(path.parent) or path.is_symlink() or path.parent.is_symlink():
            continue
        try:
            record = json.loads(path.read_text())
            sid = api.valid_sid(path.parent.name)
            provider = "Codex" if sid.startswith(codex_chat.PREFIX) else "Claude"
            yield path.parent, record, provider
        except (OSError, ValueError, TypeError):
            continue


class TurnEdits:
    """Share edit targets until the turn ends, even between consecutive tool calls."""
    def __init__(self, api, root, runner, cwd, emit):
        self.api, self.runner, self.cwd, self.emit = api, Path(runner), Path(cwd), emit
        self.folder = Path(root)
        self.paths = set()
        self.writable = True

    def reset(self, writable=True):
        self.paths.clear()
        self.writable = writable
        self.update([])

    def claude(self, name, args):
        if isinstance(args, dict) and name in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
            self.update([args.get("file_path"), args.get("notebook_path")])

    def codex(self, changes):
        paths = []
        for change in changes or []:
            if isinstance(change, dict):
                paths.append(change.get("path"))
                kind = change.get("kind")
                if isinstance(kind, dict):
                    paths.append(kind.get("move_path") or kind.get("movePath"))
        if paths:
            self.update(paths)

    def update(self, paths):
        if not self.folder or (paths and not self.writable):
            return
        targets = set()
        for path in paths:
            if isinstance(path, str) and path:
                try:
                    targets.add(str((self.cwd / path).resolve().relative_to(self.folder)))
                except (ValueError, OSError, RuntimeError):
                    continue
        new = targets - self.paths
        if paths and not new:
            return
        shared = self.api.store.state()
        marker = self.runner / "writer.json"
        if shared.is_symlink() or (shared / "coordination").is_symlink():
            return
        warnings = []
        try:
            with codex_chat.lock(shared / "coordination"):
                if not self.writable:
                    marker.unlink(missing_ok=True)
                    return
                if new:
                    for runner, record, provider in writers(self.api, self.folder):
                        if runner == self.runner:
                            continue
                        for path in sorted(new.intersection(record.get("paths", []))):
                            warnings.append(f"Edit conflict · Another {provider} session also targeted {path} this turn. Check the diff before continuing.")
                self.paths.update(new)
                self.api.write_json_atomic(marker, dict(project=self.folder.name,
                    paths=sorted(self.paths)))
        except (OSError, TypeError):
            self.emit("note", t="File overlap monitoring unavailable.")
        for warning in warnings:
            self.emit("conflict", t=warning)
