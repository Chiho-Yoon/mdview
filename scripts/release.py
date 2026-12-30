#!/usr/bin/env python3
"""Opt-in signing, notarization and drafting. Never changes repo visibility or publishes a release."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import tempfile
import subprocess
import sys

if __package__:
    from . import audit, build
else:
    import audit, build

ROOT = build.ROOT
TAG = "v" + build.VERSION
RELEASE_ARCHES = ("arm64",)


def output(*args):
    return subprocess.check_output(list(map(str,args)),cwd=ROOT,text=True).strip()


def run(*args, **kwargs):
    subprocess.run(list(map(str,args)),check=True,cwd=ROOT,**kwargs)


def artifact(arch):
    return ROOT / "dist" / arch / f"{build.NAME}-{build.VERSION}-{arch}.dmg"


def check_dmg(image):
    run("codesign","--verify","--strict","--verbose=2",image)
    run("hdiutil","verify",image)
    run("xcrun","stapler","validate",image)
    run("spctl","--assess","--type","open","--context","context:primary-signature","--verbose=2",image)


def notarize(arch, profile, repository):
    env = dict(os.environ, RELEASE_URL=build.appcast.release_url(repository))
    run(sys.executable, "scripts/build.py", "--arch",arch,"--dmg",env=env)
    app = artifact(arch).parent / (build.NAME + ".app")
    run("codesign","--verify","--deep","--strict","--verbose=2",app)
    image = artifact(arch)
    result = json.loads(output("xcrun","notarytool","submit",image,"--keychain-profile",profile,
                               "--wait","--output-format","json"))
    if result.get("status") != "Accepted":
        raise SystemExit("Notarization was not accepted. Inspect the Apple submission " + str(result.get("id","")))
    run("xcrun","stapler","staple",image)
    check_dmg(image)


def checksums(files):
    result = []
    for file in files:
        with file.open("rb") as stream:
            result.append(hashlib.file_digest(stream,"sha256").hexdigest()+"  "+file.name+"\n")
    return "".join(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository",help="GitHub owner/name used to build the release link")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--submit-to-apple",action="store_true",
                       help="Build and submit the signed disk image to Apple's notary service")
    group.add_argument("--github-draft",action="store_true",
                       help="Upload the verified image to a draft release for the existing version tag")
    parser.add_argument("--notes",type=Path,help="Reviewed Markdown release notes for the draft")
    args = parser.parse_args()
    try:
        channel = build.appcast.release_url(args.repository)
    except ValueError:
        parser.error("Use owner/name.")
    audit.audit()
    if output("git","status","--porcelain"):
        raise SystemExit("Commit reviewed changes first.")
    head = output("git","rev-parse","HEAD")
    manifest = ROOT / "dist" / "SHA256SUMS"
    receipt = ROOT / "dist" / "notarized.json"
    images = [artifact(arch) for arch in RELEASE_ARCHES]
    files = [*images, images[0].parent / "appcast.xml"]
    if args.submit_to_apple:
        if not os.environ.get("SIGN_IDENTITY","").startswith("Developer ID Application: "):
            raise SystemExit("Set SIGN_IDENTITY to the full Developer ID Application identity.")
        profile = os.environ.get("NOTARY_PROFILE")
        if not profile:
            raise SystemExit("Set NOTARY_PROFILE to a stored notarytool keychain profile.")
        for arch in RELEASE_ARCHES:
            notarize(arch,profile,args.repository)
        # Stapling changes the bytes of the DMG. Sign the final image and then the feed.
        app = images[0].parent / (build.NAME + ".app")
        info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
        if info.get("ReleaseURL") != channel:
            raise SystemExit("Unexpected release channel.")
        with tempfile.TemporaryDirectory(dir=build.BUILD) as tmp:
            build.appcast.write(build.sparkle(tmp) / "bin", info, images[0])
        text = checksums(files)
        manifest.write_text(text)
        receipt.write_text(json.dumps(dict(commit=head,repository=args.repository,checksums=text)))
        print("The signed image is notarized. Verify installation on clean Macs before drafting a release.")
        return
    if not args.notes or not args.notes.is_file():
        parser.error("Provide reviewed release notes with --notes.")
    if not receipt.exists() or not manifest.exists() or not all(p.is_file() for p in files):
        raise SystemExit("Notarize the release first.")
    expected = dict(commit=head,repository=args.repository,checksums=checksums(files))
    if json.loads(receipt.read_text()) != expected or manifest.read_text() != expected["checksums"]:
        raise SystemExit("The binaries, commit or target repository changed after notarization.")
    for image in images:
        check_dmg(image)
    tagged = output("gh","api",f"repos/{args.repository}/commits/{TAG}","--jq",".sha")
    if tagged != head:
        raise SystemExit(f"The remote {TAG} tag must point at the reviewed commit.")
    run("gh","release","create",TAG,"--repo",args.repository,"--verify-tag","--draft",
        "--title",build.NAME + " " + build.VERSION,"--notes-file",args.notes.resolve(),*files,manifest)


if __name__ == "__main__":
    main()
