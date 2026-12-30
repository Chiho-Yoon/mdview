"""Workspace interview and guide checks using temporary homes, fake CLIs and loopback."""
import json
import os
import sys
import time
import uuid

from test_isolation import Service
from test_public import BASE, Isolated, layout, store
from test_viewer import FAKE


class InterviewTests(Isolated):
    def session(self, provider="codex", restart=False):
        return self.call("interviewSession", provider=provider, restart=restart)["sid"]

    def connect(self):
        os.environ["CODEX_HOME"] = str(self.temp / "Fake Codex")
        store.trust(self.wid, True)
        for name in ("codex", "claude"):
            binary = self.temp / name
            script = FAKE.replace("#!/usr/bin/env python3", "#!" + sys.executable)
            if name == "claude":
                script = script.replace("    for line in sys.stdin:", """
    assert sys.argv[sys.argv.index("--permission-mode")+1] == "plan"
    options = [json.loads(sys.stdin.readline())["request"] for _ in range(2)]
    assert {"subtype":"set_model","model":"sonnet"} in options
    assert {"subtype":"set_permission_mode","mode":"plan"} in options
    for line in sys.stdin:""")
            binary.write_text(script)
            binary.chmod(0o700)
            store.configure(**{name+"Enabled": True, name+"Path": str(binary)})

    def service(self):
        server = Service(self.wid)
        self.addCleanup(server.stop)
        return server

    def test_new_interview_preserves_plan_history_and_requires_trust(self):
        with self.assertRaises(ValueError):
            self.session()
        store.trust(self.wid, True)
        with self.assertRaises(ValueError):
            self.session()
        self.connect()
        a = self.session()
        b = self.session("claude")
        self.assertNotEqual(a, b)
        self.assertEqual(a, self.session())
        self.assertEqual(b, self.session("claude"))
        c = self.session(restart=True)
        self.assertNotEqual(a, c)
        self.assertEqual(c, self.session())
        for sid in (a,b,c):
            self.assertTrue(store.is_interview(sid))
        self.assertFalse(store.is_interview(str(uuid.uuid4())))
        self.assertEqual(list(self.root.iterdir()), [])
        store.trust(self.wid, False)
        with self.assertRaises(ValueError):
            self.session()
        self.assertEqual(list(self.root.iterdir()), [])

    def test_history_cannot_change_mode_or_disguise_a_normal_chat(self):
        self.connect()
        store.configure(structure=dict(layout.builtin(),instructions="</script><script>window.example=true</script>"))
        sid = self.session()
        self.session(restart=True)
        server = self.service()
        route = "/__mdview/chat?sid="
        status, html = server.request(route + sid)
        self.assertEqual(status, 200)
        self.assertIn(b'id="interview-controls"', html)
        self.assertIn(b'id="chat-model"', html)
        self.assertNotIn(b'id="meter"', html)
        self.assertNotIn(b"var LOOKS =", html)
        self.assertNotIn(b"<script>window.example", html)
        self.assertNotIn(b'<option value="full-access">', html)
        ordinary = "c0de0001-" + str(uuid.uuid4())[9:]
        self.assertEqual(server.request(route + ordinary + "&interview=1")[0], 404)
        self.assertIn(b"function mdviewInterview", html)
        regular = server.request(route + ordinary)[1]
        self.assertIn(b'id="meter"', regular)
        self.assertNotIn(b"function mdviewInterview", regular)
        self.assertEqual(server.send(ordinary,kind="user",startInterview=True,mode="plan",
                                     text="test")["error"], "invalid_interview")
        self.assertEqual(server.send(sid,kind="user",startInterview=True,mode="plan",
                                     text="test",files=[{}])["error"], "invalid_interview")
        for mark in ("BlossomWhite.png","BlossomBlack.png"):
            self.assertEqual(server.request("/__mdview/assets/"+mark),
                             (200, (BASE/"frontend/vendor"/mark).read_bytes()))
        for request in [dict(kind="mode",mode="auto"),
                        dict(kind="user",text="test",mode="workspace-write"),
                        dict(kind="user",text="test",mode="plan",implement=True),
                        dict(kind="perm",id="test",behavior="allow")]:
            self.assertEqual(server.send(sid,**request)["error"], "plan_only")
        self.assertTrue(server.load(sid)["new"])

    def test_openai_icon_on_both_setup_and_new_chat_buttons(self):
        server = self.service()
        for connected in (False, True):
            if connected:
                self.connect()
            status, page = server.request("/__mdview/chats")
            self.assertEqual(status, 200)
            self.assertIn(b'aria-label="New Codex chat"' if connected else b'aria-label="Set up Codex"', page)
            self.assertIn(b'class="provider codex"', page)
            self.assertNotIn("＋ Codex</a>".encode(), page)

    def test_chat_actions_reach_the_native_delegate_before_trust(self):
        self.connect()
        store.trust(self.wid, False)
        server = self.service()
        for code in ("en", "ko"):
            self.call("configure", values={"language":code})
            for suffix in ("", "?welcome=research", "?welcome=empty"):
                status, page = server.request("/__mdview/chats"+suffix)
                self.assertEqual(status, 200)
                for provider in ("codex", "claude"):
                    self.assertIn(f'href="mdview://trust/{provider}" target="_top"'.encode(), page)
                if not suffix:
                    self.assertIn(b'target="_top" href="mdview://trust"', page)
            self.assertFalse(store.workspace(self.wid)["trusted"])
        for route in ("document", "research"):
            self.assertIn(f'target="_top" href="mdview://{route}"'.encode(), server.request("/")[1])
        store.configure(claudeEnabled=False)
        page = server.request("/__mdview/chats?welcome=empty")[1]
        self.assertIn(b'href="mdview://assistants" target="_top"', page)
        self.assertIn(b'href="mdview://trust/codex" target="_top"', page)
        store.trust(self.wid, True)
        page = server.request("/__mdview/chats?welcome=empty")[1]
        self.assertIn(b'href="/__mdview/chat?new=codex&amp;dir=" title=', page)
        self.assertNotIn(b"mdview://trust", page)
        self.assertFalse((self.data/"runs").exists())

    def test_both_providers_receive_selected_model_and_plan(self):
        self.connect()
        server = self.service()
        for provider, model in (("codex","test-b"),("claude","sonnet")):
            sid = self.session(provider)
            plan = "Recurring work · Theory\n\n" + self.call("interview")["prompt"] + "\n\nplan-check"
            start = dict(kind="user",model=model,mode="plan",text=plan,startInterview=True)
            reply = server.send(sid,**start)
            self.assertTrue(reply["ok"],reply)
            try:
                self.assertEqual(server.send(sid,**start).get("error"), "interview_started")
                until = time.monotonic()+10
                while time.monotonic() < until:
                    result = server.load(sid)
                    if result.get("items") and not result.get("live"):
                        break
                    time.sleep(.08)
                self.assertFalse(result["live"])
                self.assertFalse(result["new"])
                self.assertEqual(server.send(sid,**start).get("error"), "interview_started")
                self.assertEqual([e["t"] for e in result["items"] if e["k"] in ("turn_start","user")], [plan])
                answers = [event["t"] for event in result["items"] if event["k"]=="text"]
                self.assertTrue(answers)
                if provider == "codex":
                    params = json.loads(answers[-1])
                    self.assertEqual((params["model"],params["sandbox"]), ("test-b","read-only"))
                else:
                    self.assertEqual(answers[-1],"Claude OK")
            finally:
                if server.load(sid).get("live"):
                    server.send(sid,kind="shutdown")
        self.assertEqual(list(self.root.iterdir()), [])


class GuideTests(Isolated):
    def test_bilingual_guides_and_prompts(self):
        for language, heading in (("en","Folder"), ("ko","폴더 구조")):
            store.configure(language=language)
            files = layout.contents(layout.builtin())
            guide = files["README.md"]
            self.assertIn(heading, guide)
            self.assertNotIn("{{", guide)
            self.assertNotIn("최상위", guide)
            self.assertIn("templates/structure.json",guide)
            self.assertIn("**＋ 버튼**" if language=="ko" else "**+**",guide)
            self.assertIn("templates/project/",files["docs/SHARED.md"])
            for obsolete in ("Create Project", "프로젝트 만들기", "PROJECT_STATUS", "mdview:projects"):
                self.assertNotIn(obsolete,guide)
            for path in ("docs/WORKFLOW.md", "docs/HANDOFF.md","docs/SHARED.md","AGENTS.md","CLAUDE.md"):
                self.assertIn(path, guide)
                self.assertTrue(files[path])
            prompt = self.call("interview")["prompt"]
            if language == "ko":
                self.assertIn("여러 연구 프로젝트에서 반복해서 쓸", prompt)
                self.assertIn("이미 답한 내용은 건너뛰고", prompt)
                self.assertNotIn("어떤 결과를 만들고 싶은지", prompt)
            else:
                self.assertIn("reusable mdview template", prompt)
                self.assertIn("skip questions I have already answered", prompt)
                self.assertNotIn("what I want to produce", prompt)
            for phrase in ("root README.md","PROJECT.md","STATUS.md","docs/WORKFLOW.md","docs/SHARED.md","Git","JSON"):
                self.assertIn(phrase, prompt)

    def test_preview_uses_selected_folders_and_preserves_existing_guide(self):
        store.configure(language="ko")
        proposal = dict(projects="자료 모음",folders=["노트","원본"],private=["원본"],
                        files={"REVIEW.md":"# 결과"},instructions="확인한 단위와 날짜를 기록합니다.")
        preview = self.call("preview",layout=proposal)
        self.assertFalse(list(self.root.iterdir()))
        guide = preview["readme"]
        for item in ("자료 모음/","노트/","원본/", "REVIEW.md", "Git 제외"):
            self.assertIn(item,guide)
        self.assertNotIn("manuscript/",guide)
        self.call("apply",layout=proposal,expected=preview["changes"])
        readme = self.root/"README.md"
        self.assertEqual(readme.read_text(),guide)
        self.assertIn(proposal["instructions"],(self.root/"docs/SHARED.md").read_text())
        self.assertIn("자료 모음/관측 비교/", guide)
        self.assertEqual(list((self.root/"자료 모음").iterdir()), [])
        readme.write_text("# My notes\n")
        preview = self.call("preview",layout=proposal)
        self.assertNotIn("readme",preview)
        self.assertIn("Keep  README.md",preview["changes"])
        self.call("apply",layout=proposal,expected=preview["changes"])
        self.assertEqual(readme.read_text(),"# My notes\n")
