#!/usr/bin/env python3
"""Review the public source tree and enforce a small resource allowlist."""
import hashlib
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
ARTWORK = "macos/Resources/mdview.png"
ARTWORK_SHA256 = "802721d715c9051d5d00bd34f480e0fda70d71a4dc8ec2260690ccade587ec9d"
# Reviewed screenshots made with --smoke-test --render-previews. Never copy into the app.
DOC_IMAGES = {
    "docs/images/workspace.png": "edcc214448b9edb343229c466d3df3dda49ba12b51a1dbdc033bd6e3a2662ad9",
    "docs/images/workspace-ko.png": "452884ba173649f88e392574231d1f5f92c222c4f832984beb5c3465c85470fc",
}
RESOURCES = (
    r"frontend/vendor/Blossom(?:Black|White)\.png",
    r"frontend/locale/ko\.json",
    r"backend/(?:[a-z]+/)?[a-z_-]+\.py",
    r"frontend/(?:styles/viewer\.css|scripts/(?:[a-z_]+\.js|horse\.json))",
    r"frontend/vendor/(?:[a-zA-Z]+-LICENSE\.txt|(?:katex|marked|purify)\.min\.js|katex\.min\.css)",
    r"frontend/vendor/fonts/KaTeX_[\w-]+\.(?:woff2?|ttf)",
    r"licenses/python/LICENSE\.[a-z0-9-]+\.txt",
    r"licenses/Sparkle\.txt",
    r"templates/(?:ko/)?(?:(?:docs|project)/)?(?:[A-Z]+\.md|structure\.json)",
    r"LICENSE|THIRD_PARTY_NOTICES\.md",
)
SOURCE = RESOURCES + (
    re.escape(ARTWORK),
    *(re.escape(name) for name in DOC_IMAGES),
    r"macos/Resources/DockTile\.m",
    r"macos/(?:App|Windows|Settings|Resources)/[A-Za-z]+\.swift",
    r"scripts/(?:[a-z_]+\.py|vendor\.sha256)",
    r"tests/test_[a-z_]+\.py",
    r"docs/[A-Z_]+(?:\.ko)?\.md|README(?:\.ko)?\.md|\.gitignore|\.gitattributes",
)
PRIVATE = (
    rb"/(?:Users|home)/[A-Za-z0-9_.-]+/",
    rb"(?:gh[pousr]_[a-z0-9]{24,}|github_pat_[a-z0-9_]{32,}|sk-[a-z0-9_-]{24,})",
    rb"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----",
    rb"(?i:https?://[^/\s]+:[^/\s]+@)",
    rb"\.(?:codex|claude)/mdview/",
)


def allowed(name, rules):
    return any(re.fullmatch(rule, name) for rule in rules)


def check(path, rules=SOURCE):
    name = path.relative_to(ROOT).as_posix()
    if not allowed(name, rules) or path.is_symlink() or not path.is_file() or path.resolve() != path:
        raise ValueError("Review unexpected source file: " + name)
    if name == ARTWORK:
        if path.stat().st_size > 3_000_000 or hashlib.sha256(path.read_bytes()).hexdigest() != ARTWORK_SHA256:
            raise ValueError("Review replacement artwork and metadata before updating the mdview icon digest.")
        return
    if path.stat().st_size > 1_000_000:
        raise ValueError("Unexpectedly large source file: " + name)
    if name in DOC_IMAGES:
        if hashlib.sha256(path.read_bytes()).hexdigest() != DOC_IMAGES[name]:
            raise ValueError("Review the screenshot and its metadata before changing the digest for " + name)
        return
    if name.startswith(("frontend/vendor/", "licenses/python/")):
        return
    text = path.read_bytes()
    for pattern in PRIVATE:
        if re.search(pattern, text, re.I):
            raise ValueError("Review possible personal data or credential in " + name)


def resources():
    pinned = {}
    for line in (ROOT / "scripts/vendor.sha256").read_text().splitlines():
        digest, name = line.split("  ", 1)
        pinned[name] = digest
    for directory in ("backend","frontend","templates","licenses"):
        folder = ROOT / directory
        if folder.is_symlink() or not folder.is_dir():
            raise ValueError("Missing resource directory or unexpected link: " + directory)
        for path in sorted(folder.rglob("*")):
            if path.is_symlink():
                raise ValueError("Unexpected resource link: " + path.name)
            if not path.is_file() or "__pycache__" in path.parts or path.name == ".DS_Store":
                continue
            check(path, RESOURCES)
            name = path.relative_to(ROOT).as_posix()
            if name.startswith(("frontend/vendor/", "licenses/python/")):
                if hashlib.sha256(path.read_bytes()).hexdigest() != pinned.pop(name, None):
                    raise ValueError("Check vendor version and license before replacing " + name)
            yield path
    if pinned:
        raise ValueError("Missing vendored files: " + ", ".join(pinned))
    for name in ("LICENSE","THIRD_PARTY_NOTICES.md"):
        check(ROOT / name, RESOURCES)
        yield ROOT / name


def audit():
    entries = set(resources()) | {ROOT / ARTWORK}
    if (ROOT / ".git").exists():
        listing = subprocess.check_output(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT)
        paths = [ROOT / name.decode() for name in listing.split(b"\0") if name]
    else:
        paths = [path for path in ROOT.rglob("*") if path.is_file() and
                 not any(p in (".build","dist","__pycache__",".DS_Store") for p in path.relative_to(ROOT).parts)]
    for path in paths:
        check(path)
    if not all(ROOT / name in paths for name in DOC_IMAGES):
        raise ValueError("Missing documentation screenshot.")
    if not entries.issubset(paths):
        raise ValueError("The bundle includes files outside the public source list.")
    print(f"Checked {len(paths)} source files, including {len(entries)} bundle resources.")


if __name__ == "__main__":
    audit()
