"""Local update transport, feed policy and mocked release handoff."""
import base64
from http.client import HTTPConnection
import os
from pathlib import Path
import plistlib
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import appcast, audit, build, release


class Updates(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.image = self.root / f"mdview-{build.VERSION}-arm64.dmg"
        self.image.write_bytes(b"test-image")
        self.channel = "https://github.com/example/mdview/releases"
        self.info = dict(CFBundleIdentifier=build.BUNDLE_ID, CFBundleDisplayName=build.NAME,
                         CFBundleVersion=build.BUILD_NUMBER, CFBundleShortVersionString=build.VERSION,
                         LSMinimumSystemVersion="14.0")

    def test_channels_and_signing_policy(self):
        with patch.object(appcast, "public_key", return_value="key") as key, \
             patch.dict(os.environ, RELEASE_URL=""):
            local = build.update_settings(self.root, "-")
            self.assertNotIn("SUFeedURL", local)
            self.assertEqual(key.call_args.args[-1], build.BUILD / "preview-update.key")
            os.environ["RELEASE_URL"] = self.channel
            with self.assertRaises(ValueError):
                build.update_settings(self.root, "-")
            public = build.update_settings(self.root, "Developer ID Application: Test")
            self.assertEqual(public["SUFeedURL"], self.channel + "/latest/download/appcast.xml")
            self.assertIsNone(key.call_args.args[-1])
            for data in (local, public):
                self.assertTrue(data["SURequireSignedFeed"])
                self.assertTrue(data["SURequireFeedBundleIdentifier"])
                self.assertTrue(data["SUVerifyUpdateBeforeExtraction"])
                self.assertFalse(data["SUEnableAutomaticChecks"])
                self.assertFalse(data["SUAllowsAutomaticUpdates"])
                self.assertFalse(data["SUEnableSystemProfiling"])
            for url in ("https://example.org", self.channel+"/other", "https://github.com/a/../releases"):
                os.environ["RELEASE_URL"] = url
                with self.assertRaises(ValueError):
                    build.update_settings(self.root, "Developer ID Application: Test")

    def test_feed_targets_final_image_and_rejects_mismatched_key(self):
        sig = base64.b64encode(bytes(64)).decode()
        with patch.object(appcast, "public_key", return_value="public"), \
             patch.object(subprocess, "check_output", return_value=sig) as sign, \
             patch.object(subprocess, "run") as run:
            for channel in ("", self.channel):
                with self.subTest(channel=channel), patch.dict(os.environ, RELEASE_URL=channel):
                    info = self.info | build.update_settings(self.root, "Developer ID Application: Test")
                    key = None if channel else self.root / "preview.key"
                    feed = appcast.write(self.root, info, self.image, key)
                    self.assertEqual(sign.call_args.args[0][-1], self.image)
                    self.assertIn("--account" if channel else "--ed-key-file", sign.call_args.args[0])
                    self.assertIn("--verify", run.call_args.args[0])
                    rss = ET.parse(feed).getroot()
                    ns = "{" + appcast.NS + "}"
                    self.assertEqual(rss.findtext("channel/" + ns + "bundleIdentifier"), build.BUNDLE_ID)
                    item = rss.find("channel/item")
                    self.assertEqual(rss.findtext("channel/title"), "mdview")
                    self.assertEqual(item.findtext("title"), "mdview " + build.VERSION)
                    self.assertEqual(item.findtext(ns + "version"), build.BUILD_NUMBER)
                    enc = item.find("enclosure")
                    prefix = f"{channel}/download/v{build.VERSION}/" if channel else ""
                    self.assertEqual(enc.get("url"), prefix + self.image.name)
                    self.assertEqual(enc.get("length"), str(self.image.stat().st_size))
                    self.assertEqual(enc.get(ns+"edSignature"), sig)
                    for override in (dict(SUPublicEDKey="other"), dict(SURequireSignedFeed=False)):
                        with self.assertRaises(ValueError):
                            appcast.write(self.root, info | override, self.image, key)
                    with self.assertRaises(ValueError):
                        appcast.write(self.root, info, self.image, self.root / "wrong" if channel else None)

    def test_local_check_is_private_and_exits_with_parent(self):
        (self.root/"appcast.xml").write_bytes(b"test-feed")
        (self.root/"private.txt").write_bytes(b"private")
        (self.root/"mdview-1.2.3-arm64.dmg").symlink_to("private.txt")
        with subprocess.Popen([sys.executable, "-I", "-B", ROOT/"backend/server/updates.py", self.root],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
            try:
                url = urlsplit(child.stdout.readline().decode().strip())
                self.assertEqual(url.hostname, "127.0.0.1")
                prefix = url.path.rpartition("/")[0] + "/"
                self.assertGreater(len(prefix), 32)

                def request(path, method="GET", headers=None):
                    conn = HTTPConnection(url.hostname, url.port, timeout=3)
                    try:
                        conn.request(method, path, headers=headers or {})
                        reply = conn.getresponse()
                        return reply.status, reply.read()
                    finally:
                        conn.close()

                self.assertEqual(request(url.path+"?test"), (200, b"test-feed"))
                self.assertEqual(request(prefix+self.image.name, "HEAD"), (200, b""))
                self.assertEqual(request(prefix+self.image.name), (200, self.image.read_bytes()))
                for path in ("/appcast.xml", prefix+"private.txt", prefix+"../appcast.xml",
                             prefix+"mdview-1.2.3-arm64.dmg", prefix+"%2Fappcast.xml"):
                    self.assertEqual(request(path)[0], 404)
                for headers in ({"Host":"example.org"}, {"Origin":"https://example.org"}):
                    self.assertEqual(request(url.path, headers=headers)[0], 404)
                child.stdin.close()
                self.assertEqual(child.wait(timeout=4), 0)
            finally:
                if child.poll() is None:
                    child.kill()

    def test_release_signs_after_stapling_and_binds_receipt(self):
        dest = self.root / "dist/arm64"
        contents = dest / (build.NAME + ".app") / "Contents"
        contents.mkdir(parents=True)
        (contents/"Info.plist").write_bytes(plistlib.dumps(dict(ReleaseURL=self.channel)))
        image = dest / self.image.name
        feed = dest / "appcast.xml"

        def sign(tools, info, file):
            self.assertEqual(file.read_bytes(), b"stapled")
            feed.write_bytes(b"signed")

        with patch.object(release, "ROOT", self.root), patch.object(build, "BUILD", self.root), \
             patch.object(build, "sparkle", return_value=self.root), patch.object(audit,"audit"), \
             patch.object(release,"output",side_effect=["","abc","","abc","abc","","abc"]), \
             patch.object(release,"run") as run, patch.object(release,"check_dmg"), patch("builtins.print"), \
             patch.object(release,"notarize", side_effect=lambda *args:image.write_bytes(b"stapled")), \
             patch.object(appcast,"write",side_effect=sign), \
             patch.dict(os.environ,SIGN_IDENTITY="Developer ID Application: Test", NOTARY_PROFILE="test"), \
             patch.object(sys,"argv",["release.py","example/mdview","--submit-to-apple"]):
            release.main()
            self.assertIn("appcast.xml", (dest.parent/"SHA256SUMS").read_text())
            sys.argv[2:] = ["--github-draft", "--notes", __file__]
            release.main()
            self.assertIn(feed, run.call_args.args)
            feed.write_bytes(b"changed")
            with self.assertRaisesRegex(SystemExit, "changed"):
                release.main()
            run.assert_called_once()
