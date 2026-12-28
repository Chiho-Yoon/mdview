"""First-run and account tests. Never open a real Terminal or use an actual account."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from unittest.mock import patch

from test_isolation import Service
from test_public import BASE, Isolated, layout, store, tools
from workspace import language


class SetupTests(Isolated):
    def test_first_open_and_restart(self):
        info = self.call("info")
        self.assertEqual(info["language"], "")
        self.assertIs(info["setupComplete"], False)
        self.assertTrue(all(not item["enabled"] for item in info["tools"]))
        # Completing the language step and skipping to Welcome are separate events.
        self.call("configure", values={"language": "ko"})
        self.assertFalse(self.call("info")["setupComplete"])
        self.call("configure", values={"setupComplete": True})
        script = BASE / "backend/command.py"
        check = subprocess.run([sys.executable, "-I", "-B", script], input='{"op":"info"}',
                               text=True, capture_output=True, check=True)
        later = json.loads(check.stdout)["result"]
        self.assertTrue(later["setupComplete"])
        self.assertEqual(later["language"], "ko")
        self.assertEqual(later["builtin"], layout.builtin("ko"))
        for bad in ({"language":"fr"}, {"language":None}, {"setupComplete":1}, {"setupComplete":"false"}):
            with self.assertRaises(ValueError):
                self.call("configure", values=bad)
        self.assertEqual(self.call("info")["language"], "ko")

    def test_check_destination_does_not_create_or_grant_trust(self):
        parent = {"parent":str(self.temp), "name":"연구 资料 (2026)"}
        before = store.workspaces()
        result = self.call("checkFolder", **parent)
        self.assertFalse(Path(result["path"]).exists())
        self.assertEqual(store.workspaces(), before)
        link = self.temp / "alias"
        link.symlink_to(self.temp / "missing")
        for name in ("alias", self.root.name, "bad/name", "..", " "):
            with self.assertRaises(ValueError):
                self.call("checkFolder", parent=str(self.temp), name=name)
        with self.assertRaises(ValueError):
            self.call("checkFolder", parent=str(store.support()), name="folder")
        self.assertFalse(self.call("open", path=str(self.root))["trusted"])
        self.assertEqual(list(self.root.iterdir()), [])
        item = self.call("new", **parent)
        self.assertTrue(item["trusted"])
        self.assertEqual(list(Path(item["root"]).iterdir()), [])
        with self.assertRaises(ValueError):
            self.call("new", **parent)

    def test_builtin_follows_locale_custom_template_and_files_stay_literal(self):
        self.call("default", layout=layout.builtin("en"))
        self.call("configure", values={"language":"ko"})
        current = self.call("info")["structure"]
        self.assertEqual(current, layout.builtin("ko"))
        plan = self.call("preview", layout=current)["changes"]
        self.assertEqual(list(self.root.iterdir()), [])
        self.call("apply", layout=current, expected=plan)
        self.call("project", action="new", name="표본 A")
        note = self.root / "projects/표본 A/PROJECT.md"
        self.assertIn("연구 목표", note.read_text())
        content = {f:f.read_bytes() for f in self.root.rglob("*") if f.is_file()}
        update = dict(current, instructions="Keep these notes: 편집, Save, PROJECT.md")
        self.call("default", layout=update)
        self.call("configure", values={"language":"en"})
        info = self.call("info")
        self.assertEqual(info["structure"], update)
        self.assertEqual(info["builtin"], layout.builtin("en"))
        for f, text in content.items():
            self.assertEqual(f.read_bytes(), text)
        self.call("project",action="new",name="Edit")
        header = (self.root/"README.md").read_text()
        self.assertIn("| 프로젝트 | 상태 | 최근 변경 |", header)
        self.assertIn("[Edit]", header)
        self.assertEqual((self.root/"projects/Edit/PROJECT.md").read_text(), note.read_text())

    def test_setup_drafts_respect_provider_and_mode(self):
        server = Service(self.wid)
        self.addCleanup(server.stop)
        original = dict(layout.builtin(), instructions='Test only </script> {0} 그리고 문서')
        self.call("default", layout=original)
        for code, text in [("ko", "한 번에 한 가지"), ("en", "one question at a time")]:
            self.call("configure", values={"language":code})
            prompt = self.call("interview")["prompt"]
            self.assertIn(text, prompt)
            self.assertTrue(prompt.endswith(json.dumps(original, ensure_ascii=False, indent=2)))
            for prefix in ("c0de0001", "00ab0001"):
                for mode in ("plan", "chat"):
                    path = "/__mdview/chat?sid=" + prefix + "-1234-1234-1234-123456789123&setup=" + mode
                    status, body = server.request(path)
                    self.assertEqual(status, 200)
                    page = body.decode()
                    self.assertIn('<html lang="'+code+'">', page)
                    self.assertNotIn("Test only </script>", page)
                    start = page.index('{"defaultMode":')
                    cfg, _ = json.JSONDecoder().raw_decode(page[start:])
                    expected = "read-only" if prefix == "c0de0001" else "manual"
                    self.assertEqual(cfg["defaultMode"], "plan" if mode == "plan" else expected)
                    self.assertEqual(cfg["starter"], prompt if mode == "plan" else layout.assistant_prompt(original,plan=False))
                    self.assertEqual("Plan" in cfg["starter"], mode == "plan")
                    self.assertFalse(cfg["connected"])
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertFalse(any((self.data / "chats").glob("**/*.json*")))

    def test_translation_keys_and_placeholders(self):
        translations = language.catalog("ko")
        for search_dir, extension, pattern in (
            ("macos", "*.swift", r'\bL\("([^"\\]*)"'),
            ("frontend/scripts", "*.js", r'\bui\("([^"\\]*)"'),
            ("backend", "*.py", r'\btr\("([^"\\]*)"')
        ):
            for path in (BASE / search_dir).rglob(extension):
                for key in re.findall(pattern, path.read_text()):
                    self.assertIn(key, translations, f"{path.name}: {key}")
        for key, value in translations.items():
            self.assertTrue(value.strip())
            self.assertCountEqual(re.findall(r"\{\d+\}",key), re.findall(r"\{\d+\}",value), key)
        self.call("configure", values={"language":"ko"})
        self.assertEqual(language.text("Question from {0}", "{0}"), "{0} 질문")
        self.assertEqual(language.text("Save"), "저장")


class AccountTests(Isolated):
    def test_prior_composer_and_usage_cannot_cross_account_switch(self):
        store.trust(self.wid, True)
        store.configure(codexEnabled=True, codexPath="/usr/bin/false")
        service = Service(self.wid)
        self.addCleanup(service.stop)
        sid = "c0de0001-7777-1111-3333-444444444444"
        def sample():
            store.write(self.data/"codex-limits.json", {"at":time.time(),"w":{"five_hour":0.3}})
        def quota():
            return json.loads(service.request("/__mdview/usage")[1])["codex"]
        sample()
        self.assertEqual(quota()["5h"]["left"], 70)
        self.call("tool",tool="codex",action="disconnect")
        store.configure(codexEnabled=True)
        changed = store.settings()["codexChangedAt"]
        self.assertEqual(quota(), {})
        sample()
        self.assertEqual(quota()["5h"]["left"], 70)
        for stale in (0, changed-1):
            response=service.send(sid,kind="user",text="unsent draft",connection=stale)
            self.assertEqual(response, {"ok":False,"error":"account_changed"})
        self.assertFalse((self.data/"runs"/sid).exists())
        claim = self.data / "runs" / sid
        claim.mkdir(parents=True)
        store.write(claim/"runner.json", {"started":changed-1})
        response=service.send(sid,kind="user",text="unsent draft",connection=changed)
        self.assertEqual(response, {"ok":False,"error":"previous_account"})
        self.assertFalse((claim/"inbox.jsonl").exists())
        self.assertTrue(service.send(sid,kind="shutdown",connection=0)["ok"])

    def test_passive_refresh_never_starts_a_disconnected_tool(self):
        with patch.object(tools,"probe",side_effect=AssertionError("unexpected probe")):
            for name in ("codex","claude","gh"):
                result = self.call("tool", tool=name, action="refresh")
                self.assertFalse(result["enabled"])
                with self.assertRaises(ValueError):
                    self.call("tool", tool=name, action="switch")
        self.assertFalse(any(store.settings().get(name+"Enabled") for name in ("codex","claude","gh")))

    def test_account_status_is_memory_only_and_expiration_disables_it(self):
        cli = self.temp / "demo claude"
        cli.write_text("""#!/bin/sh
case "$1" in
  --version) echo 'Claude demo';;
  --help) echo '--input-format --permission-prompts manual --include-partial-messages';;
  auth) cat identity;;
esac
""")
        cli.chmod(0o700)
        store.configure(claudePath=str(cli),claudeEnabled=True)
        identity = store.support() / "identity"
        identity.write_text('{"loggedIn":true,"email":"test@example.org","secret":"never-return"}')
        result = self.call("tool",tool="claude",action="refresh")
        self.assertEqual(result["account"], "test@example.org")
        self.assertNotIn("never-return",json.dumps(result))
        self.assertNotIn("example.org",json.dumps(store.settings()))
        identity.write_text('{"loggedIn":false,"email":"stale@example.org"}')
        result = self.call("tool",tool="claude",action="refresh")
        self.assertFalse(result["enabled"])
        self.assertEqual(result["account"], "")
        self.assertFalse(store.settings()["claudeEnabled"])
        self.assertNotIn("example.org",json.dumps(store.settings()))

    def test_switch_uses_official_sequence_stops_on_cancel_and_disables_first(self):
        cli = self.temp / "assistant's CLI"
        cli.write_text("""#!/bin/sh
test -z "$CODEX_HOME$CLAUDE_CONFIG_DIR" || exit 6
echo "$*" >> steps
if test -f cancel; then exit 17; fi
""")
        cli.chmod(0o700)
        for name in ("claude","codex"):
            for cancel in (True, False):
                steps = self.temp / "steps"
                steps.unlink(missing_ok=True)
                marker = self.temp / "cancel"
                if cancel:
                    marker.touch()
                else:
                    marker.unlink(missing_ok=True)
                store.configure(**{name+"Enabled":True, name+"Path":str(cli)})
                with patch.object(subprocess, "run") as launch:
                    result = self.call("tool",tool=name,action="switch")
                    argv = launch.call_args.args[0]
                self.assertFalse(store.settings()[name+"Enabled"])
                self.assertEqual(argv[:3], ["/usr/bin/open","-a","Terminal"])
                env = {"PATH":"/usr/bin:/bin","HOME":str(self.temp),"CODEX_HOME":"test","CLAUDE_CONFIG_DIR":"test"}
                outcome = subprocess.run([argv[3]], env=env, capture_output=True)
                self.assertEqual(outcome.returncode, 17 if cancel else 0)
                prefix = "auth " if name == "claude" else ""
                self.assertEqual(steps.read_text().splitlines(),
                                 [prefix+"logout"] + ([] if cancel else [prefix+"login"]))
                completion = (store.support()/"tools"/(name+".result")).read_text()
                self.assertEqual(completion, f"{result['attempt']} {outcome.returncode}\n")
