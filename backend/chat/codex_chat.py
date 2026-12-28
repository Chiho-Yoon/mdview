"""Local Codex app-server adapter for the mdview JSON/SSE protocol."""
import contextlib
import fcntl
import hmac
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid

import codex_approvals

PREFIX = "c0de0001-"


@contextlib.contextmanager
def lock(folder):
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (folder / "lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def metadata(folder):
    path = folder / "codex.json"
    return json.loads(path.read_text()) if path.exists() else {}


def desktop_home():
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").resolve()


def prepare_home(store, folder, sid):
    """Called only in a dedicated runner. The CLI login is shared, its history is not."""
    base = desktop_home()
    parent = folder if sid in store.design_ids() else store.state()
    home = store.local_dir(parent / "codex")
    if base == home:
        raise ValueError("Unexpected Codex home.")
    # Keep the user's CLI policies and login in place. No token reads or copies.
    # Never link databases, transcripts, caches or the desktop's session index.
    shared = ("auth.json", "auth.json.lock", "auth.lock", "config.toml",
              "AGENTS.md", "rules", "hooks.json", "skills", "plugins")
    for name in shared:
        source, target = base / name, home / name
        if source.exists():
            try:
                target.symlink_to(source, target_is_directory=source.is_dir())
            except FileExistsError:
                if not target.is_symlink() or target.readlink() != source:
                    raise ValueError("Unexpected file in private Codex home.")
    if (home / "auth.json").is_file() and not (home / "auth.json").is_symlink():
        raise ValueError("Unexpected credentials in private Codex home.")
    for entry in home.iterdir():
        if entry.is_symlink() and (entry.name not in shared or entry.readlink() != base / entry.name):
            raise ValueError("Unexpected link in private Codex home.")
    os.environ["CODEX_HOME"] = str(home)
    os.environ["CODEX_SQLITE_HOME"] = str(home)


def sessions(api, root, req):
    target = Path(api.safe_dir(root, req.get("dir", "")))
    for path in (api.store.state() / "runs").glob(PREFIX + "*/codex.json"):
        folder = path.parent
        try:
            meta = metadata(folder)
            cwd = Path(root, meta["dir"]).resolve()
            if target != cwd and target not in cwd.parents:
                continue
            yield dict(id=folder.name, title=meta["title"], time=path.stat().st_mtime,
                       count=meta["count"], live=api.runner_alive(folder), provider="Codex")
        except (OSError, KeyError, ValueError):
            continue


def codex_limits(snapshot):
    """Map the actual window lengths to the viewer's fractions and Unix reset times."""
    if not isinstance(snapshot, dict) or snapshot.get("limit_id") not in (None, "codex"):
        return None
    limits = {"w": {}}
    for key in ("primary", "secondary"):
        window = snapshot.get(key)
        if not isinstance(window, dict):
            continue
        minutes = window.get("window_minutes")
        used = window.get("used_percent")
        if minutes not in (300, 10080) or not isinstance(used, (int, float)) or not 0 <= used <= 100:
            continue
        name, reset = ("five_hour", "f") if minutes == 300 else ("seven_day", "r")
        limits["w"][name] = used / 100
        if isinstance(window.get("resets_at"), (int, float)):
            limits[reset] = window["resets_at"]
    return limits if limits["w"] else None


class TurnMeter:
    """Tail only this Codex thread. The JSONL file may appear after thread.started."""

    def __init__(self, thread=None):
        self.path = None
        self.offset = 0
        self.previous = None
        self.count = None
        self.limits = None
        if thread:
            self.path = self.locate(str(uuid.UUID(thread)))
            if self.path:
                # A limit update may repeat the last sample of the previous turn.
                # Seed the baseline from a bounded tail before starting exec.
                with contextlib.suppress(OSError), self.path.open("rb") as stream:
                    self.offset = stream.seek(0, os.SEEK_END)
                    stream.seek(max(0, self.offset - 65536))
                    for line in reversed(stream.readlines()):
                        self.read_sample(line)
                        if self.previous is not None:
                            break
                self.count = self.limits = None

    @staticmethod
    def locate(thread):
        home = desktop_home()
        with contextlib.suppress(OSError):
            return next((home / "sessions").glob("*/*/*/rollout-*-" + thread + ".jsonl"), None)

    def read_sample(self, line):
        if b'"token_count"' not in line[:256]:
            return
        with contextlib.suppress(ValueError, AttributeError):
            record = json.loads(line)
            payload = record.get("payload") or {}
            if record.get("type") == "event_msg" and payload.get("type") == "token_count":
                self.consume(payload)

    def consume(self, payload):
        limits = codex_limits(payload.get("rate_limits"))
        if limits:
            self.limits = limits
        info = payload.get("info") or {}
        total = (info.get("total_token_usage") or {}).get("output_tokens")
        last = (info.get("last_token_usage") or {}).get("output_tokens")
        if not isinstance(total, int) or total < 0:
            return
        # The first sample can already include earlier turns. Reasoning is included
        # in output_tokens. Repeated snapshots must contribute zero.
        if self.previous is None or total < self.previous:
            if not isinstance(last, int) or not 0 <= last <= total:
                return
            delta = last
        else:
            delta = total - self.previous
        self.previous = total
        self.count = (self.count or 0) + delta

    def poll(self, thread, emit):
        if not thread:
            return
        self.path = self.path or self.locate(thread)
        if not self.path:
            return
        before, limits = self.count, self.limits
        try:
            with self.path.open("rb") as stream:
                stream.seek(self.offset)
                for line in stream:
                    if not line.endswith(b"\n"):
                        break
                    self.offset += len(line)
                    self.read_sample(line)
        except OSError:
            return
        if self.count != before:
            emit("meter", n=self.count)
        if self.limits != limits:
            emit("limits", **self.limits)


def bubble(msg):
    return dict(t=msg["text"], images=["f:"+p for p in msg["pics"]])


class Inbox:
    """All queue mutations and the idle/next-turn decision share the session lock."""

    def __init__(self, api, folder, key, generation=None):
        self.key, self.generation = key, generation
        self.api, self.folder = api, folder
        self.path = folder / "queue.json"
        self.events = folder / "events.jsonl"
        self.questions = folder / "questions.json"

    def tag(self, state):
        # The queue lives in a writable workspace and includes future permissions.
        return codex_approvals.signature(self.key, "queue:"+self.folder.name, json.dumps(state, sort_keys=True))

    def read(self):
        state = json.loads(self.path.read_text())
        tag = state.pop("tag", "")
        if not hmac.compare_digest(self.tag(state), tag) or (
                self.generation and state.get("generation") != self.generation):
            raise ValueError("Queue verification failed. Stop the turn and reload the chat.")
        return state

    def save(self, state):
        self.api.write_json_atomic(self.path, dict(state, tag=self.tag(state)))

    def pending_questions(self):
        if not self.questions.exists():
            return {}
        return json.loads(self.questions.read_text())

    def resolve_questions(self, answer=None):
        pending = self.pending_questions()
        for ident in list(pending):
            if answer is None or answer == ident:
                self.emit("perm_done", id=ident, behavior="answer" if answer else "cancelled")
                del pending[ident]
        if pending:
            self.api.write_json_atomic(self.questions, pending)
        else:
            self.questions.unlink(missing_ok=True)

    def emit(self, kind, **fields):
        if kind == "question":
            # A turn may finish before the app polls. Keep the card actionable after exit.
            pending = self.pending_questions()
            pending[fields["id"]] = time.time()
            self.api.write_json_atomic(self.questions, pending)
        self.api.append_line(self.events, dict(k=kind, **fields))

    def enqueue(self, msg, now):
        state = self.read()
        msg["id"] = uuid.uuid4().hex
        msg["now"] = bool(now and msg["mode"] == state["mode"])
        state["waiting"].append(msg)
        self.save(state)
        self.emit("queued", id=msg["id"], now=msg["now"], **bubble(msg))
        return dict(ok=True, queued=True, steering=msg["now"], id=msg["id"])

    def promote(self, ident):
        state = self.read()
        for msg in state["waiting"]:
            if msg["id"] == ident:
                if msg["mode"] != state["mode"]:
                    return dict(ok=False, error="different_mode")
                msg["now"] = True
                self.save(state)
                return dict(ok=True)
        return dict(ok=False, error="already_sent")

    def next_steer(self):
        with lock(self.folder):
            state = self.read()
            for msg in state["waiting"]:
                if msg["now"]:
                    return msg
        return None

    def resolve(self, ident, outcome):
        with lock(self.folder):
            state = self.read()
            for msg in state["waiting"]:
                if msg["id"] != ident:
                    continue
                if outcome == "rejected":
                    msg["now"] = False
                    self.emit("deferred", id=ident)
                else:
                    state["waiting"].remove(msg)
                    self.emit(outcome, id=ident)
                self.save(state)
                return


def rpc(api, root, req):
    sid = api.valid_sid(req["sid"])
    folder = Path(api.run_dir(root, sid))
    events = folder / "events.jsonl"
    if req["op"] == "load" and not folder.exists():
        # An old web view may still be polling after a design was removed.
        return dict(ok=True, title="", new=True, dir=None, items=[], omitted=0,
                    live=False, offset=0, limits=None, archived=False, legacy=False)
    with lock(folder):
        meta = metadata(folder)
        live = api.runner_alive(folder)
        legacy = bool((live or meta.get("thread")) and not meta.get("privateHome"))
        if req["op"] == "load":
            limit = max(1, min(int(req.get("limit", 400)), 20000))
            items = []
            partials = {}
            queue_start = 0
            limits = None
            offset = 0
            if events.exists():
                with events.open("rb") as stream:
                    for line in stream:
                        if not line.endswith(b"\n"):
                            break
                        offset += len(line)
                        event = json.loads(line)
                        if event["k"] == "limits":
                            limits = event
                        elif event["k"] != "exit":
                            # Preserve byte offsets for SSE, but count one message per
                            # item on reload, even after hundreds of streamed chunks.
                            kind = event["k"]
                            if kind in ("turn_start", "done"):
                                partials.clear()
                            if kind in ("d", "text") and "id" in event:
                                ident = event["id"]
                                if ident in partials:
                                    if kind == "d":
                                        partials[ident]["t"] += event["t"]
                                    else:
                                        partials.pop(ident).update(event)
                                    continue
                                if kind == "d":
                                    partials[ident] = event
                            items.append(event)
                        else:
                            queue_start = len(items)
            if not live and items and items[-1]["k"] != "done":
                items.append(dict(k="done", err=True, text="Previous turn interrupted."))
            start = max(0, len(items)-limit)
            # A pending bubble may have been queued several turns before this one.
            if live and any(e["k"] == "queued" for e in items[queue_start:start]):
                start = queue_start
            while start and items[start]["k"] != "turn_start":
                start -= 1
            return dict(ok=True, title=meta.get("title", ""), new=not meta, dir=meta.get("dir"),
                        items=items[start:], omitted=start, live=live, offset=offset, limits=limits,
                        archived=legacy, legacy=legacy)
        key = req.get("_approval_key") or uuid.uuid4().hex
        inbox = Inbox(api, folder, key)
        kind = req["kind"]
        if kind == "perm":
            if not live or (folder / "stop").exists():
                return dict(ok=False, error="not_running")
            return codex_approvals.answer(api, folder, req)
        if kind in ("interrupt", "shutdown"):
            if live:
                if kind == "shutdown":
                    (folder / "shutdown").touch()
                (folder / "stop").touch()
            return dict(ok=live, error=None if live else "not_running")
        if legacy:
            return dict(ok=False, error="legacy_thread")
        if live and req.get("implement"):
            return dict(ok=False, error="busy")
        if live and (not inbox.path.exists() or (folder / "shutdown").exists()):
            return dict(ok=False, error="Runner is shutting down or needs a restart.")
        if kind == "sendnow":
            return inbox.promote(req.get("id")) if live else dict(ok=False, error="not_running")
        if kind != "user":
            raise ValueError("Unsupported Codex operation")
        api.store.provider("codex")
        cwd = api.safe_dir(root, meta.get("dir", req.get("dir", "")))
        model = req.get("model", "default")
        if not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}", model):
            raise ValueError("Invalid model ID")
        effort, fast = req.get("effort"), req.get("fast")
        if effort is not None and effort not in ("none", "minimal", "low", "medium", "high",
                                                  "xhigh", "max", "ultra", "persistent"):
            raise ValueError("Invalid effort")
        if fast is not None and not isinstance(fast, bool):
            raise ValueError("Invalid fast setting")
        mode = req.get("mode", "read-only")
        if not isinstance(mode, str) or mode not in codex_approvals.MODES:
            raise ValueError("Unknown sandbox mode")
        images = api.decode_images(req.get("images"))
        files = api.decode_files(req.get("files"))
        text = req.get("text", "")
        if not isinstance(text, str) or not (text.strip() or images or files):
            raise ValueError("Empty message")
        if files:
            text = "\n".join([text] + api.store_files(root, sid, files)).strip()
        pics = [im["file"] for im in api.store_images(folder, images)]
        if not meta:
            meta = dict(dir=os.path.relpath(cwd, root), title=text[:65] or "Image", count=0)
        meta["privateHome"] = True
        msg = dict(text=text, pics=pics, mode=mode, model=model, effort=effort, fast=fast)
        offset = api.file_size(events)
        answer = req.get("answerTo")
        if answer is not None and (not isinstance(answer, str) or answer not in inbox.pending_questions()):
            return dict(ok=False, error="closed")
        if live:
            result = inbox.enqueue(msg, req.get("now"))
            inbox.resolve_questions(answer)
            return dict(result, offset=offset)
        (folder / "shutdown").unlink(missing_ok=True)
        (folder / "stop").unlink(missing_ok=True)
        if not api.claim_runner(folder, meta["dir"], offset):
            raise ValueError("Codex already running")
        try:
            for stale in folder.glob("approval-*.json"):
                stale.unlink(missing_ok=True)
            api.write_json_atomic(folder / "codex.json", meta)
            generation = uuid.uuid4().hex
            inbox.save(dict(mode=mode, waiting=[], initial=msg, generation=generation))
            with (folder / "runner.err").open("ab") as err:
                runner = subprocess.Popen([sys.executable, "-I", "-B", os.path.abspath(api.__file__),
                                  "--root", root, "--runner", sid], cwd=cwd,
                                 stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                 stderr=err, start_new_session=True)
                with runner.stdin:
                    runner.stdin.write(json.dumps([key, generation]).encode() + b"\n")
            inbox.resolve_questions(answer)
        except Exception:
            (folder / "runner.json").unlink(missing_ok=True)
            raise
        return dict(ok=True, offset=offset)


def run(api, root, sid):
    folder = Path(api.run_dir(root, sid))
    key, generation = json.loads(sys.stdin.readline())
    inbox = Inbox(api, folder, key, generation)
    claim = folder / "runner.json"

    def emit(kind, **fields):
        with lock(folder):
            inbox.emit(kind, **fields)
            if kind == "limits" and api.runner_current(folder, "codex"):
                with contextlib.suppress(OSError):
                    api.write_json_atomic(api.store.state() / "codex-limits.json",
                                          dict(fields, at=time.time()))

    msg = None
    while True:
        edits = None
        stopped, error = False, ""
        try:
            if msg is None:
                meta = metadata(folder)
                with lock(folder):
                    state = inbox.read()
                    msg = state.pop("initial")
                    inbox.save(state)
                cwd = api.safe_dir(root, meta["dir"])
                prepare_home(api.store, folder, sid)
            api.store.provider("codex")
            if not api.runner_current(folder, "codex"):
                raise ValueError("The account changed. Review queued messages before sending them again.")
            edits = api.overlap.TurnEdits(api, root, folder, cwd, emit)
            edits.reset(msg["mode"] not in ("read-only", "plan"))
            emit("turn_start", ids=[msg["id"]] if "id" in msg else [],
                 effort=msg.get("effort"), **bubble(msg))
            meta["count"] += 1
            prompt = msg["text"]
            if "thread" not in meta:
                prompt = (api.VIEWER_PROMPT + " When you need the user to choose among options, "
                          "use the interactive request_user_input tool in any mode when available.\n\n" + prompt)
            meter = TurnMeter(meta.get("thread"))
            stopped = codex_approvals.run_turn(api, folder, cwd, meta, msg, prompt, meter, emit, key, lock, inbox, edits.codex)
            api.write_json_atomic(folder / "codex.json", meta)
        except Exception as exc:
            error = str(exc) or type(exc).__name__
        if edits is not None:
            edits.reset(False)
        with lock(folder):
            try:
                state = inbox.read()
                pending = state["waiting"]
            except (OSError, ValueError, TypeError, AttributeError) as exc:
                error = str(exc)
                pending = []
            shutdown = (folder / "shutdown").exists()
            if stopped or error or shutdown:
                inbox.resolve_questions()
            if error or shutdown:
                for entry in pending:
                    inbox.emit("unsent", id=entry["id"])
                pending.clear()
            inbox.emit("done", err=bool(error), text=error[:1200],
                       subtype="error_during_execution" if stopped else "success")
            if not pending:
                inbox.emit("exit", code=0, stopped=stopped or shutdown)
                inbox.path.unlink(missing_ok=True)
                claim.unlink(missing_ok=True)
                return
            # A steer that arrived too late must never leak into a different turn.
            for entry in pending:
                if entry["now"]:
                    entry["now"] = False
                    inbox.emit("deferred", id=entry["id"])
            msg = pending.pop(0)
            state["mode"] = msg["mode"]
            inbox.save(state)
            (folder / "stop").unlink(missing_ok=True)
