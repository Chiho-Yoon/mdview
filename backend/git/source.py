"""Native source-control commands. Inputs are passed as arguments, never shell fragments."""
import hashlib
import json
import shlex
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import urlsplit
from workspace import store
from workspace.language import text as tr


def remote_url(url):
    if (not isinstance(url, str) or not url or any(c.isspace() or ord(c) < 32 for c in url)
            or url.startswith("-") or "?" in url or "#" in url or "\\" in url):
        raise ValueError("Enter an HTTPS or SSH Git URL without credentials.")
    parts = urlsplit(url)
    if ((parts.scheme in ("https", "ssh") and parts.hostname and parts.password is None
         and (parts.scheme == "ssh" or parts.username is None) and parts.path.strip("/"))
            or re.fullmatch(r"git@[\w.-]+:[\w./-]+", url)):
        return url
    raise ValueError("Use HTTPS or SSH. Keep passwords and tokens out of repository URLs.")


def environment():
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "GH_", "GITHUB_"))}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_SSH_COMMAND="/usr/bin/ssh -oBatchMode=yes",
               GIT_ALLOW_PROTOCOL="https:ssh", LC_ALL="C", GIT_OPTIONAL_LOCKS="0")
    return env


def invoke(command, cwd, allow=(0,), extra=None, timeout=120):
    result = subprocess.run(command, cwd=cwd, env={**environment(), **(extra or {})}, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=timeout, stdin=subprocess.DEVNULL)
    if result.returncode not in allow:
        detail = result.stderr.decode(errors="replace").strip()
        detail = re.sub(r"https?://\S+@", "[credentials hidden]@", detail)
        if "Authentication failed" in detail or "could not read Username" in detail or "Permission denied" in detail:
            raise ValueError("Authentication failed. Check Git & GitHub in Settings or your SSH key.")
        raise ValueError(detail[-1600:] or "Git could not complete the operation. Check the repository and permissions.")
    return result.stdout


def git(root, *args, **options):
    opts = []
    if store.settings().get("ghEnabled"):
        opts = ["-c", "credential.https://github.com.helper=",
                "-c", "credential.https://github.com.helper=!" + shlex.quote(store.executable("gh")) + " auth git-credential"]
    return invoke([store.executable("git"), "--no-pager", "--literal-pathspecs", *opts, *args], root, **options)


def line(root, *args, **options):
    return git(root, *args, **options).decode().rstrip("\n")


def clone(target, url):
    if target.exists() or target.is_symlink():
        raise ValueError("Choose a new folder for this clone.")
    # Do not inherit the destination parent's repository or run checkout hooks.
    git(store.support(), "-c", "core.hooksPath=/dev/null", "clone", "--no-recurse-submodules",
        "--", remote_url(url), str(target), timeout=600)


def repository(root):
    if not (root / ".git").exists():
        return False
    if (root / ".git").is_symlink() or Path(line(root, "rev-parse", "--show-toplevel")).resolve() != root:
        raise ValueError("Open the repository root.")
    return True


def head(root):
    return line(root, "rev-parse", "--verify", "--quiet", "HEAD", allow=(0, 1))


def branch(root):
    # Git's --short can report heads/main if a tag named main also exists.
    # Strip the exact namespace so pull and push use the selected branch.
    ref = line(root, "symbolic-ref", "-q", "HEAD", allow=(0, 1))
    return ref.removeprefix("refs/heads/") if ref.startswith("refs/heads/") else ""


def origin(root, push=False):
    args = ["remote", "get-url"] + (["--push"] if push else []) + ["--all", "origin"]
    urls = line(root, *args, allow=(0, 2, 128)).splitlines()
    if not urls:
        return ""
    if len(urls) != 1:
        raise ValueError("Review multiple origin URLs in your Git client first.")
    return remote_url(urls[0])


def changes(root, scan=()):
    rows = git(root, "status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all")
    items = []
    directory = os.environ.get("MDVIEW_WORKSPACE")
    profile = store.read(store.data_for(directory) / "layout.json", {}) if directory else {}
    excluded = set(profile.get("private", ()))
    support = store.support()
    seen = {}
    partial_warning = "This file is partially staged. Finish staging or unstage it first."
    for row in rows.split(b"\0"):
        if not row:
            continue
        xy, path = row[:2].decode(), row[3:].decode()
        file = root / path
        if file == support or support in file.parents:
            continue
        # A staged deletion followed by a new file at the same path produces
        # two rows (D and ??). Never let the latter replace the former.
        if path in seen:
            seen[path].update(code="D?",blocked=partial_warning)
            continue
        if file.parent.resolve() != file.parent:
            items.append(dict(path=path,code=xy,warning="",blocked="A parent folder is a symbolic link."))
            continue
        warnings = []
        if excluded.intersection(Path(path).parts[:-1]):
            warnings.append("Private research data is visible to Git. Review .gitignore")
        if re.search(r"(^|/)(\.env[^/]*|\.mdview|\.ssh|auth\.json|id_rsa|id_ed25519|.*\.(?:key|pem|p12)|.*(?:secret|credential|token).*)(/|$)", path, re.I):
            warnings.append("Possible credentials or private data")
        if file.exists() and file.lstat().st_size >= 10 * 1024 * 1024:
            warnings.append("Large file")
        if path in scan and not file.is_symlink() and file.is_file():
            with file.open("rb") as stream:
                sample = stream.read(512 * 1024)
            if re.search(rb"BEGIN [A-Z ]*PRIVATE KEY|gh[pousr]_[\w]{24,}|sk-[\w-]{24,}", sample):
                warnings.append("Possible secret in file contents")
        partial = (xy != "??" and " " not in xy) or (xy == "D " and (file.exists() or file.is_symlink()))
        blocked = ("Resolve merge conflicts first." if "U" in xy or xy in ("AA", "DD") else
                   partial_warning if partial else
                   "Use a Git client for nested repositories." if file.is_dir() and not file.is_symlink() else "")
        seen[path] = dict(path=path, code=xy, warning=", ".join(warnings), blocked=blocked)
        items.append(seen[path])
    return items


def status(root):
    if not repository(root):
        return dict(repository=False)
    try:
        url = origin(root, True)
    except ValueError:
        url = "Check the origin URL"
    return dict(repository=True, branch=branch(root), remote=url, changes=changes(root),
                branches=line(root, "for-each-ref", "--format=%(refname:lstrip=2)", "refs/heads/").splitlines(),
                author=line(root, "config", "user.name", allow=(0, 1)),
                email=line(root, "config", "user.email", allow=(0, 1)))


def selected(root, paths):
    if not paths or not isinstance(paths, list) or len(set(paths)) != len(paths):
        raise ValueError("Select the files to include first.")
    all_changes = changes(root, set(paths))
    mapping = {item["path"]: item for item in all_changes}
    if any(p not in mapping for p in paths):
        raise ValueError("Files changed. Refresh and select again.")
    return [mapping[p] for p in paths]


def diff(root, path):
    item = selected(root, [path])[0]
    if (root / path).parent.resolve() != (root / path).parent:
        raise ValueError("A parent folder is a symbolic link.")
    if item["code"] == "??":
        f = root / path
        if f.is_symlink():
            return tr("Link to {0}", os.readlink(f))
        if not f.is_file():
            return tr("Nested repository or special file")
        with f.open("rb") as inp:
            data = inp.read(250001)
    else:
        command = ["diff", "--no-ext-diff", "--no-textconv", "--no-color", "--no-renames"]
        data = git(root, *command, "--cached", "--", path) + git(root, *command, "--", path)
    return (tr("Binary file") if b"\0" in data[:8192] else
            data[:250000].decode(errors="replace") + ("\n" + tr("… Preview truncated.") if len(data) > 250000 else ""))


def preview_commit(root, paths):
    items = selected(root, paths)
    digest = hashlib.sha256(json.dumps([items, head(root), branch(root)]).encode())
    for item in items:
        if item["blocked"]:
            raise ValueError(item["path"] + " — " + tr(item["blocked"]))
        file = root / item["path"]
        if file.is_symlink() or file.exists():
            digest.update(str(file.lstat().st_mode).encode())
        if file.is_symlink():
            digest.update(os.readlink(file).encode())
        elif file.is_file():
            with file.open("rb") as stream:
                digest.update(hashlib.file_digest(stream, "sha256").digest())
    return dict(items=items, ticket=digest.hexdigest())


def commit(root, paths, message, ticket):
    if not message.strip():
        raise ValueError("Enter a commit message.")
    review = preview_commit(root, paths)
    if review["ticket"] != ticket:
        raise ValueError("The selection changed. Review the files again.")
    # Work on a copy. git commit --only preserves every other staged entry.
    # Holding the real index lock also protects the original on hook failures.
    index = Path(line(root, "rev-parse", "--path-format=absolute", "--git-path", "index"))
    if index.is_symlink():
        raise ValueError("Unexpected index link.")
    lock = index.with_name("index.lock")
    with lock.open("xb"):
        pass
    try:
        with tempfile.TemporaryDirectory(dir=index.parent, prefix="mdview-") as tmp:
            temp = Path(tmp) / "index"
            if index.exists():
                # Preserve the index timestamp so Git can detect same-size edits
                # made in the same filesystem clock tick as the previous commit.
                shutil.copy2(index, temp)
            env = {"GIT_INDEX_FILE": str(temp)}
            untracked = [item["path"] for item in review["items"] if item["code"] == "??"]
            if untracked:
                git(root, "add", "--", *untracked, extra=env)
            if preview_commit(root, paths)["ticket"] != ticket:
                raise ValueError("Files changed while staging. Review the files again.")
            git(root, "commit", "--only", "-m", message, "--", *paths, extra=env)
            os.replace(temp, index)
    finally:
        lock.unlink(missing_ok=True)


def outgoing(root):
    ref = branch(root)
    if not ref or not head(root):
        raise ValueError("Check out a branch and make a commit first.")
    url = origin(root, True)
    if not url:
        raise ValueError("Add a remote first.")
    destination = "refs/heads/" + ref
    remote = line(root, "ls-remote", "--heads", "--", url, destination).splitlines()
    remote_id = next((row.partition("\t")[0] for row in remote if row.partition("\t")[2] == destination), "")
    if remote_id:
        git(root, "fetch", "--no-tags", "--no-recurse-submodules", "--", url, destination)
        if line(root, "merge-base", head(root), remote_id, allow=(0, 1)) != remote_id:
            raise ValueError("The remote branch has commits you do not have. Pull first or resolve divergence externally.")
    local = head(root)
    commits = line(root, "log", "--format=%H %s", (remote_id + ".." if remote_id else "") + local).splitlines()
    data = dict(url=url, branch=ref, local=local, remote=remote_id, commits=commits)
    return dict(**data, ticket=hashlib.sha256(json.dumps(data).encode()).hexdigest())


def push(root, ticket):
    preview = outgoing(root)
    if ticket != preview["ticket"] or not preview["commits"]:
        raise ValueError("Push details changed. Review outgoing commits again.")
    ref = "refs/heads/" + preview["branch"]
    git(root, "push", "--porcelain", "--no-follow-tags", "--recurse-submodules=no", "--",
        preview["url"], preview["local"] + ":" + ref)


def action(root, req):
    op = req["action"]
    repo = repository(root)
    if op == "init" and not repo:
        git(root, "init", "-b", "main")
    elif not repo and op != "status":
        raise ValueError("Initialize the repository first.")
    elif op == "summary":
        rows = git(root,"status","--porcelain=v1","--no-renames","-z","--untracked-files=all")
        return dict(branch=branch(root),count=len({row[3:] for row in rows.split(b"\0") if row}))
    elif op == "identity":
        for key in ("name", "email"):
            if not req[key].strip() or "\n" in req[key]:
                raise ValueError("Enter your Git name and email.")
        for key in ("name", "email"):
            git(root, "config", "--local", "user." + key, req[key].strip())
    elif op == "remote":
        url = remote_url(req["url"])
        exists = "origin" in line(root, "remote").splitlines()
        git(root, "remote", "set-url" if exists else "add", "origin", url)
    elif op == "github":
        if not store.settings().get("ghEnabled"):
            raise ValueError("Connect GitHub in Settings first.")
        if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,99}", req["name"]):
            raise ValueError("Enter a GitHub repository name.")
        if "origin" in line(root, "remote").splitlines():
            raise ValueError("An origin already exists.")
        invoke([store.executable("gh"), "repo", "create", req["name"], "--private",
                "--source=.", "--remote=origin"], root)
    elif op in ("switch", "branch"):
        ref = req["branch"]
        if not ref or ref.startswith("-") or ref.startswith("@{"):
            raise ValueError("Invalid branch name.")
        git(root, "check-ref-format", "--branch", ref)
        git(root, "switch", *(["-c"] if op == "branch" else ["--no-guess"]), ref)
    elif op == "diff":
        return dict(text=diff(root, req["path"]))
    elif op == "review":
        return preview_commit(root, req["paths"])
    elif op == "commit":
        commit(root, req["paths"], req["message"], req["ticket"])
    elif op == "outgoing":
        return outgoing(root)
    elif op == "push":
        push(root, req["ticket"])
    elif op in ("fetch", "pull"):
        if not origin(root):
            raise ValueError("Add a remote first.")
        if op == "fetch":
            git(root, "fetch", "--no-recurse-submodules", "origin")
        else:
            active = branch(root)
            if not active or changes(root):
                raise ValueError("Check out a branch and finish local changes before pulling.")
            git(root, "pull", "--no-rebase", "--ff-only", "--no-recurse-submodules", "origin", "refs/heads/" + active)
    elif op != "status":
        raise ValueError("Unknown Git command.")
    return status(root)
