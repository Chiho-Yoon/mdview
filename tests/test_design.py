"""Only temporary homes, mock CLIs and loopback. No desktop sessions are touched."""
import json
import os
from pathlib import Path
import time
import uuid

import test_interview
from test_public import Isolated, layout, store


class DesignLifecycleTests(Isolated):
    def setUp(self):
        super().setUp()
        test_interview.InterviewTests.connect(self)
        self.desktop = Path(os.environ["CODEX_HOME"])
        self.desktop.mkdir()
        (self.desktop/"auth.json").write_text("fake CLI login")
        self.other = self.temp/"unrelated"
        self.other.mkdir()
        os.environ["CODEX_SQLITE_HOME"] = str(self.other)
        for name in ("codex", "claude"):
            cli = self.temp/name
            code = cli.read_text()
            if name == "codex":
                code = code.replace("    init=read()", """
    home=Path(os.environ["CODEX_HOME"])
    assert home == Path(os.environ["CODEX_SQLITE_HOME"])
    assert home.is_relative_to(Path(os.environ["MDVIEW_SUPPORT"]))
    assert (home/"auth.json").is_symlink()
    assert "sqlite_home="+json.dumps(str(home),ensure_ascii=False) in sys.argv
    (home/"state.sqlite").write_text("private test index")
    (home/"session_index.jsonl").write_text("temporary test title")
    init=read()""")
            else:
                code = code.replace('    assert sys.argv', '    assert "--no-session-persistence" in sys.argv\n    assert sys.argv', 1)
            cli.write_text(code)
        self.server = test_interview.InterviewTests.service(self)

    def begin(self, provider="codex", **fields):
        return self.call("interviewSession",provider=provider,**fields)["sid"]

    def send(self, sid, text, **fields):
        result = self.server.send(sid,kind="user",mode="plan",text=text,
                                  model="test-b" if sid.startswith("c0de") else "sonnet",**fields)
        self.assertTrue(result.get("ok"),result)
        until = time.monotonic()+10
        while time.monotonic() < until:
            saved = self.server.load(sid)
            if not saved.get("live") and saved.get("items"):
                self.assertTrue(any(item["k"]=="text" for item in saved["items"]),saved)
                return saved
            time.sleep(.06)
        self.fail("Fake runner did not finish")

    def apply(self, sid):
        expected = self.call("preview",layout=layout.builtin())["changes"]
        self.call("apply",layout=layout.builtin(),expected=expected,designID=sid)

    def test_completion_drops_only_hidden_design_data(self):
        ordinary = "c0de0001-" + str(uuid.uuid4())[9:]
        self.send(ordinary, "regular")
        self.send(ordinary, "follow-up")
        other = self.call("designSession",provider="codex",mode="chat",editDefault=True)["sid"]
        self.send(other, "separate default")
        wizard = self.begin()
        self.send(wizard, "private interview",startInterview=True)
        claude = self.begin("claude")
        self.send(claude, "private claude",startInterview=True)
        history = self.send(claude, "follow-up")
        self.assertTrue(history["recap"])
        self.assertEqual(sum(e["k"]=="user" for e in history["items"]),2)
        folder = self.data/"runs"/wizard
        self.assertTrue((folder/"codex/state.sqlite").is_file())
        self.assertTrue((self.data/"codex/state.sqlite").is_file())
        for path in ("/__mdview/chats","/__mdview/chats?trash=1"):
            page = self.server.request(path)[1]
            if "trash" not in path:
                self.assertIn(ordinary.encode(),page)
            for hidden in (wizard,claude,other):
                self.assertNotIn(hidden.encode(),page)
            self.assertNotIn(b"private interview",page)
        uploads = self.data/"uploads"/wizard
        uploads.mkdir(exist_ok=True,parents=True)
        (uploads/"test").write_text("attachment")
        store.write(self.data/"titles.json",{wizard:"secret",ordinary:"preserve"})
        keep = {"mdview-chat-mode-"+ordinary:"plan", "mdview-nav-width":"312"}
        store.write(self.data/"preferences.json",dict(keep, **{
            "mdview-chat-mode-"+wizard:"plan", "mdview-chat-model-Claude-"+claude:"sonnet",
            "mdview-tuning-"+wizard+"-example":"{}", "mdview-chat-model-Codex-"+wizard:"example"}))
        for path in ("/__mdview/chats","/__mdview/chats?trash=1","/"):
            page = self.server.request(path)[1]
            self.assertNotIn(wizard.encode(),page)
            self.assertNotIn(claude.encode(),page)
            self.assertIn(b"mdview-nav-width",page)
        page = self.server.request("/__mdview/chat?sid="+wizard+"&interview=1")[1]
        self.assertIn(("mdview-chat-model-Codex-"+wizard).encode(),page)
        self.assertNotIn(claude.encode(),page)
        self.assertNotIn(("mdview-chat-mode-"+ordinary).encode(),page)
        with self.assertRaises(ValueError):
            self.call("apply",layout=layout.builtin(),expected=[],designID=wizard)
        self.assertEqual(self.begin(),wizard)
        self.assertTrue(folder.is_dir())
        self.apply(wizard)
        self.assertEqual(store.design_ids(),{other})
        self.assertFalse(folder.exists())
        self.assertFalse((self.data/"runs"/claude).exists())
        self.assertFalse(uploads.exists())
        self.assertEqual(store.read(self.data/"preferences.json",{}),keep)
        self.assertTrue(self.server.load(wizard)["new"])
        self.assertFalse(folder.exists())
        self.assertEqual(self.server.request("/__mdview/chat?sid="+wizard+"&interview=1")[0],404)
        self.assertEqual(store.read(self.data/"titles.json",{}),{ordinary:"preserve"})
        self.assertEqual(self.server.send(wizard,kind="user",text="stale",mode="plan",design=True)["error"],
                         "design_finished")
        self.call("default",layout=layout.builtin(),designID=other)
        self.assertFalse((self.data/"runs"/other).exists())
        self.assertFalse(store.design_ids())
        self.assertTrue((self.data/"runs"/ordinary/"codex.json").is_file())
        self.assertTrue((self.data/"codex/session_index.jsonl").exists())
        self.assertEqual(list(self.desktop.iterdir()),[self.desktop/"auth.json"])
        self.assertEqual((self.desktop/"auth.json").read_text(),"fake CLI login")
        self.assertFalse(list(self.other.iterdir()))
        self.assertNotEqual(self.begin(),wizard)

    def test_setup_shortcut_is_temporary_and_cannot_reopen_after_apply(self):
        sid = self.call("designSession",provider="codex",mode="plan")["sid"]
        route = "/__mdview/chat?sid="+sid+"&setup=plan&design=1"
        status, page = self.server.request(route)
        self.assertEqual(status,200)
        self.assertIn(b'"design": true',page)
        self.send(sid,"shortcut plan",design=True)
        self.assertNotIn(sid.encode(),self.server.request("/__mdview/chats")[1])
        self.assertEqual(self.call("designSession",provider="codex",mode="plan")["sid"],sid)
        self.apply(sid)
        self.assertFalse((self.data/"runs"/sid).exists())
        self.assertEqual(self.server.request(route)[0],404)
        self.assertNotEqual(self.call("designSession",provider="codex",mode="plan")["sid"],sid)

    def test_running_design_stops_and_then_removes_only_its_own_files(self):
        cli = self.temp/"claude"
        cli.write_text(cli.read_text().replace('out(type="result",subtype="success")',
                                             'out(type="result",subtype="success"); time.sleep(12)'))
        sid = self.begin("claude")
        self.assertTrue(self.server.send(sid,kind="user",model="sonnet",text="live",mode="plan")["ok"])
        run = self.data/"runs"/sid
        for _ in range(80):
            if (run/"display.jsonl").exists():
                break
            time.sleep(.05)
        self.assertTrue((run/"runner.json").exists())
        self.apply(sid)
        for _ in range(100):
            if not run.exists() and not store.design_ids():
                break
            time.sleep(.08)
        self.assertFalse(run.exists())
        self.assertFalse(store.design_ids())
        self.assertFalse((self.data/"uploads"/sid).exists())

    def test_no_redirection_to_external_codex_state(self):
        home = self.data/"codex"
        home.mkdir()
        (home/"sessions").symlink_to(self.desktop/"sessions")
        sid = "c0de0001-" + str(uuid.uuid4())[9:]
        self.assertTrue(self.server.send(sid,kind="user",text="blocked",mode="plan")["ok"])
        for _ in range(70):
            state = self.server.load(sid)
            if not state["live"]:
                break
            time.sleep(.05)
        self.assertTrue(any(e.get("err") and "Unexpected link" in e["text"] for e in state["items"]))
        self.assertFalse((self.desktop/"sessions").exists())
        self.assertFalse((home/"state.sqlite").exists())

    def test_legacy_codex_never_reopens_desktop_thread(self):
        sid = "c0de0001-" + str(uuid.uuid4())[9:]
        run = self.data/"runs"/sid
        run.mkdir(parents=True)
        store.write(run/"codex.json",dict(thread=str(uuid.uuid4()),dir="",title="Previous",count=1))
        (run/"events.jsonl").write_text('{"k":"turn_start","t":"Past notes"}\n{"k":"done"}\n')
        state = self.server.load(sid)
        self.assertTrue(state["archived"])
        self.assertIn("Past notes",str(state["items"]))
        self.assertEqual(self.server.send(sid,kind="user",text="no resume")["error"],"legacy_thread")
        self.assertFalse((self.data/"codex").exists())

    def test_intro_is_optional_and_does_not_start_a_conversation(self):
        for code in ("en","ko"):
            self.call("configure",values={"language":code})
            for option in ("research","empty"):
                page = self.server.request("/__mdview/chats?welcome="+option)[1].decode()
                self.assertIn('class="project-invite"',page)
                self.assertIn("Start your first project" if code=="en" else "첫 프로젝트를 시작",page)
                self.assertEqual(page.count('class="newchat"'),2)
                self.assertNotIn('class="chat-row"',page)
        self.assertNotIn(b'class="project-invite"',self.server.request("/__mdview/chats")[1])
        self.assertFalse((self.data/"runs").exists())
        self.assertFalse(list(self.root.iterdir()))
