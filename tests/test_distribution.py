"""Distribution gates run with temporary files and mocked external commands."""
import hashlib
import io
import os
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts import audit, build, release


class DistributionTests(unittest.TestCase):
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
            (root/"preview-marks/BlossomBlack.png").write_bytes(b"unexpected")
            with patch.dict(os.environ, RELEASE_URL=""):
                with self.assertRaisesRegex(ValueError, "Unexpected local preview"):
                    build.preview_marks(root, "-")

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


if __name__ == "__main__":
    unittest.main()
