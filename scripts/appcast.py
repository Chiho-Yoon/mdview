"""Sign the exact DMG and a bundle-bound, single-release Sparkle feed."""
import base64
import os
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory


NS = "http://www.andymatuschak.org/xml-namespaces/sparkle"
ET.register_namespace("sparkle", NS)


def release_url(repository):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+", repository) or repository.split("/")[1] in (".", ".."):
        raise ValueError("Use a GitHub owner/repository.")
    return "https://github.com/" + repository + "/releases"


def public_key(tools, bundle_id, preview_key=None):
    if preview_key is None:
        # Never create or export a production private key in a build.
        command = [tools/"generate_keys", "--account", bundle_id, "-p"]
    else:
        root = Path(__file__).resolve().parents[1]
        command = ["xcrun", "swift", "-module-cache-path", preview_key.parent/"ClangCache",
                   root/"macos/Resources/PreviewKey.swift", preview_key]
    result = subprocess.check_output(command, text=True).strip()
    if len(base64.b64decode(result,validate=True)) != 32:
        raise ValueError("Invalid Sparkle public key.")
    return result


def write(tools, app_info, image, preview_key=None):
    version = app_info["CFBundleShortVersionString"]
    bundle_id = app_info["CFBundleIdentifier"]
    base = app_info.get("ReleaseURL")
    if bool(base) != (preview_key is None) or not all(app_info.get(k) for k in
            ("SURequireSignedFeed", "SURequireFeedBundleIdentifier", "SUVerifyUpdateBeforeExtraction")):
        raise ValueError("Invalid update channel or signature policy.")
    if app_info["SUPublicEDKey"] != public_key(tools, bundle_id, preview_key):
        raise ValueError("The signing key does not match this build.")
    if image.name != f"mdview-{version}-arm64.dmg":
        raise ValueError("Unexpected update image name.")
    signer = [tools/"sign_update"]
    signer.extend(["--account", bundle_id] if base else ["--ed-key-file", preview_key])
    signature = subprocess.check_output([*signer, "-p", image], text=True).strip()
    if len(base64.b64decode(signature,validate=True)) != 64:
        raise ValueError("Invalid Sparkle signature.")
    subprocess.run([*signer, "--verify", image, signature], check=True, stdout=subprocess.DEVNULL)
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = app_info["CFBundleDisplayName"]
    ET.SubElement(channel, f"{{{NS}}}bundleIdentifier").text = bundle_id
    item = ET.SubElement(channel, "item")
    ET.SubElement(item, "title").text = f"{app_info['CFBundleDisplayName']} {version}"
    for k,v in (("version",app_info["CFBundleVersion"]), ("shortVersionString",version),
                ("minimumSystemVersion",app_info["LSMinimumSystemVersion"])):
        ET.SubElement(item, f"{{{NS}}}{k}").text = v
    url = f"{base}/download/v{version}/{image.name}" if base else image.name
    ET.SubElement(item, "enclosure", {"url":url, "length":str(image.stat().st_size),
                                     "type":"application/octet-stream", f"{{{NS}}}edSignature":signature})
    ET.indent(rss)
    with TemporaryDirectory(dir=image.parent) as tmp:
        feed = Path(tmp)/"appcast.xml"
        ET.ElementTree(rss).write(feed,encoding="utf-8",xml_declaration=True)
        subprocess.run([*signer, "-p", feed],check=True)
        subprocess.run([*signer, "--verify", feed], check=True,stdout=subprocess.DEVNULL)
        final = image.parent/feed.name
        os.replace(feed,final)
        return final
