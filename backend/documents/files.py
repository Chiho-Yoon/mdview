"""Resolve only visible, local workspace files. Assets never come from the workspace."""
import hashlib
import os
from pathlib import Path
import re
import stat
import urllib.parse
import uuid
from workspace import store

EDIT_EXT = {".md", ".markdown", ".py", ".sh", ".sbatch", ".toml", ".tex", ".txt",
            ".html", ".htm", ".css", ".js", ".json", ".yaml", ".yml", ".csv", ".rst"}


def create(root, absolute):
    """Create a document only in an existing visible directory under root."""
    file = Path(absolute)
    if not file.is_absolute() or not file.is_relative_to(root) or file.suffix.lower() not in EDIT_EXT:
        raise ValueError("Choose a Markdown or text file in this workspace.")
    relative = file.relative_to(root)
    url = "/" + urllib.parse.quote(relative.as_posix())
    if resolve(root,url) is None or any(ord(c)<32 for c in str(relative)):
        raise ValueError("Choose a visible file in this workspace without links in its path.")
    mode = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW
    parent = os.open(root,mode)
    try:
        for part in relative.parts[:-1]:
            child = os.open(part,mode,dir_fd=parent)
            os.close(parent)
            parent = child
        file_id = os.open(relative.name,os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,0o600,dir_fd=parent)
        os.close(file_id)
    except FileExistsError as exc:
        raise ValueError("That file already exists. Pick a new name.") from exc
    finally:
        os.close(parent)
    return url + "?edit=1"


def resolve(root, url):
    try:
        path = urllib.parse.unquote(url, errors="strict").lstrip("/")
        if "\0" in path or any(p.startswith(".") for p in path.split("/")):
            return None
        full = Path(root) / path
        if full.resolve() != full or full == store.support() or store.support() in full.parents:
            return None
        rel = str(full.relative_to(root))
        return str(full), "" if rel == "." else rel
    except (ValueError, OSError, RuntimeError):
        return None


def asset(front, name):
    if name in ("BlossomBlack.png", "BlossomWhite.png"):
        return (front / "vendor" / name).read_bytes(), "image/png"
    types = {"js": "text/javascript", "css": "text/css", "woff2": "font/woff2", "woff": "font/woff", "ttf": "font/ttf"}
    if not re.fullmatch(r"(?:katex\.min\.(js|css)|(?:marked|purify)\.min\.js|fonts/KaTeX_[\w-]+\.(?:woff2?|ttf))", name):
        return None
    file = front / "vendor" / name
    return (file.read_bytes(), types[file.suffix[1:]]) if file.is_file() else None


def save(root, rel, base, data):
    """Pin each parent directory and compare the version shown in the editor."""
    parts = Path(rel).parts
    if not parts or Path(rel).is_absolute() or any(p.startswith(".") for p in parts):
        return 1
    directory = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    parent = os.open(root, directory)
    temp = ".mdview-" + uuid.uuid4().hex
    try:
        for component in parts[:-1]:
            child = os.open(component, directory, dir_fd=parent)
            os.close(parent)
            parent = child
        leaf = parts[-1]
        with os.fdopen(os.open(leaf, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent), "rb") as current:
            old = os.fstat(current.fileno())
            if not stat.S_ISREG(old.st_mode):
                return 1
            if hashlib.file_digest(current, "sha256").hexdigest() != base:
                return 10
        with os.fdopen(os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=parent), "wb") as out:
            out.write(data)
            os.fchmod(out.fileno(), old.st_mode & 0o777)
        now = os.stat(leaf, dir_fd=parent, follow_symlinks=False)
        if now.st_ino != old.st_ino or now.st_mtime_ns != old.st_mtime_ns:
            return 10
        os.replace(temp, leaf, src_dir_fd=parent, dst_dir_fd=parent)
        return 0
    except OSError:
        return 1
    finally:
        try:
            os.unlink(temp, dir_fd=parent)
        except FileNotFoundError:
            pass
        os.close(parent)
