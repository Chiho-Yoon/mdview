"""Distribution checks with temporary files, native icon tools and mocked publishing."""
import hashlib
import io
import os
from pathlib import Path
import plistlib
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import wave
from zipfile import ZipFile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts import audit, build, release


class DistributionTests(unittest.TestCase):
    def test_reviewed_screenshots_are_documentation_only(self):
        self.assertFalse(audit.allowed("docs/images/desktop.png", audit.SOURCE))
        for name in audit.DOC_IMAGES:
            with self.subTest(name=name):
                audit.check(audit.ROOT / name)
                self.assertFalse(audit.allowed(name, audit.RESOURCES))
                with tempfile.TemporaryDirectory() as directory, patch.object(audit, "ROOT", Path(directory).resolve()):
                    copy = audit.ROOT / name
                    copy.parent.mkdir(parents=True)
                    copy.write_bytes(b"unreviewed replacement")
                    with self.assertRaisesRegex(ValueError, "screenshot"):
                        audit.check(copy)

    def test_runtime_fresh_download_and_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            contents = b"sample-interpreter"
            buffer = io.BytesIO()
            with tarfile.open(fileobj=buffer,mode="w:gz") as archive:
                executable = tarfile.TarInfo("python/bin/python3.12")
                executable.size = len(contents)
                executable.mode = 0o755
                archive.addfile(executable,io.BytesIO(contents))
            payload = buffer.getvalue()
            def download(*args):
                args[args.index("--output")+1].write_bytes(payload)
            digest = hashlib.sha256(payload).hexdigest()
            with patch.object(build,"BUILD",root), patch.object(build,"run",side_effect=download) as curl, \
                 patch.dict(build.ARCHIVES,{"arm64":("aarch64",digest)}):
                for dest in (root/"first build",root/"rebuild"):
                    build.runtime(dest,"arm64")
                    python = dest/"bin/python3.12"
                    self.assertEqual(python.read_bytes(),contents)
                    self.assertTrue(python.stat().st_mode & 0o111)
                curl.assert_called_once()
                (root/"python-arm64.tar.gz").write_bytes(b"invalid cache")
                with self.assertRaisesRegex(SystemExit,"cached download"):
                    build.runtime(root/"invalid","arm64")
                self.assertFalse((root/"invalid").exists())

    def test_bundle_allowlist(self):
        included = set(p.relative_to(audit.ROOT).as_posix() for p in audit.resources())
        for path in ("frontend/vendor/marked.min.js","frontend/vendor/purify.min.js",
                     "frontend/vendor/katex.min.js","frontend/vendor/fonts/KaTeX_Main-Regular.woff2",
                     "backend/chat/mdview-chat.py","templates/structure.json","templates/ko/structure.json",
                     "templates/ko/docs/SHARED.md","templates/ko/project/PROJECT.md",
                     "frontend/locale/ko.json","frontend/scripts/interface.js","backend/workspace/language.py",
                     "licenses/python/LICENSE.cpython.txt","LICENSE","THIRD_PARTY_NOTICES.md"):
            self.assertIn(path,included)
        for forbidden in ("frontend/vendor/config.json","backend/data.json","backend/.env","frontend/marks/Claude.png",
                          "frontend/marks/BlossomBlack.png","frontend/marks/BlossomWhite.png",
                          "templates/secret.pem","templates/reports/private.pdf","dist/image.dmg",
                          ".build/old/command.py","tests/test_public.py"):
            self.assertFalse(audit.allowed(forbidden,audit.RESOURCES))
        self.assertEqual(set(build.ARCHIVES),{"arm64","x86_64"})
        self.assertEqual(release.RELEASE_ARCHES, ("arm64",))

    def test_installer_does_not_modify_signed_bundle_metadata(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(build, "run") as run, \
             patch.object(build,"cached",return_value=Path(temp)/"fake.whl"), \
             patch.dict(sys.modules, {"dmgbuild": SimpleNamespace(build_dmg=lambda *a, **kw: verify(**kw))}):
            root = Path(temp)
            app = root/(build.NAME+".app")

            def verify(settings):
                self.assertEqual(settings["files"], [str(app)])
                self.assertEqual(settings["symlinks"], {"Applications": "/Applications"})
                self.assertFalse(settings.get("hide_extensions"))
                self.assertTrue(settings["background"].endswith("Install.png"))
                icons = settings["icon_locations"]
                self.assertLess(icons[app.name][0], icons["Applications"][0])
                self.assertEqual(icons[app.name][1], icons["Applications"][1])
                (root/"Applications").symlink_to("/Applications")
                settings["create_hook"](root, settings)
                run.assert_called_with("/usr/bin/codesign", "--verify", "--deep", "--strict", app)

            build.disk_image(root,app,root/"image.dmg")

    @unittest.skipUnless(sys.platform == "darwin", "Uses macOS ditto and mv")
    def test_standalone_zip_and_per_user_install(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            home = root / "시험 사용자"
            home.mkdir()
            app = root / "dist/mdview.app"
            versions = app / "Contents/Frameworks/Sparkle.framework/Versions"
            (versions / "B").mkdir(parents=True)
            (versions / "B/Sparkle").write_bytes(b"fixture")
            (versions / "Current").symlink_to("B")
            (app.parent / "other.txt").write_text("outside")
            archive = app.parent / "mdview.zip"

            def check_copy(bundle):
                links = bundle / versions.relative_to(app)
                self.assertEqual((links / "Current").readlink(), Path("B"))
                self.assertEqual((links / "Current/Sparkle").read_bytes(), b"fixture")

            with patch.object(Path, "home", return_value=home), \
                 patch.object(build, "verify_copy", side_effect=check_copy) as verify:
                build.app_archive(root, app, archive)
                with ZipFile(archive) as packaged:
                    self.assertEqual({p.split("/")[0] for p in packaged.namelist()}, {"mdview.app"})
                    self.assertFalse(any("/._" in p for p in packaged.namelist()))
                installed = build.install_app(app)
                self.assertEqual(installed, home / "Applications/mdview.app")
                self.assertEqual(verify.call_count, 2)
                check_copy(installed)
                check_copy(app)
                (installed / "keep").write_text("previous copy")
                with self.assertRaisesRegex(SystemExit, "already exists"):
                    build.install_app(app)
                self.assertEqual((installed / "keep").read_text(), "previous copy")
                self.assertFalse((installed / app.name).exists())

    @unittest.skipUnless(sys.platform == "darwin", "Uses macOS ditto and mv")
    def test_install_preserves_a_conflict_appearing_during_copy(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            app = root / "mdview.app"
            app.mkdir()
            (app / "new").touch()
            target = root / "Applications/mdview.app"
            with patch.object(Path, "home", return_value=root), \
                 patch.object(build, "verify_copy", side_effect=lambda _: target.mkdir()):
                with self.assertRaisesRegex(SystemExit, "already exists"):
                    build.install_app(app)
            self.assertEqual(list(target.iterdir()), [])
            self.assertEqual(list(target.parent.iterdir()), [target])

    def test_install_rejects_links_before_copying(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            folder = root / "Applications"
            folder.mkdir()
            (folder / "mdview.app").symlink_to("absent")
            with patch.object(Path, "home", return_value=root), patch.object(build, "run") as run:
                with self.assertRaisesRegex(SystemExit, "already exists"):
                    build.install_app(root / "mdview.app")
                run.assert_not_called()

    def test_private_preview_marks_cannot_enter_the_app_zip(self):
        with patch.object(sys, "argv", ["build.py", "--arch", "arm64", "--zip", "--preview-marks"]), \
             patch.object(sys, "stderr", io.StringIO()) as error, patch.object(build, "bundle") as make:
            with self.assertRaises(SystemExit):
                build.main()
            self.assertIn("private preview marks", error.getvalue())
            make.assert_not_called()

    def test_preview_images_are_local_and_never_enter_releases(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(build, "BUILD", Path(temp).resolve()):
            root = Path(temp).resolve()
            with self.assertRaisesRegex(ValueError, "local ad hoc"):
                build.preview_marks(root, "Developer ID Application: test")
            with patch.dict(os.environ, RELEASE_URL="https://example.org"):
                with self.assertRaisesRegex(ValueError, "local ad hoc"):
                    build.preview_marks(root, "-")
            self.assertFalse((root/"frontend").exists())
            (root/"preview-marks").mkdir()
            (root/"preview-marks/Claude.png").write_bytes(b"unexpected")
            with patch.dict(os.environ, RELEASE_URL=""):
                with self.assertRaisesRegex(ValueError, "Unexpected local preview"):
                    build.preview_marks(root, "-")

    def test_only_reviewed_logo_is_allowed(self):
        original = audit.ROOT / audit.ARTWORK
        audit.check(original)
        self.assertFalse(audit.allowed("macos/Resources/Other.png", audit.SOURCE))
        with tempfile.TemporaryDirectory() as temp, patch.object(audit, "ROOT", Path(temp).resolve()):
            copy = audit.ROOT / audit.ARTWORK
            copy.parent.mkdir(parents=True)
            copy.write_bytes(original.read_bytes() + b"unreviewed metadata")
            with self.assertRaisesRegex(ValueError, "replacement artwork"):
                audit.check(copy)

    @unittest.skipUnless(sys.platform == "darwin", "Uses the macOS icon utility")
    def test_installed_icon_and_retina_representations(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp).resolve()
            files = folder / "Resources"
            files.mkdir()
            build.app_icon(folder, files)
            self.assertEqual((files / "mdview.png").read_bytes(), (audit.ROOT / audit.ARTWORK).read_bytes())
            dock = (files / "RunningIcon.png").read_bytes()
            self.assertEqual(struct.unpack(">IIBB", dock[16:26]), (1024, 1024, 8, 6))
            self.assertNotEqual(dock, (files / "mdview.png").read_bytes())
            unpacked = folder / "Check.iconset"
            build.run("iconutil", "-c", "iconset", files / "mdview.icns", "-o", unpacked)
            expected = {f"icon_{points}x{points}{suffix}.png": points * scale
                        for points in (16, 32, 128, 256, 512) for scale, suffix in ((1, ""), (2, "@2x"))}
            self.assertEqual({p.name for p in unpacked.glob("*.png")}, set(expected))
            for filename, size in expected.items():
                with self.subTest(file=filename):
                    header = (unpacked / filename).read_bytes()[:26]
                    self.assertEqual(header[:8], b"\x89PNG\r\n\x1a\n")
                    self.assertEqual(struct.unpack(">IIBB", header[16:26]), (size, size, 8, 6))  # RGBA

    @unittest.skipUnless(sys.platform == "darwin", "Builds a native Dock tile plug-in")
    def test_pinned_icon_plugin_is_self_contained(self):
        with tempfile.TemporaryDirectory() as temp:
            contents = Path(temp).resolve() / "Contents"
            files = contents / "Resources"
            files.mkdir(parents=True)
            icon = (audit.ROOT / audit.ARTWORK).read_bytes()
            (files / "RunningIcon.png").write_bytes(icon)
            build.dock_plugin(contents, "arm64", "-")
            plugin = contents / "PlugIns" / build.DOCK_PLUGIN
            metadata = plistlib.loads((plugin / "Contents/Info.plist").read_bytes())
            self.assertEqual(metadata["CFBundleIdentifier"], build.BUNDLE_ID + ".docktile")
            self.assertEqual(metadata["NSPrincipalClass"], "WorkspaceDockTile")
            self.assertEqual(metadata["CFBundlePackageType"], "BNDL")
            self.assertTrue((plugin / "Contents/MacOS" / metadata["CFBundleExecutable"]).is_file())
            self.assertEqual((plugin / "Contents/Resources/RunningIcon.png").read_bytes(), icon)
            build.run("codesign", "--verify", "--strict", plugin)

    def test_generated_sound(self):
        with tempfile.TemporaryDirectory() as temp:
            clip=Path(temp)/"test.wav"
            build.notification_sound(clip)
            with wave.open(str(clip),"rb") as sound:
                self.assertEqual(sound.getnchannels(),1)
                self.assertEqual(sound.getsampwidth(),2)
                self.assertTrue(0.60 < sound.getnframes()/sound.getframerate() < 0.65)
                self.assertTrue(any(sound.readframes(sound.getnframes())))

    def test_apple_submission_blocked_without_signing(self):
        with patch.object(audit,"audit"), patch.object(release,"output",side_effect=["","abc"]), \
             patch.object(release,"run") as command, patch.dict(os.environ,{"SIGN_IDENTITY":"-"}), \
             patch.object(sys,"argv",["release.py","example/mdview","--submit-to-apple"]):
            with self.assertRaisesRegex(SystemExit,"Developer ID"):
                release.main()
            command.assert_not_called()

    def test_apple_rejection_stops_before_stapling(self):
        with patch.object(release,"run") as command, patch.object(release,"output",return_value='{"status":"Invalid","id":"test"}'):
            with self.assertRaisesRegex(SystemExit,"not accepted"):
                release.notarize("arm64","profile","example/mdview")
            self.assertFalse(any("staple" in call.args for call in command.call_args_list))

    def test_no_draft_without_receipt(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(release,"ROOT",Path(tmp)), \
             patch.object(audit,"audit"), patch.object(release,"output",side_effect=["","abc"]), \
             patch.object(release,"run") as command, \
             patch.object(sys,"argv",["release.py","example/mdview","--github-draft","--notes",__file__]):
            with self.assertRaisesRegex(SystemExit,"Notarize"):
                release.main()
            command.assert_not_called()


@unittest.skipUnless(sys.platform == "darwin", "Uses ditto and macOS directory exchange")
class ReplacementTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=root))
        self.enterContext(patch.object(sys, "stdin", SimpleNamespace(isatty=lambda: True)))
        self.enterContext(patch.object(sys, "stdout", io.StringIO()))
        self.ask = self.enterContext(patch("builtins.input", return_value="y"))
        self.verify = self.enterContext(patch.object(build, "verify_copy"))
        self.target = root / "Applications/mdview.app"
        self.source = root / "dist/mdview.app"
        for app, label in [(self.target, "old"), (self.source, "new")]:
            (app / "Contents").mkdir(parents=True)
            (app / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": build.BUNDLE_ID}))
            (app / label).touch()

    def assert_kept(self):
        self.assertTrue((self.target / "old").is_file())
        self.assertFalse((self.target / "new").exists())
        self.assertTrue((self.source / "new").is_file())
        self.assertEqual(list(self.target.parent.iterdir()), [self.target])

    def test_explicit_confirmation_exchanges_only_the_installed_bundle(self):
        with patch.dict(os.environ, LC_ALL="ko_KR.UTF-8"):
            self.assertEqual(build.install_app(self.source), self.target)
        prompt = self.ask.call_args.args[0]
        self.assertIn(str(self.target), prompt)
        self.assertIn("교체할까요? [y/N]", prompt)
        self.assertEqual(self.verify.call_count, 2)
        self.assertFalse((self.target / "old").exists())
        self.assertTrue((self.target / "new").is_file())
        self.assertTrue((self.source / "new").is_file())
        self.assertEqual(list(self.target.parent.iterdir()), [self.target])

    def test_default_no_invalid_input_and_interruptions_keep_both_copies(self):
        for answer in ("", "n", "maybe", EOFError, KeyboardInterrupt):
            with self.subTest(answer=answer):
                self.ask.side_effect = [answer]
                self.assertIsNone(build.install_app(self.source))
                self.assert_kept()

    def test_no_confirmation_from_a_pipe(self):
        with patch.object(sys, "stdin", io.StringIO("y\n")):
            with self.assertRaisesRegex(SystemExit, "Terminal"):
                build.install_app(self.source)
        self.ask.assert_not_called()
        self.assert_kept()

    def test_unrelated_or_malformed_bundle_never_prompts(self):
        for info in (plistlib.dumps({"CFBundleIdentifier": "example.other"}), b"<?xml version='1.0'?><plist>"):
            (self.target / "Contents/Info.plist").write_bytes(info)
            with self.assertRaisesRegex(SystemExit, "already exists"):
                build.install_app(self.source)
            self.ask.assert_not_called()
            self.assert_kept()

    def test_invalid_signatures_cannot_replace_an_install(self):
        failure = subprocess.CalledProcessError(1, "codesign")
        self.verify.side_effect = failure
        with self.assertRaisesRegex(SystemExit, "could not be verified"):
            build.install_app(self.source)
        self.ask.assert_not_called()
        self.assert_kept()
        self.verify.side_effect = [None, failure]
        with self.assertRaises(subprocess.CalledProcessError):
            build.install_app(self.source)
        self.assert_kept()

    def test_rechecks_the_app_after_confirmation(self):
        def change_bundle(_):
            info = self.target / "Contents/Info.plist"
            info.rename(info.with_suffix(".old"))
            info.write_bytes(info.with_suffix(".old").read_bytes())
            return "yes"

        self.ask.side_effect = change_bundle
        with self.assertRaisesRegex(SystemExit, "changed during installation"):
            build.install_app(self.source)
        self.assert_kept()

    def test_failed_swap_leaves_both_bundles_in_place(self):
        with patch.object(build, "swap_apps", side_effect=OSError(5, "swap failed")):
            with self.assertRaisesRegex(SystemExit, "swap failed"):
                build.install_app(self.source)
        self.assert_kept()


if __name__ == "__main__":
    unittest.main()
