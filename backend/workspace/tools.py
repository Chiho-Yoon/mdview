"""Explicit CLI setup. Never request or return a user's token."""
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import select
import shlex
import shutil
import subprocess
import tarfile
import tempfile
import time
import uuid
import zipfile
from workspace import store

# SHA-256 digests from the publishers' release manifests. Updating a version
# requires updating both architecture hashes and retesting the adapter.
RELEASES = {
    "codex": (
        "https://github.com/openai/codex/releases/download/rust-v0.180.0/codex-{cpu}-apple-darwin.tar.gz",
        {"arm64": "831d567bcae971710c6f8ea876dc25c386d25b1f4c9149fad421e506ab5ade8a",
         "x86_64": "5254d568880ea6a8d255db68bd43d8e31e92a99e8b48514e23c5f3229a8beb9b"}),
    "gh": (
        "https://github.com/cli/cli/releases/download/v2.108.0/gh_2.108.0_macOS_{cpu}.zip",
        {"arm64": "1d64e18a3b08c9c22109179b4c7e71efee59851afdcf36a67f0dbedbb77dc509",
         "x86_64": "6cbee34b495083414c5d24539741b1cd0628ac96f8ee1007ca205f1a4a3f50c4"}),
    "claude": (
        "https://downloads.claude.ai/claude-code-releases/2.1.352/darwin-{cpu}/claude",
        {"arm64": "366bea1a9845844a54b928f99fb746a1c1924c3eaceac684b9f601e7a65d5148",
         "x86_64": "172c1ec0299008064dc4247800cdfa93099a24d820832b159ca30295f8e4bdc0"})
}

LOGIN = {"codex": ["login"], "claude": ["auth", "login"],
         "gh": ["auth", "login", "--hostname", "github.com", "--git-protocol", "https", "--web"]}
STATUS = {"codex": ["login", "status"], "claude": ["auth", "status", "--json"],
          "gh": ["auth", "status", "--active", "--no-refresh", "-h", "github.com", "--json", "hosts", "--jq",
                 '.hosts["github.com"][] | select(.active and .state == "success") | .login']}
LOGOUT = {"codex": ["logout"], "claude": ["auth", "logout"], "gh": ["auth", "logout", "-h", "github.com"]}


def disconnect(tool, **updates):
    # Invalidate already open composers and quota samples without persisting
    # an account identifier, password or token.
    updates[tool + "Enabled"] = False
    if tool in ("codex", "claude"):
        updates[tool + "ChangedAt"] = time.time()
    store.configure(**updates)


def install(tool):
    if tool == "git":
        subprocess.run(["/usr/bin/xcode-select", "--install"], check=True, capture_output=True)
        return
    machine = platform.machine()
    cpu = {"gh": {"x86_64": "amd64"}, "claude": {"x86_64": "x64"},
           "codex": {"arm64": "aarch64"}}[tool].get(machine, machine)
    template, hashes = RELEASES[tool]
    url = template.format(cpu=cpu)
    directory = store.local_dir(store.support() / "tools")
    with tempfile.TemporaryDirectory(dir=directory) as temp:
        download = Path(temp) / "download"
        binary = Path(temp) / tool
        subprocess.run(["/usr/bin/curl", "-q", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
                        "--max-time", "600", "--output", download, url], capture_output=True, check=True)
        with download.open("rb") as inp:
            if hashlib.file_digest(inp, "sha256").hexdigest() != hashes[machine]:
                raise ValueError("Checksum mismatch. No changes have been made.")
        if tool == "claude":
            download.rename(binary)
            subprocess.run(["/usr/bin/codesign", "--verify", "--strict", binary], capture_output=True, check=True)
        elif tool == "gh":
            with zipfile.ZipFile(download) as archive:
                member, = [entry for entry in archive.namelist() if entry.endswith("/bin/gh")]
                with archive.open(member) as inp, binary.open("xb") as out:
                    shutil.copyfileobj(inp, out)
        else:
            with tarfile.open(download) as archive:
                member, = [entry for entry in archive if entry.isfile() and
                           Path(entry.name).name == f"codex-{cpu}-apple-darwin"]
                with archive.extractfile(member) as inp, binary.open("xb") as out:
                    shutil.copyfileobj(inp, out)
        binary.chmod(0o700)
        os.replace(binary, directory / tool)
    disconnect(tool, **{tool + "Path": str(directory / tool)})


def codex_account(binary):
    """Request display metadata only. Never ask the CLI for an access token."""
    with subprocess.Popen([binary, "app-server", "--stdio"], cwd=store.support(),
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, bufsize=0) as proc:
        def send(**frame):
            proc.stdin.write((json.dumps(frame) + "\n").encode())
        try:
            send(id=1, method="initialize", params={"clientInfo":{"name":"mdview","version":"0.4.1"}})
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                if not select.select([proc.stdout], [], [], max(0,deadline-time.monotonic()))[0]:
                    break
                message = json.loads(proc.stdout.readline(131072))
                if message.get("id") == 1:
                    send(method="initialized",params={})
                    send(method="account/read",id=2,params={"refreshToken":False})
                elif message.get("id") == 2:
                    return (message.get("result",{}).get("account") or {}).get("email")
        except (ValueError, OSError, AttributeError):
            pass
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                proc.kill()
    return None


def probe(tool, *, refresh=False):
    binary = store.executable(tool)
    def run(params):
        return subprocess.run([binary, *params], cwd=store.support(), stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=25, text=True, errors="replace")
    version = run(["--version"])
    if version.returncode:
        raise ValueError("Version check failed. Check the selected executable.")
    if tool == "codex":
        if run(["app-server", "--stdio", "--enable", "default_mode_request_user_input", "--help"]).returncode:
            raise ValueError("This Codex CLI does not support app-server.")
    if tool == "claude":
        help_text = run(["--help"]).stdout
        if not all(flag in help_text for flag in ("--input-format", "--permission-prompts", "manual", "--include-partial-messages")):
            raise ValueError("This Claude Code CLI needs streaming input and manual approvals. Update Claude Code first.")
    if tool == "git":
        store.configure(gitEnabled=True)
        return dict(enabled=True, version=version.stdout.strip())
    status = run(STATUS[tool])
    logged_in = status.returncode == 0
    account = None
    if logged_in and tool == "codex":
        account = codex_account(binary)
    if logged_in and tool == "claude":
        details = json.loads(status.stdout)
        logged_in = details.get("loggedIn") is True
        account = details.get("email")
    if logged_in and tool == "gh":
        account = status.stdout.strip()
        logged_in = bool(re.fullmatch(r"[\w-]{1,100}", account))
    if not logged_in or not isinstance(account, str) or not re.fullmatch(r"[\w.@+\-]{1,200}", account):
        account = ""
    # A passive check must never re-enable a CLI after a concurrent disconnect.
    if not logged_in:
        disconnect(tool)
    elif not refresh:
        store.configure(**{tool + "Enabled": True})
    return dict(enabled=logged_in, version=version.stdout.strip().split("\n")[0][:100], account=account)


def launch_auth(tool, action):
    # A real terminal shows only the CLI's own browser/device-code flow.
    # stdout and stderr never pass through our viewer or application logs.
    binary = store.executable(tool)
    steps = [LOGOUT[tool], LOGIN[tool]] if action == "switch" else [(LOGIN if action == "login" else LOGOUT)[tool]]
    command = " && ".join(shlex.join([binary, *args]) for args in steps)
    folder = store.local_dir(store.support() / "tools")
    path = folder / (action + "-" + tool + ".command")
    completion = folder / (tool + ".result")
    attempt = uuid.uuid4().hex
    completion.unlink(missing_ok=True)
    # Use the same default CLI profile as the app even if the shell customizes it.
    script = ("#!/bin/sh\numask 077\ncd \"$HOME\" || exit 1\n"
              "unset CLAUDE_CONFIG_DIR CODEX_HOME GH_CONFIG_DIR GH_TOKEN GITHUB_TOKEN\n" + command +
              "\nstatus=$?\nprintf '%s %s\\n' " + attempt + ' "$status" > ' + shlex.quote(str(completion)) +
              '\nexit "$status"\n')
    with tempfile.NamedTemporaryFile("w", dir=folder, delete=False) as out:
        out.write(script)
    os.chmod(out.name, 0o700)
    os.replace(out.name, path)
    subprocess.run(["/usr/bin/open", "-a", "Terminal", str(path)], check=True, capture_output=True)
    return dict(attempt=attempt)


def action(request):
    tool = request["tool"]
    if tool not in ("codex", "claude", "gh", "git"):
        raise ValueError("Unknown tool.")
    action = request["action"]
    if action == "install":
        install(tool)
    elif action == "path":
        path = request["path"].strip()
        if path and (not Path(path).is_absolute() or not Path(path).is_file() or not os.access(path, os.X_OK)):
            raise ValueError("Choose an executable file or clear the path to use automatic detection.")
        disconnect(tool, **{tool + "Path": path})
    elif action in ("connect", "refresh"):
        if action == "refresh" and not store.settings().get(tool + "Enabled"):
            return dict(enabled=False, account="")
        try:
            return probe(tool, refresh=action == "refresh")
        except (OSError, ValueError, subprocess.SubprocessError):
            if action == "connect":
                disconnect(tool)
            raise
    elif action in ("login", "logout", "switch") and tool != "git":
        if action == "switch" and (tool not in ("codex","claude") or not store.settings().get(tool+"Enabled")):
            raise ValueError("Connect the assistant before switching accounts.")
        disconnect(tool)
        return launch_auth(tool, action)
    elif action == "disconnect":
        disconnect(tool)
    else:
        raise ValueError("Unsupported action.")
    return {}
