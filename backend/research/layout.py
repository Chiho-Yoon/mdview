"""Non-destructive, user-reviewed research layouts. AI suggestions are data only."""
from datetime import date
from pathlib import Path
import json
import os
import re
import tempfile
import unicodedata
import urllib.parse
from workspace import store

TEMPLATES = Path(__file__).resolve().parents[2] / "templates"
START = "<!-- mdview:projects -->"
END = "<!-- /mdview:projects -->"
HEADER = "| Project | Status | Last Updated |\n| --- | --- | --- |"
CORE = {"PROJECT.md", "STATUS.md", "AGENTS.md", "CLAUDE.md"}
RESERVED = {"docs", "templates", "readme.md", "agents.md", "claude.md"}


def builtin():
    return store.read(TEMPLATES / "structure.json", {})


def name(value):
    if (not isinstance(value, str) or len(value.encode()) > 160 or value != value.strip()
            or not re.fullmatch(r"[\w][\w .()-]*", value) or value.endswith(".")):
        raise ValueError("Use a short name with letters, numbers, spaces, dots, hyphens or parentheses.")
    return value


def key(value):
    return unicodedata.normalize("NFC", value).casefold()


def validate(raw):
    if isinstance(raw, str):
        raw = json.loads(raw)
    if not isinstance(raw, dict) or raw.keys() != builtin().keys():
        raise ValueError("Keep the five fields from the example structure.")
    if key(name(raw["projects"])) in RESERVED:
        raise ValueError("Pick another name for the project collection.")
    folders, private, files = raw["folders"], raw["private"], raw["files"]
    if not isinstance(folders, list) or not isinstance(private, list) or not isinstance(files, dict):
        raise ValueError("Folders and private must be lists. Files must be a map.")
    seen = {key(p) for p in CORE | {"TITLE", "SOURCE", "PROJECT_STATUS"}}
    for part in folders + list(files):
        if key(name(part)) in seen:
            raise ValueError(f"Duplicate or reserved path: {part}")
        seen.add(key(part))
    if any(part not in folders for part in private):
        raise ValueError("Every private folder must appear in folders.")
    if any(not part.lower().endswith((".md", ".txt")) for part in files):
        raise ValueError("Additional templates must be Markdown or plain text.")
    if (len(seen) > 70 or not all(isinstance(s, str) and "\0" not in s for s in [raw["instructions"], *files.values()])
            or len(json.dumps(raw)) > 65536):
        raise ValueError("Keep the layout small and use plain text for its contents.")
    return raw


def assistant_prompt(layout):
    return ("Help me design my default research workspace. Ask about my workflow first. "
            "Do not create or modify any files or run commands. When we agree, give me one fenced "
            "JSON block with exactly these fields. projects is a single parent folder name. folders "
            "are immediate subfolders of each project. private lists folders to ignore in Git. "
            "files contains additional .md or .txt filenames and their initial contents. "
            "PROJECT.md, STATUS.md, AGENTS.md and CLAUDE.md are already included. "
            "instructions is extra shared guidance. Discuss tradeoffs before proposing the final layout.\n\n"
            + json.dumps(validate(layout), ensure_ascii=False, indent=2))


def safe(root, relative):
    path = root / relative
    if (path.resolve() != path or not path.is_relative_to(root)
            or path == store.support() or store.support() in path.parents):
        raise ValueError(f"Unexpected link or path: {relative}")
    return path


def read_text(path):
    if not path.is_file() or path.stat().st_size > 2_000_000:
        raise ValueError(f"Expected a small text file: {path.name}")
    with path.open(encoding="utf-8",newline="") as stream:
        return stream.read()


def create(path, text):
    if text is None:
        path.mkdir(exist_ok=True)
    else:
        with path.open("x", encoding="utf-8") as output:
            output.write(text)


def replace(path, before, after):
    if read_text(path) != before or path.is_symlink():
        raise ValueError(f"{path.name} changed. Refresh and try again.")
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as f:
        f.write(after)
    os.chmod(f.name, path.stat().st_mode & 0o777)
    os.replace(f.name, path)


def contents(layout):
    base = {path: None for path in ("docs", "templates", "templates/project", layout["projects"])}
    for f in ("README.md", "AGENTS.md", "CLAUDE.md", "docs/SHARED.md", "docs/HANDOFF.md"):
        base[f] = read_text(TEMPLATES / f)
    if layout["instructions"]:
        base["docs/SHARED.md"] += "\n" + layout["instructions"] + "\n"
    for f in sorted(CORE):
        base["templates/project/" + f] = read_text(TEMPLATES / "project" / f)
    for f, text in layout["files"].items():
        base["templates/project/" + f] = text
    base["templates/structure.json"] = json.dumps(layout, ensure_ascii=False, indent=2) + "\n"
    base[".gitignore"] = ".DS_Store\n.env*\n.mdview/\n*.key\n*.pem\n" + "".join(
        f"{item}/\n" for item in layout["private"])
    return base


def set_layout(root, data, raw, apply=False):
    layout = validate(raw)
    previous = store.read(data / "layout.json", None)
    if previous and previous["projects"] != layout["projects"]:
        raise ValueError("Keep the existing projects folder. Changing a default never moves existing projects.")
    planned = []
    for rel, text in contents(layout).items():
        target = safe(root, rel)
        if target.exists():
            if target.is_dir() != (text is None):
                raise ValueError(f"File or folder conflict: {rel}")
            if text is not None and not target.is_file():
                raise ValueError(f"Expected a regular file: {rel}")
            planned.append("Keep  " + rel)
        else:
            planned.append("Create  " + rel)
    if apply:
        for rel, text in contents(layout).items():
            path = safe(root, rel)
            if not path.exists():
                create(path, text)
        store.write(data / "layout.json", layout)
    return planned


def projects(root, layout):
    result = []
    parent = safe(root, layout["projects"])
    if not parent.is_dir():
        return []
    for path in sorted(parent.iterdir()):
        if path.name.startswith(".") or path.is_symlink() or not path.is_dir():
            continue
        overview = safe(root, path.relative_to(root) / "PROJECT.md")
        if not overview.is_file():
            continue
        status = safe(root, path.relative_to(root) / "PROJECT_STATUS")
        updated = max(f.stat().st_mtime for f in path.iterdir() if not f.is_symlink() and f.is_file())
        result.append(dict(name=path.name, status=read_text(status).strip() if status.exists() else "Active",
                           updated=date.fromtimestamp(updated).isoformat()))
    return result


def check_index(root):
    path = safe(root, "README.md")
    before = read_text(path)
    if before.count(START) != before.count(END) or before.count(START) > 1 or before.find(START) > before.find(END):
        raise ValueError("Repair the MDView project markers in README.md first.")
    return path, before


def index(root, layout):
    path, before = check_index(root)
    rows = []
    for item in projects(root, layout):
        dest = urllib.parse.quote(layout["projects"] + "/" + item["name"] + "/")
        label = item["name"].replace("|", "&#124;").replace("]", "&#93;").replace("\n", " ")
        status = item["status"] if item["status"] in ("Planning", "Active", "Archived") else "Active"
        rows.append(f'| [{label}]({dest}) | {status} | {item["updated"]} |')
    newline = "\r\n" if "\r\n" in before else "\n"
    block = "\n".join([START, HEADER, *rows, END]).replace("\n",newline)
    separator = "" if not before or before.endswith(newline*2) else newline if before.endswith(newline) else newline*2
    after = (before.partition(START)[0] + block + before.partition(END)[2] if START in before
             else before + separator + block + newline)
    if before != after:
        replace(path, before, after)


def change(root, layout, action, project, new=""):
    check_index(root)
    projects(root,layout)  # Validate the existing index inputs before changing the tree.
    parent = safe(root, layout["projects"])
    path = safe(parent, name(project))
    if action in ("new", "rename"):
        target = safe(parent, name(new)) if action == "rename" else path
        if target.exists():
            raise ValueError("A project with that name already exists.")
    if action == "new":
        template = safe(root, "templates/project")
        files = {}
        for file in template.iterdir():
            if file.name.startswith("."):
                continue
            if file.suffix.lower() in (".txt", ".md"):
                files[name(file.name)] = read_text(safe(template, file.name))
        if not CORE.issubset(files):
            raise ValueError("Restore the four required project templates before continuing.")
        files.update({"PROJECT_STATUS": "Planning\n", "TITLE": project + "\n", "SOURCE": "unlinked\n"})
        if any(key(f) in {key(s) for s in files} for f in layout["folders"]):
            raise ValueError("A template conflicts with a folder name.")
        with tempfile.TemporaryDirectory(dir=parent, prefix=".project-") as temp:
            for part in layout["folders"]:
                create(Path(temp) / part, None)
            for f, text in files.items():
                create(Path(temp) / f, text)
            if path.exists():
                raise ValueError("A project with that name already exists.")
            Path(temp).rename(path)
    elif not safe(path, "PROJECT.md").is_file():
        raise ValueError("Unknown project.")
    elif action == "rename":
        title = safe(path, "TITLE")
        old = read_text(title) if title.exists() else ""
        path.rename(target)
        if old.strip() == project:
            replace(target / "TITLE", old, new + "\n")
    elif action in ("archive", "activate"):
        status = safe(path, "PROJECT_STATUS")
        text = "Archived\n" if action == "archive" else "Active\n"
        if status.exists():
            replace(status, read_text(status), text)
        else:
            create(status, text)
    else:
        raise ValueError("Unknown project action.")
    index(root, layout)
