#!/usr/bin/env python3
"""Build a relocatable Mac app. No installation, upload or account changes."""
import argparse
import hashlib
import math
import os
from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
import struct
import tarfile
import tempfile
import wave

if __package__:
    from . import audit
else:
    import audit

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".build"
ARCHIVES = {
    "arm64": ("aarch64", "608715a9847420a9928bdf8d2fb8138b85fdd688880a5f957c25513160597255"),
    "x86_64": ("x86_64", "c6383b7e07bfda82bde259e716b1a66b57e794601bc883c4a60a14d5685fa995")
}
VERSION = "0.2.0"
NAME = "MDView Public"


def run(*args, **kwargs):
    return subprocess.run(list(map(str,args)), check=True, **kwargs)


def notification_sound(path):
    """Two brief water pops. Render from scratch without external recordings."""
    rate = 44100
    def pop(time, start, rise):
        age = time - start
        if age < 0:
            return 0
        phase = 2 * math.pi * (rise * age + 6.5 * math.exp(-age * 37))
        return (1 - math.exp(-age * 460)) * math.exp(-age * 21) * (
            math.sin(phase) + 0.085 * math.sin(2.06 * phase))
    with wave.open(str(path), "wb") as audio:
        audio.setparams((1,2,rate,0,"NONE","not compressed"))
        audio.writeframes(b"".join(struct.pack("<h", int(17200 * (pop(i/rate,0.018,706) +
                                pop(i/rate,0.245,902)))) for i in range(int(rate * 0.625))))


def runtime(folder, arch):
    cpu, digest = ARCHIVES[arch]
    archive = BUILD / f"python-{arch}.tar.gz"
    if not archive.exists():
        url = ("https://github.com/astral-sh/python-build-standalone/releases/download/20261215/"
               f"cpython-3.12.16%2B20261215-{cpu}-apple-darwin-install_only_stripped.tar.gz")
        with tempfile.TemporaryDirectory(dir=BUILD) as download_dir:
            new = Path(download_dir)/"download"
            run("/usr/bin/curl", "-q", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
                "--max-time", "300", "--output", new, url)
            with new.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise SystemExit("Bad Python archive checksum. The download was discarded.")
            os.replace(new,archive)
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise SystemExit("Bad Python archive checksum. Remove the cached download and try again.")
    with tarfile.open(archive) as tar:
        for entry in tar:
            if not entry.isfile():
                continue
            rel = Path(entry.name).relative_to("python")
            if rel.is_absolute() or ".." in rel.parts:
                raise ValueError("Invalid archive path")
            if str(rel) not in ("bin/python3.12","lib/libpython3.12.dylib"):
                if rel.parts[:2] != ("lib","python3.12") or rel.parts[2] in (
                    "site-packages","ensurepip","tkinter","idlelib","turtledemo","test","lib2to3","venv"):
                    continue
                if "__pycache__" in rel.parts or rel.name.startswith(("_tkinter.","_test")):
                    continue
                if rel.suffix not in (".py",".so",".txt",".cfg",".pickle",".pem"):
                    continue
            path = folder / rel
            path.parent.mkdir(parents=True,exist_ok=True)
            with tar.extractfile(entry) as source, path.open("xb") as dest:
                shutil.copyfileobj(source,dest)
            path.chmod(0o755 if entry.mode & 0o111 else 0o644)


def sign(target, identity):
    flags = ["--options","runtime","--timestamp"] if identity != "-" else []
    try:
        run("codesign","--force","--sign",identity,*flags,target,stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE)
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.stderr.decode(errors="replace")) from error


def bundle(tmp, arch, identity):
    app = tmp / (NAME+".app")
    contents = app / "Contents"
    files = contents / "Resources"
    binary = contents / "MacOS" / "MDView"
    binary.parent.mkdir(parents=True)
    files.mkdir()
    icon = tmp / "MDView.iconset"
    icon.mkdir()
    os.environ["CLANG_MODULE_CACHE_PATH"] = str(BUILD / "ClangCache")
    os.environ["COPYFILE_DISABLE"] = "1"
    code = sorted(p for d in ("App","Settings","Windows") for p in (ROOT/"macos"/d).glob("*.swift"))
    run("xcrun","swiftc","-swift-version","6","-target",arch+"-apple-macos14.0","-module-cache-path",
        os.environ["CLANG_MODULE_CACHE_PATH"],"-O","-file-prefix-map",str(ROOT)+"=.","-o",binary,*code)
    run("xcrun","swift","-module-cache-path",os.environ["CLANG_MODULE_CACHE_PATH"],ROOT/"macos/Resources/Icon.swift",icon)
    run("iconutil","-c","icns",icon,"-o",files/"MDView.icns")
    notification_sound(files/"Bubble.wav")
    info = dict(CFBundleName=NAME,CFBundleDisplayName=NAME,CFBundleExecutable="MDView",CFBundleIconFile="MDView.icns",
                CFBundleIdentifier="org.mdview.workspace",CFBundlePackageType="APPL",CFBundleVersion="20",
                CFBundleShortVersionString=VERSION,LSMinimumSystemVersion="14.0",NSHighResolutionCapable=True,
                NSDocumentsFolderUsageDescription="Read and edit files in the workspace you selected.",
                NSDesktopFolderUsageDescription="Open the selected workspace on your Desktop.",
                NSDownloadsFolderUsageDescription="Open the selected workspace in Downloads.")
    if os.environ.get("RELEASE_URL"):
        info["ReleaseURL"] = os.environ["RELEASE_URL"]
    with (contents/"Info.plist").open("wb") as out:
        plistlib.dump(info,out)
    for path in audit.resources():
        dest = files / path.relative_to(ROOT)
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(path,dest)
    python = files / "runtime"
    runtime(python,arch)
    for suffix in ("*.dylib","*.so"):
        for codefile in python.rglob(suffix):
            sign(codefile,identity)
    sign(python/"bin/python3.12",identity)
    sign(app,identity)
    run("codesign","--verify","--deep","--strict",app)
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arch",choices=ARCHIVES,default=platform.machine())
    parser.add_argument("--dmg",action="store_true")
    args = parser.parse_args()
    identity = os.environ.get("SIGN_IDENTITY","-")
    os.umask(0o022)
    os.chdir(ROOT)
    audit.audit()
    BUILD.mkdir(exist_ok=True)
    dest = ROOT / "dist" / args.arch
    dest.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BUILD) as folder:
        tmp = Path(folder)
        app = bundle(tmp,args.arch,identity)
        target = dest/app.name
        if target.exists():
            if target.is_symlink() or plistlib.loads((target/"Contents/Info.plist").read_bytes()).get("CFBundleIdentifier") != "org.mdview.workspace":
                raise ValueError("Refusing to replace an unrelated app.")
            target.rename(tmp/"old.app")
        app.rename(target)
        print(target,flush=True)
        if args.dmg:
            image = dest / f"MDView-{VERSION}-{args.arch}.dmg"
            stage = tmp/"stage"
            stage.mkdir()
            run("/usr/bin/ditto",target,stage/target.name)
            (stage/"Applications").symlink_to("/Applications")
            run("hdiutil","create","-srcfolder",stage,"-volname",NAME,"-format","UDZO","-o",tmp/image.name)
            if identity != "-":
                run("codesign","--force","--timestamp","--sign",identity,tmp/image.name)
            run("hdiutil","verify",tmp/image.name)
            os.replace(tmp/image.name,image)
            print(image)


if __name__ == "__main__":
    main()
