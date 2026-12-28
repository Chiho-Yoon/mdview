"""Codex app-server stdio client for all MDView permission modes."""
import contextlib
import hmac
import json
import os
import queue
import re
import signal
import subprocess
import threading
import time
import uuid

# Requested sandbox, effective sandbox, approval policy and reviewer.
MODES = {
    "workspace-write": ("workspace-write", "workspaceWrite", "on-request", "user"),
    "read-only": ("read-only", "readOnly", "never", "user"),
    "plan": ("read-only", "readOnly", "never", "user"),
    "auto-review": ("workspace-write", "workspaceWrite", "on-request", "auto_review"),
    "full-access": ("danger-full-access", "dangerFullAccess", "never", "user"),
}

INITIALIZE = dict(id="init", method="initialize", params=dict(
    clientInfo=dict(name="mdview", title="MDView", version="0.6.0"),
    capabilities=dict(experimentalApi=True, requiredHumanApproval=True)))
QUESTION = "item/tool/requestUserInput"
COMMAND = "item/commandExecution/requestApproval"
CHANGE = "item/fileChange/requestApproval"
PERMISSIONS = "item/permissions/requestApproval"
TOOL_NAMES = {"commandExecution": "command_execution", "fileChange": "file_change",
              "mcpToolCall": "mcp_tool_call", "webSearch": "web_search"}


def signature(key, ident, choice):
    # The workspace is writable by the model. Only trust replies signed by the
    # viewer, using the per-server key passed to the runner through stdin.
    return hmac.digest(key.encode(), (ident + ":" + choice).encode(), "sha256").hex()


def answer(api, folder, req):
    ident = req.get("id")
    choice = req.get("behavior")
    key = req.get("_approval_key")
    if not key or not isinstance(ident, str) or not re.fullmatch("[0-9a-f]{32}", ident):
        raise ValueError("Invalid permission request")
    if choice not in ("allow", "similar", "deny", "cancel", "answer", "skip"):
        raise ValueError("Invalid approval decision")
    path = folder / ("approval-" + ident + ".json")
    if not path.is_file():
        return dict(ok=False, error="closed")
    data = json.loads(path.read_text())
    if data.get("reply") or choice not in data.get("choices", []):
        return dict(ok=False, error="closed")
    if not hmac.compare_digest(data.get("challenge", ""), signature(key, ident, "pending")):
        return dict(ok=False, error="viewer_restarted")
    if choice in ("answer", "skip"):
        answers = req.get("answers", {}) if choice == "answer" else {}
        if not isinstance(answers, dict) or (choice == "answer" and (
                set(answers) != set(data["questions"]) or
                any(not isinstance(v, str) or not v.strip() for v in answers.values()))):
            return dict(ok=False, error="invalid_answers")
        payload = json.dumps(answers, sort_keys=True)
        api.write_json_atomic(path, dict(answers=answers, reply=signature(key, ident, choice+payload)))
    else:
        api.write_json_atomic(path, dict(reply=signature(key, ident, choice)))
    return dict(ok=True)


def card(method, params, item):
    choices = ["allow", "deny"]
    if method == COMMAND:
        label = {"writeStdin": "Terminal input", "humanCommand": "Command"}.get(params.get("kind"), "Command")
        details = dict(command=params.get("command") or item.get("command"),
                       cwd=params.get("cwd") or item.get("cwd"),
                       network=params.get("networkApprovalContext"),
                       permissions=params.get("additionalPermissions"))
        if not details["command"]:
            details["actions"] = params.get("commandActions")
        offered = params.get("availableDecisions")
        if offered is not None:
            if "accept" not in offered:
                choices.remove("allow")
            if "acceptForSession" in offered and params.get("kind") != "humanCommand":
                choices.insert(0, "similar")
            if "decline" not in offered:
                if "cancel" not in offered:
                    raise ValueError("Codex offered no supported denial option.")
                choices[-1] = "cancel"
    elif method == CHANGE:
        label = "File changes"
        details = dict(changes=item.get("changes"), grantRoot=params.get("grantRoot"))
    else:
        label = "Additional permissions for this turn"
        details = dict(cwd=params.get("cwd"), permissions=params.get("permissions"))
    return dict(tool="Codex", label=label, desc=params.get("reason"), choices=choices, turnGrant=method == PERMISSIONS,
                input={k: v for k, v in details.items() if v is not None})


class Approvals:
    def __init__(self, api, folder, emit, key, send, lock):
        self.api, self.folder, self.emit = api, folder, emit
        self.key, self.send, self.lock = key, send, lock
        self.pending = {}

    def request(self, event, item):
        rid, method, params = event["id"], event["method"], event["params"]
        if rid in self.pending:
            return
        ident = uuid.uuid4().hex
        path = self.folder / ("approval-" + ident + ".json")
        if method == QUESTION:
            prompt = dict(tool="AskUserQuestion", input=dict(questions=params["questions"]),
                          choices=["answer", "skip"], blocking=params.get("isBlocking", True))
        else:
            prompt = card(method, params, item)
        choices = prompt["choices"]
        self.api.write_json_atomic(path, dict(challenge=signature(self.key, ident, "pending"), choices=choices,
                                              questions=[q["id"] for q in params.get("questions", [])]))
        self.pending[rid] = (ident, path, method, params, choices)
        self.emit("perm", id=ident, **prompt)

    def close(self, rid, behavior="cancelled"):
        if rid in self.pending:
            ident, path, *_ = self.pending.pop(rid)
            with self.lock(self.folder):
                path.unlink(missing_ok=True)
            self.emit("perm_done", id=ident, behavior=behavior)

    def poll(self):
        for rid, (ident, path, method, params, choices) in list(self.pending.items()):
            data = json.loads(path.read_text())
            reply = data.get("reply")
            if not reply:
                continue
            payload = json.dumps(data.get("answers", {}), sort_keys=True) if method == QUESTION else ""
            choice = next((c for c in choices if hmac.compare_digest(reply, signature(self.key, ident, c+payload))), None)
            if choice is None:
                raise RuntimeError("Invalid approval reply.")
            if method == QUESTION:
                result = dict(answers={k: dict(answers=[v]) for k, v in data["answers"].items()})
            elif method == PERMISSIONS:
                result = dict(permissions=params["permissions"] if choice == "allow" else {}, scope="turn")
            else:
                decisions = {"allow": "accept", "similar": "acceptForSession", "deny": "decline", "cancel": "cancel"}
                result = dict(decision=decisions[choice])
            self.send(dict(id=rid, result=result))
            self.close(rid, choice)


def message_inputs(api, folder, msg, prompt):
    inputs = []
    for pic in msg["pics"]:
        if not api.IMAGE_NAME.fullmatch(pic):
            raise ValueError("Bad attachment")
        inputs.append(dict(type="localImage", path=str(folder / "images" / pic)))
    inputs.append(dict(type="text", text=prompt))
    return inputs


def run_turn(api, folder, cwd, meta, msg, prompt, meter, emit, key, lock, inbox, track_changes):
    sandbox, effective, policy, reviewer = MODES[msg["mode"]]
    params = dict(cwd=cwd, runtimeWorkspaceRoots=[cwd], sandbox=sandbox,
                  approvalPolicy=policy, approvalsReviewer=reviewer)
    if msg.get("model", "default") != "default":
        params["model"] = msg["model"]
    if msg.get("fast") is not None:
        params["serviceTier"] = "fast" if msg["fast"] else "default"
    if "thread" in meta:
        params.update(threadId=str(uuid.UUID(meta["thread"])), excludeTurns=True)
    turn = dict(input=message_inputs(api, folder, msg, prompt))
    if msg.get("effort"):
        turn["effort"] = msg["effort"]

    messages = queue.Queue()
    with (folder / "codex.err").open("wb") as err:
        proc = subprocess.Popen([api.store.provider("codex"), "app-server", "--stdio",
                                 "--enable", "default_mode_request_user_input",
                                 "-c", "sqlite_home=" + json.dumps(os.environ["CODEX_HOME"], ensure_ascii=False),
                                 "-c", "log_dir=" + json.dumps(os.path.join(os.environ["CODEX_HOME"], "log"), ensure_ascii=False)], cwd=cwd,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err,
                                start_new_session=True)

    def read():
        try:
            for line in proc.stdout:
                messages.put(line)
        finally:
            messages.put(None)

    def send(packet):
        proc.stdin.write(json.dumps(packet).encode() + b"\n")
        proc.stdin.flush()

    approvals = Approvals(api, folder, emit, key, send, lock)
    items = {}
    tools = set()
    finished_messages = set()
    thread_id = turn_id = None
    steering = completion = None
    beat = sample = poll_queue = 0
    output = 0
    last_total = meter.previous
    deadline = time.monotonic() + 90
    threading.Thread(target=read, daemon=True).start()
    try:
        send(INITIALIZE)
        while True:
            now = time.monotonic()
            if now >= beat:
                (folder / "runner.json").touch()
                beat = now + 3
            if (folder / "stop").exists():
                if turn_id:
                    with contextlib.suppress(OSError):
                        send(dict(id="stop", method="turn/interrupt", params=dict(threadId=thread_id, turnId=turn_id)))
                return True
            if completion and (not steering or now >= deadline):
                break
            if not turn_id and now >= deadline:
                raise RuntimeError("Codex app-server did not start the turn in time.")
            if now >= sample:
                meter.poll(thread_id, emit)
                sample = now + 0.5
            approvals.poll()
            if turn_id and not steering and now >= poll_queue:
                poll_queue = now + 0.10
                entry = inbox.next_steer()
                if entry:
                    steering = entry["id"]
                    send(dict(id="steer:"+steering, method="turn/steer", params=dict(
                        threadId=thread_id, expectedTurnId=turn_id, clientUserMessageId=steering,
                        input=message_inputs(api, folder, entry, entry["text"]))))
            try:
                line = messages.get(timeout=0.15)
            except queue.Empty:
                continue
            if line is None:
                if completion:
                    break
                raise RuntimeError("Codex app-server exited before completing this turn.")
            event = json.loads(line)
            method, rid = event.get("method"), event.get("id")
            if not method:
                if steering and rid == "steer:"+steering:
                    if "error" in event:
                        inbox.resolve(steering, "rejected")
                    elif event.get("result", {}).get("turnId") == turn_id:
                        inbox.resolve(steering, "promoted")
                        meta["count"] += 1
                    else:
                        inbox.resolve(steering, "unconfirmed")
                    steering = None
                    continue
                if "error" in event:
                    raise RuntimeError(event["error"].get("message", "Codex request failed"))
                result = event.get("result") or {}
                if rid == "init":
                    send(dict(method="initialized", params={}))
                    send(dict(id="thread", method="thread/resume" if "thread" in meta else "thread/start", params=params))
                elif rid == "thread":
                    thread_id = str(uuid.UUID(result["thread"]["id"]))
                    if meta.get("thread", thread_id) != thread_id:
                        raise RuntimeError("Codex resumed a different thread.")
                    if (result["sandbox"]["type"] != effective or result["approvalPolicy"] != policy
                            or result["approvalsReviewer"] != reviewer):
                        raise RuntimeError("Codex did not accept the requested mode: " + msg["mode"])
                    planning = msg["mode"] == "plan"
                    if planning or meta.get("planning"):
                        settings = dict(model=result["model"], developer_instructions=None,
                                        reasoning_effort=msg.get("effort") or result.get("reasoningEffort"))
                        turn["collaborationMode"] = dict(mode="plan" if planning else "default", settings=settings)
                    meta["planning"] = planning
                    meta["thread"] = thread_id
                    api.write_json_atomic(folder / "codex.json", meta)
                    turn["threadId"] = thread_id
                    send(dict(id="turn", method="turn/start", params=turn))
                elif rid == "turn":
                    turn_id = result["turn"]["id"]
                continue

            data = event.get("params") or {}
            if rid is not None:
                if ((method == QUESTION or (policy == "on-request" and method in (COMMAND, CHANGE, PERMISSIONS)))
                        and thread_id and turn_id
                        and data.get("threadId") == thread_id and data.get("turnId") == turn_id):
                    approvals.request(event, items.get(data.get("itemId"), {}))
                else:
                    send(dict(id=rid, error=dict(code=-32601, message="Unsupported MDView request")))
                continue
            if not thread_id or data.get("threadId") != thread_id:
                continue
            if method == "serverRequest/resolved":
                approvals.close(data["requestId"])
                continue
            if method == "turn/started":
                turn_id = data["turn"]["id"]
                continue
            if not turn_id or data.get("turnId", turn_id) != turn_id:
                continue
            if method == "turn/completed":
                completed = data["turn"]
                if completed["id"] != turn_id:
                    continue
                # A matching steer response can arrive just after completion.
                completion = completed
                deadline = now + 2
                continue
            if method in ("item/agentMessage/delta", "item/plan/delta"):
                ident = data["itemId"]
                if data["delta"] and ident not in finished_messages:
                    emit("d", id=ident, t=data["delta"])
            elif method == "thread/tokenUsage/updated":
                usage = data["tokenUsage"]
                total = usage["total"]["outputTokens"]
                if last_total is None or total < last_total:
                    output += usage["last"]["outputTokens"]
                else:
                    output += total - last_total
                last_total = total
            elif method == "item/fileChange/patchUpdated":
                track_changes(data["changes"])
                items.setdefault(data["itemId"], {})["changes"] = data["changes"]
            elif method in ("item/started", "item/completed"):
                item = data["item"]
                kind, ident = item["type"], item["id"]
                finished = method == "item/completed"
                if kind in ("agentMessage", "plan") and finished and ident not in finished_messages:
                    finished_messages.add(ident)
                    # Async questions are agent messages, not JSON-RPC approval requests.
                    if kind == "agentMessage" and item.get("questions"):
                        questions = [dict(id=str(i), question=q["title"],
                                          options=[dict(label=o) for o in q.get("options") or []])
                                     for i, q in enumerate(item["questions"])]
                        emit("question", id=ident, tool="AskUserQuestion", input=dict(questions=questions))
                    else:
                        emit("text", id=ident, t=item["text"], plan=kind == "plan")
                    meta["count"] += 1
                if kind not in TOOL_NAMES:
                    continue
                if kind == "fileChange":
                    track_changes(item.get("changes"))
                items[ident] = item
                if ident not in tools:
                    tools.add(ident)
                    details = {k:item[k] for k in ("command","changes","server","tool","query") if k in item}
                    emit("tool", id=ident, name=TOOL_NAMES[kind], input=api.clip(details, 4000))
                if finished:
                    status = item.get("status", "")
                    emit("result", id=ident, err=status in ("failed", "declined"),
                         t=api.clip(item.get("aggregatedOutput") or status, 6000))
                    items.pop(ident, None)
        meter.poll(thread_id, emit)
        if meter.count is None and output:
            emit("meter", n=output)
        if completion["status"] == "interrupted":
            return True
        if completion["status"] != "completed":
            raise RuntimeError((completion.get("error") or {}).get("message", "Codex turn failed"))
        return False
    finally:
        # Never automatically resend an input if delivery is ambiguous.
        if steering:
            inbox.resolve(steering, "unconfirmed")
        for rid in list(approvals.pending):
            approvals.close(rid)
        with contextlib.suppress(OSError):
            proc.stdin.close()
        try:
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
        meter.poll(thread_id, emit)
