"""Distribution gates run with temporary files and mocked external commands."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts import audit, build, release


class DistributionTests(unittest.TestCase):
    def test_bundle_allowlist(self):
        included = set(p.relative_to(audit.ROOT).as_posix() for p in audit.resources())
        for path in ("frontend/vendor/marked.min.js","frontend/vendor/purify.min.js",
                     "frontend/vendor/katex.min.js","frontend/vendor/fonts/KaTeX_Main-Regular.woff2",
                     "backend/chat/mdview-chat.py","templates/structure.json",
                     "licenses/python/LICENSE.cpython.txt","LICENSE","THIRD_PARTY_NOTICES.md"):
            self.assertIn(path,included)
        for forbidden in ("frontend/vendor/config.json","backend/data.json","backend/.env",
                          "templates/secret.pem","templates/reports/private.pdf","dist/image.dmg",
                          ".build/old/command.py","tests/test_public.py"):
            self.assertFalse(audit.allowed(forbidden,audit.RESOURCES))
        self.assertEqual(set(build.ARCHIVES),{"arm64","x86_64"})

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
