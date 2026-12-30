#!/usr/bin/env python3
"""Build a relocatable Mac app. Install for the current user only with --install."""
import argparse
import ctypes
import hashlib
import math
import os
from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
import struct
import sys
import tarfile
import tempfile
import wave
from xml.parsers.expat import ExpatError

if __package__:
    from . import appcast, audit
else:
    import appcast, audit

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".build"
ARCHIVES = {
    "arm64": ("aarch64", "608715a9847420a9928bdf8d2fb8138b85fdd688880a5f957c25513160597255"),
    "x86_64": ("x86_64", "c6383b7e07bfda82bde259e716b1a66b57e794601bc883c4a60a14d5685fa995")
}
VERSION = "0.8.0"
BUILD_NUMBER = "80"
SPARKLE = "2.11.1"
SPARKLE_DIGEST = "a2117a9371eae8058cee212525e16c0613b553ab068e66e70642e3b0a3ef9628"
WHEELS = (
    ("c7/e6/c05f595fd48046d85e8dd47f6ef9d0f2ce82ad2c263f8e04c2fdf8fdcae3/dmgbuild-2.0.0-py3-none-any.whl",
     "3d4f33f3a0def7ae2a43701a40aa6ae341f90445433694abd4bc67aab779d2f8"),
    ("48/9d/ced6d5b2d74d6b30e8afbb384fe7425e521ce963053a72984865aa6a326c/ds_store-1.3.4-py3-none-any.whl",
     "6d8ae662921846c96b03c244a92aab19a5b4fb3d9cada118fc83cace9250f049"),
    ("ef/5f/27dfff0e5ae012b4ddcf9db0357f64d51213b881dcef7d9acdedbf5ba42b/mac_alias-2.2.4-py3-none-any.whl",
     "c20f95f75d7f966dd8ea2f84c317d4ff4abee0db9cc8a13b454891c15aa04226"),
)
NAME = "mdview"
BUNDLE_ID = "org.mdview.workspace"
DOCK_PLUGIN = "mdview.docktileplugin"

# The Claude preview asset stays outside source and release builds.
PREVIEW_MARKS = {
    "Claude.png":"733f24f4c52acb15eb0fbded1cf40eb42b4ba8e62b882acac70b6234b50919a8"
}


def preview_marks(resources, identity):
    if identity != "-" or os.environ.get("RELEASE_URL"):
        raise ValueError("Preview marks are limited to local ad hoc builds.")
    source = BUILD / "preview-marks"
    target = resources / "frontend/marks"
    target.mkdir(parents=True)
    for name, digest in PREVIEW_MARKS.items():
        original = source / name
        if original.resolve() != original or not original.is_file() or original.stat().st_size > 100_000:
            raise ValueError("Missing or invalid local preview image: " + name)
        data = original.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("Unexpected local preview image: " + name)
        (target / name).write_bytes(data)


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


def cached(name, url, digest):
    archive = BUILD / name
    if not archive.exists():
        with tempfile.TemporaryDirectory(dir=BUILD) as download_dir:
            new = Path(download_dir)/"download"
            run("/usr/bin/curl", "-q", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
                "--max-time", "300", "--output", new, url)
            with new.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise SystemExit(f"Bad {name} checksum. The download was discarded.")
            os.replace(new,archive)
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise SystemExit(f"Bad {name} checksum. Remove the cached download and try again.")
    return archive


def runtime(folder, arch):
    cpu, digest = ARCHIVES[arch]
    url = ("https://github.com/astral-sh/python-build-standalone/releases/download/20261215/"
           f"cpython-3.12.16%2B20261215-{cpu}-apple-darwin-install_only_stripped.tar.gz")
    archive = cached(f"python-{arch}.tar.gz",url,digest)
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


def app_icon(tmp, files):
    source = ROOT / audit.ARTWORK
    audit.check(source)
    # Keep the unmasked artwork separate from the system's Finder icon.
    artwork = files / "mdview.png"
    shutil.copyfile(source, artwork)
    icon = tmp / "mdview.iconset"
    icon.mkdir()
    run("xcrun", "swift", "-module-cache-path", BUILD / "ClangCache",
        ROOT / "macos/Resources/Icon.swift", artwork, icon, files / "RunningIcon.png")
    run("iconutil", "-c", "icns", icon, "-o", files / "mdview.icns")


def dock_plugin(contents, arch, identity):
    plugin = contents / "PlugIns" / DOCK_PLUGIN
    name = "WorkspaceDockTile"
    binary = plugin / "Contents/MacOS" / name
    binary.parent.mkdir(parents=True)
    resources = plugin / "Contents/Resources"
    resources.mkdir()
    shutil.copyfile(contents / "Resources/RunningIcon.png", resources / "RunningIcon.png")
    info = dict(CFBundleExecutable=name, CFBundleIdentifier=BUNDLE_ID + ".docktile",
                CFBundlePackageType="BNDL", CFBundleVersion="1",
                CFBundleShortVersionString=VERSION, NSPrincipalClass=name)
    (plugin / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
    run("xcrun", "clang", "-target", arch + "-apple-macos14.0", "-fobjc-arc", "-bundle",
        "-framework", "AppKit", ROOT / "macos/Resources/DockTile.m", "-o", binary)
    sign(plugin, identity)


def sparkle(tmp):
    url = f"https://github.com/sparkle-project/Sparkle/releases/download/{SPARKLE}/Sparkle-for-Swift-Package-Manager.zip"
    archive = cached(f"Sparkle-{SPARKLE}.zip",url,SPARKLE_DIGEST)
    folder = Path(tmp)/"sparkle"
    run("/usr/bin/ditto","-x","-k",archive,folder)
    if (folder/"LICENSE").read_bytes() != (ROOT/"licenses/Sparkle.txt").read_bytes():
        raise ValueError("Review Sparkle's third-party notices.")
    return folder


def embed_sparkle(package, contents, arch, identity):
    source = package/"Sparkle.xcframework/macos-arm64_x86_64"
    target = contents/"Frameworks/Sparkle.framework"
    # Keep framework symlinks intact and distribute just the requested architecture.
    run("/usr/bin/ditto", source/target.name, target)
    version = target/"Versions/B"
    for name in ("Sparkle", "Autoupdate", "Updater.app/Contents/MacOS/Updater",
                 "XPCServices/Installer.xpc/Contents/MacOS/Installer",
                 "XPCServices/Downloader.xpc/Contents/MacOS/Downloader"):
        binary = version/name
        run("xcrun", "lipo", binary, "-thin", arch, "-output", binary)
    for name in ("XPCServices/Installer.xpc","XPCServices/Downloader.xpc","Autoupdate","Updater.app"):
        sign(version/name,identity)
    sign(target,identity)
    return source


def update_settings(tools,identity):
    url = os.environ.get("RELEASE_URL")
    if url:
        if not identity.startswith("Developer ID Application: ") or not url.startswith("https://github.com/"):
            raise ValueError("Public updates require a Developer ID identity and a GitHub release page.")
        repository = url.removeprefix("https://github.com/").removesuffix("/releases")
        if appcast.release_url(repository) != url:
            raise ValueError("Use a GitHub release page.")
    key = appcast.public_key(tools, BUNDLE_ID, None if url else BUILD/"preview-update.key")
    settings = dict(SUPublicEDKey=key,SURequireSignedFeed=True,SURequireFeedBundleIdentifier=True,
                    SUVerifyUpdateBeforeExtraction=True,SUAllowsKeyRotationBeforeExtraction=False,
                    SUEnableAutomaticChecks=False,SUAllowsAutomaticUpdates=False,SUEnableSystemProfiling=False)
    if url:
        settings.update(ReleaseURL=url,SUFeedURL=url+"/latest/download/appcast.xml")
    return settings


def verify_installer(mount, options):
    root = Path(mount)
    if (root/"Applications").readlink() != Path("/Applications"):
        raise ValueError("Unexpected installer destination.")
    # Never add Finder metadata to the signed app to hide its extension.
    run("/usr/bin/codesign", "--verify", "--deep", "--strict", root/(NAME+".app"))


def verify_copy(app):
    run("/usr/bin/codesign", "--verify", "--deep", "--strict",
        f'-R=identifier "{BUNDLE_ID}"', app)


def app_archive(tmp, app, archive):
    """Package only the app and verify the unpacked bundle, including Sparkle symlinks."""
    staged = tmp / archive.name
    unpacked = tmp / "zip-check"
    # The freshly built app has no resource forks. Avoid machine-specific AppleDouble files.
    run("/usr/bin/ditto", "-c", "-k", "--keepParent", "--norsrc", app, staged)
    run("/usr/bin/ditto", "-x", "-k", staged, unpacked)
    verify_copy(unpacked / app.name)
    os.replace(staged, archive)


def installed_mdview(target):
    """Identify the actual bundle we are asking about, including on case-insensitive volumes."""
    contents = target / "Contents"
    info = contents / "Info.plist"
    try:
        if (target.is_symlink() or contents.is_symlink() or info.is_symlink()
                or not info.is_file()):
            return None
        bundle, metadata = target.stat(), info.stat()
        plist = plistlib.loads(info.read_bytes())
        if not isinstance(plist, dict) or plist.get("CFBundleIdentifier") != BUNDLE_ID:
            return None
        return (bundle.st_dev, bundle.st_ino, bundle.st_ctime_ns,
                metadata.st_ino, metadata.st_ctime_ns)
    except (OSError, ValueError, plistlib.InvalidFileException, ExpatError):
        return None


def confirm_replacement(target):
    language = os.getenv("LC_ALL") or os.getenv("LC_MESSAGES") or os.getenv("LANG", "")
    if language.startswith("ko"):
        prompt = (f"{target}에 mdview가 설치되어 있습니다. 실행 중이라면 먼저 종료하세요.\n"
                  f"기존 앱을 방금 빌드한 mdview {VERSION} 버전으로 교체할까요? [y/N] ")
    else:
        prompt = (f"mdview is installed at {target}. Quit it first if it’s running.\n"
                  f"Replace it with the new build of mdview {VERSION}? [y/N] ")
    try:
        return input(prompt).strip().casefold() in ("y", "yes", "예", "네")
    except (EOFError, KeyboardInterrupt):
        print()
        return False


def swap_apps(staged, target):
    # Both bundles are on the same volume. Darwin exchanges the directories atomically,
    # so a failed swap leaves the original app in place. Only the staging area is cleaned up.
    rename_swap = 0x00000002  # RENAME_SWAP in sys/stdio.h
    rename = ctypes.CDLL(None, use_errno=True).renamex_np
    rename.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    if rename(os.fsencode(staged), os.fsencode(target), rename_swap) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), target)


def install_app(app):
    """Stage a verified build. Only replace a confirmed installation of this app."""
    folder = Path.home() / "Applications"
    target = folder / app.name
    if folder.is_symlink():
        raise SystemExit(f"{folder} is a symbolic link. Choose a folder in Finder instead.")
    folder.mkdir(exist_ok=True)
    conflict = f"{target} already exists. Nothing was replaced. Your new build is at {app}."
    previous = None
    if os.path.lexists(target):
        previous = installed_mdview(target)
        if previous is None:
            raise SystemExit(conflict)
        if not sys.stdin or not sys.stdin.isatty():
            raise SystemExit(f"{conflict} Run --install in Terminal to confirm replacement.")
        try:
            verify_copy(target)
        except subprocess.CalledProcessError:
            raise SystemExit(f"{conflict} The installed app could not be verified.") from None
        if not confirm_replacement(target):
            print(f"Kept {target}. Your new build is at {app}.")
            return None
    with tempfile.TemporaryDirectory(prefix=".mdview-", dir=folder) as staging:
        copy = Path(staging) / app.name
        run("/usr/bin/ditto", app, copy)
        verify_copy(copy)
        if previous is not None:
            if folder.is_symlink() or installed_mdview(target) != previous:
                raise SystemExit(f"{target} changed during installation. Nothing was replaced.")
            try:
                swap_apps(copy, target)
            except OSError as error:
                raise SystemExit(f"Could not replace {target}: {error.strerror}. Your new build is at {app}.") from error
        else:
            # A new conflict during staging has never been approved.
            run("/bin/mv", "-n", copy, folder)
            if copy.exists():
                raise SystemExit(conflict)
    return target


def disk_image(tmp, app, image):
    wheels = [str(cached(Path(path).name, "https://files.pythonhosted.org/packages/"+path, digest))
              for path,digest in WHEELS]
    sys.path[:0] = wheels
    try:
        import dmgbuild
        run("xcrun","swift","-module-cache-path",BUILD/"ClangCache",ROOT/"macos/Resources/Installer.swift",tmp)
        dmgbuild.build_dmg(str(image), NAME, settings=dict(
            files=[str(app)], symlinks={"Applications":"/Applications"},
            background=str(tmp/"Install.png"), default_view="icon-view",
            format="ULFO", filesystem="APFS", window_rect=((170,150),(640,360)),
            icon_size=112, text_size=14, create_hook=verify_installer,
            icon_locations={app.name:(152,174),"Applications":(488,174)}))
    finally:
        del sys.path[:len(wheels)]


def bundle(tmp, arch, identity, *, include_preview_marks=False):
    app = tmp / (NAME+".app")
    contents = app / "Contents"
    files = contents / "Resources"
    binary = contents / "MacOS" / NAME
    binary.parent.mkdir(parents=True)
    files.mkdir()
    os.environ["CLANG_MODULE_CACHE_PATH"] = str(BUILD / "ClangCache")
    os.environ["COPYFILE_DISABLE"] = "1"
    package = sparkle(tmp)
    updates = update_settings(package/"bin", identity)
    framework = embed_sparkle(package, contents, arch, identity)
    code = sorted(p for d in ("App","Settings","Windows") for p in (ROOT/"macos"/d).glob("*.swift"))
    run("xcrun","swiftc","-swift-version","6","-target",arch+"-apple-macos14.0","-module-cache-path",
        os.environ["CLANG_MODULE_CACHE_PATH"],"-F",framework,"-framework","Sparkle",
        "-Xlinker","-rpath","-Xlinker","@executable_path/../Frameworks","-O","-file-prefix-map",str(ROOT)+"=.","-o",binary,*code)
    app_icon(tmp, files)
    dock_plugin(contents, arch, identity)
    notification_sound(files/"Bubble.wav")
    info = dict(CFBundleName=NAME,CFBundleDisplayName=NAME,CFBundleExecutable=NAME,CFBundleIconFile="mdview.icns",
                NSHumanReadableCopyright="© 2026 Chiho Yoon and mdview contributors",
                CFBundleIdentifier=BUNDLE_ID,CFBundlePackageType="APPL",CFBundleVersion=BUILD_NUMBER,
                NSDockTilePlugIn=DOCK_PLUGIN,
                CFBundleShortVersionString=VERSION,LSMinimumSystemVersion="14.0",NSHighResolutionCapable=True,
                CFBundleDevelopmentRegion="en",CFBundleLocalizations=["en","ko"],
                NSDocumentsFolderUsageDescription="Read and edit files in the workspace you selected.",
                NSDesktopFolderUsageDescription="Open the selected workspace on your Desktop.",
                NSDownloadsFolderUsageDescription="Open the selected workspace in Downloads.")
    info.update(updates)
    with (contents/"Info.plist").open("wb") as out:
        plistlib.dump(info,out)
    for code, descriptions in {
        "en": {k:v for k,v in info.items() if k.endswith("UsageDescription")},
        "ko": dict(NSDocumentsFolderUsageDescription="선택한 워크스페이스에서 파일을 읽고 편집합니다.",
                   NSDesktopFolderUsageDescription="데스크탑에서 선택한 워크스페이스를 엽니다.",
                   NSDownloadsFolderUsageDescription="다운로드 폴더에서 선택한 워크스페이스를 엽니다.")
    }.items():
        folder = files / (code + ".lproj")
        folder.mkdir()
        (folder / "InfoPlist.strings").write_bytes(plistlib.dumps(descriptions, fmt=plistlib.FMT_BINARY))
    for path in audit.resources():
        dest = files / path.relative_to(ROOT)
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(path,dest)
    if include_preview_marks:
        preview_marks(files, identity)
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
    parser.add_argument("--install",action="store_true",help="Install in ~/Applications and ask before replacing mdview")
    parser.add_argument("--zip",action="store_true",help="Create a ZIP containing only mdview.app")
    parser.add_argument("--dmg",action="store_true")
    parser.add_argument("--preview-marks",action="store_true",help="Use local design assets in an ad hoc preview only")
    args = parser.parse_args()
    if (args.dmg or args.zip or args.install) and args.arch != "arm64":
        parser.error("Packaging and installation currently support Apple silicon only.")
    if args.zip and args.preview_marks:
        parser.error("The app ZIP cannot contain private preview marks.")
    identity = os.environ.get("SIGN_IDENTITY","-")
    os.umask(0o022)
    os.chdir(ROOT)
    audit.audit()
    BUILD.mkdir(exist_ok=True)
    dest = ROOT / "dist" / args.arch
    dest.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BUILD) as folder:
        tmp = Path(folder)
        app = bundle(tmp,args.arch,identity,include_preview_marks=args.preview_marks)
        target = dest/app.name
        if target.exists():
            if target.is_symlink() or plistlib.loads((target/"Contents/Info.plist").read_bytes()).get("CFBundleIdentifier") != BUNDLE_ID:
                raise ValueError("Refusing to replace an unrelated app.")
            target.rename(tmp/"old.app")
        app.rename(target)
        print(target,flush=True)
        if args.zip:
            archive = dest / f"{NAME}-{VERSION}-{args.arch}.zip"
            app_archive(tmp, target, archive)
            print(archive,flush=True)
        if args.dmg:
            image = dest / f"{NAME}-{VERSION}-{args.arch}.dmg"
            disk_image(tmp,target,tmp/image.name)
            if identity != "-":
                run("codesign","--force","--timestamp","--sign",identity,tmp/image.name)
            run("hdiutil","verify",tmp/image.name)
            os.replace(tmp/image.name,image)
            print(image)
            if not os.environ.get("RELEASE_URL"):
                info = plistlib.loads((target/"Contents/Info.plist").read_bytes())
                print(appcast.write(tmp/"sparkle/bin",info,image,BUILD/"preview-update.key"))
        if args.install:
            installed = install_app(target)
            if installed is not None:
                print(f"Installed {installed}")


if __name__ == "__main__":
    main()
