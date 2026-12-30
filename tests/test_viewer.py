"""Offline integration checks. No network, credentials or real model requests."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch
HERE = Path(__file__).resolve().parents[1] / "backend/chat"
sys.path.insert(0, str(HERE.parent))
from server import viewer as m
from workspace import store

# Use the same UI helper as WebKit when exercising a JS fragment in Node.
JS_UI = "globalThis.mdviewStrings = {};\n" + m.INTERFACE_JS + "\n"

FAKE = r'''#!/usr/bin/env python3
import sys,json,time
from pathlib import Path
def out(**k): print(json.dumps(k),flush=True)
if Path(sys.argv[0]).name == "claude":
    for line in sys.stdin:
        if json.loads(line)["type"] == "user":
            if "edit-hf" in line:
                edit = dict(type="tool_use",id="a",name="Edit",input=dict(file_path=str(Path.cwd()/"hf.py")))
                out(type="assistant",message=dict(content=[edit]))
            out(type="assistant",message={"content":[{"type":"text","text":"Claude OK"}]})
            out(type="result",subtype="success")
            break
elif sys.argv[1]=="app-server":
    import os
    def read(): return json.loads(sys.stdin.readline())
    init=read()
    assert init["method"]=="initialize"
    out(id=init["id"],result={})
    assert read()["method"]=="initialized"
    request=read()
    tid="12345678-1234-4567-abcd-0123456789ab"
    resume=request["method"]=="thread/resume"
    params=request["params"]
    if resume: assert params["threadId"]==tid
    else: assert request["method"]=="thread/start"
    assert params["cwd"]==os.getcwd() and params["runtimeWorkspaceRoots"]==[os.getcwd()]
    sandbox={"read-only":"readOnly","workspace-write":"workspaceWrite","danger-full-access":"dangerFullAccess"}
    if Path("reject-mode").exists(): params["sandbox"]="workspace-write"
    out(id=request["id"],result=dict(thread=dict(id=tid),model=params.get("model","test-a"),sandbox=dict(type=sandbox[params["sandbox"]]),
                                     approvalPolicy=params["approvalPolicy"],approvalsReviewer=params["approvalsReviewer"]))
    turn=read()
    assert turn["method"]=="turn/start"
    data=turn["params"]
    assert data["threadId"]==tid
    text=data["input"][-1]["text"]
    for image in data["input"][:-1]:
        assert image["type"]=="localImage" and Path(image["path"]).read_bytes()==b"abc"
    out(id=turn["id"],result=dict(turn=dict(id="t1")))
    scope=dict(threadId=tid,turnId="t1")
    def notify(method,**fields): out(method=method,params=dict(scope,**fields))
    def done(status="completed",error=None):
        out(method="turn/completed",params=dict(threadId=tid,turn=dict(id="t1",status=status,error=error)))
        sys.exit(0)
    assert "Plan mode for this turn only" not in text
    collaboration=data.get("collaborationMode",{})
    if text.endswith(("plan-check","plan-input","plan-skip")):
        assert collaboration["mode"]=="plan" and params["sandbox"]=="read-only"
        assert collaboration["settings"]["model"]==params.get("model","test-a")
        assert collaboration["settings"]["developer_instructions"] is None
    if text.endswith("async-card"):
        notify("item/completed",item=dict(type="agentMessage",id="call_123",text="Select\n- A\n- B",
            questions=[dict(title="배너가 보였나요?",options=["네","아니요"]),dict(title="추가 설명",options=None)]))
        done()
    if text.endswith("ordinary-input"):
        assert sys.argv[sys.argv.index("--enable")+1]=="default_mode_request_user_input"
        assert collaboration.get("mode","default")=="default"
        assert params["sandbox"]=="workspace-write"
    if text.endswith(("plan-input","plan-skip","ordinary-input")):
        questions=[dict(id="method",header="Method",question="Select",options=[dict(label="HF",description="Mean field")]),
                   dict(id="detail",header="Detail",question="Select",options=None)]
        out(id="input",method="item/tool/requestUserInput",
            params=dict(scope,itemId="ask",isBlocking=True,questions=questions))
        answer=read()
        expected={} if text.endswith("plan-skip") else {"method":{"answers":["HF"]},"detail":{"answers":["고정 밀도"]}}
        assert answer==dict(id="input",result=dict(answers=expected))
        if text.endswith("ordinary-input"): done()
        notify("item/plan/delta",itemId="p",delta="Draft")
        notify("item/completed",item=dict(id="p",type="plan",text="Final plan"))
        done()
    if text.endswith("implement-check"):
        assert collaboration["mode"]=="default" and params["sandbox"]=="workspace-write"
    if text.endswith(("stream-test","stream-stop")):
        notify("item/agentMessage/delta",itemId="a",delta="안녕 ")
        notify("item/agentMessage/delta",itemId="a",delta="세계")
        notify("item/agentMessage/delta",itemId="a",delta="wrong",turnId="old")
        for _ in range(300):
            if Path("continue").exists(): break
            time.sleep(.02)
        notify("item/agentMessage/delta",itemId="a",delta="!")
        for _ in range(2):
            notify("item/completed",item=dict(type="agentMessage",id="a",text="안녕 세계!!"))
        notify("item/agentMessage/delta",itemId="a",delta="late")
        done()
    if text.endswith(("steer-test","steer-late","steer-reject","steer-unknown")):
        notify("item/agentMessage/delta",itemId="first",delta="working")
        request=read()
        assert request["method"]=="turn/steer"
        fields=request["params"]
        assert fields["threadId"]==tid and fields["expectedTurnId"]=="t1"
        assert "effort" not in fields and "model" not in fields
        assert fields["clientUserMessageId"]==request["id"].split(":")[1]
        for pic in fields["input"][:-1]:
            assert pic["type"]=="localImage" and Path(pic["path"]).read_bytes()==b"abc"
        if text.endswith("steer-unknown"): done()
        if text.endswith("steer-late"):
            out(method="turn/completed",params=dict(threadId=tid,turn=dict(id="t1",status="completed")))
            out(id=request["id"],result=dict(turnId="t1"))
            sys.exit(0)
        if text.endswith("steer-reject"):
            out(id=request["id"],error=dict(code=-32600,message="no active turn"))
            done()
        out(id=request["id"],result=dict(turnId="t1"))
        notify("item/completed",item=dict(type="agentMessage",id="first",text=fields["input"][-1]["text"]))
        done()
    if text.endswith("edit-hf"):
        changes = [dict(path="./hf.py")]
        notify("item/started",item=dict(type="fileChange",id="p",changes=changes))
        notify("item/fileChange/patchUpdated",itemId="p",changes=changes)
        done()
    if text.endswith("wait"): time.sleep(12)
    if text.endswith("fail"): done("failed",dict(message="mock failure"))
    if text.endswith("session-check"):
        out(id=10,method="item/commandExecution/requestApproval",
            params=dict(scope,itemId="cmd",command="pwd",availableDecisions=["acceptForSession","cancel"]))
        assert read()==dict(id=10,result=dict(decision="acceptForSession"))
        done()
    if text.endswith("approve"):
        change=dict(path="/example/test.py",kind=dict(type="update"),diff="-before\n+after")
        notify("item/started",item=dict(type="fileChange",id="patch",changes=[change]))
        out(id=0,method="item/commandExecution/requestApproval",
            params=dict(scope,itemId="cmd",command="pwd",cwd=os.getcwd(),reason="Check directory"))
        out(id="file",method="item/fileChange/requestApproval",params=dict(scope,itemId="patch"))
        out(id=42,method="item/permissions/requestApproval",
            params=dict(scope,itemId="extra",cwd=os.getcwd(),permissions=dict(network=dict(enabled=True))))
        answers={}
        for _ in range(3):
            response=read()
            if response.get("method")=="turn/interrupt": done("interrupted")
            answers[response["id"]]=response["result"]
        assert answers=={0:{"decision":"accept"},"file":{"decision":"decline"},
                         42:{"permissions":{"network":{"enabled":True}},"scope":"turn"}}
        notify("item/completed",item=dict(type="agentMessage",id="response",text="Verified answers"))
        done()
    if text.endswith("usage"):
        import os
        logs=Path(os.environ["CODEX_HOME"])/"sessions/2026/12/22"
        logs.mkdir(parents=True,exist_ok=True)
        path=logs/("rollout-test-"+tid+".jsonl")
        base=120 if resume else 0
        def usage(total,last):
            sample=dict(type="token_count",
                info=dict(total_token_usage=dict(output_tokens=base+total),
                          last_token_usage=dict(output_tokens=last,reasoning_output_tokens=8)),
                rate_limits=dict(limit_id="codex",primary=dict(window_minutes=10080,used_percent=2,resets_at=2000000000),
                                 secondary=dict(window_minutes=300,used_percent=25,resets_at=1999990000)))
            with path.open("a") as f:
                print(json.dumps(dict(type="event_msg",payload=sample)),file=f)
        if base:
            usage(0,90)  # repeated end-of-turn snapshot
        usage(30,30)
        usage(30,30)
        time.sleep(.85)
        usage(120,90)
        done()
    if text.endswith("fallback"):
        notify("thread/tokenUsage/updated",tokenUsage=dict(last=dict(outputTokens=51),total=dict(outputTokens=51)))
        done()
    notify("item/started",item=dict(id="t",type="commandExecution",command="pwd"))
    notify("item/completed",item=dict(id="t",type="commandExecution",aggregatedOutput="example"))
    summary=dict(method=request["method"],sandbox=params["sandbox"],model=params.get("model"),
                 effort=data.get("effort"),serviceTier=params.get("serviceTier"),
                 policy=params["approvalPolicy"],reviewer=params["approvalsReviewer"])
    notify("item/completed",item=dict(type="agentMessage",id="a",text=json.dumps(summary)))
    done()
else:
    raise AssertionError("Expected app-server")
'''

class Connection:
    def __init__(self,data):
        self.input=io.BytesIO(data)
        self.output=bytearray()
    def makefile(self,*a): return self.input
    def sendall(self,data): self.output.extend(data)

class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()/"workspace"
        self.root.mkdir()
        for cli in ("claude","codex"):
            f=self.root/cli
            f.write_text(FAKE)
            f.chmod(0o700)
        env=patch.dict(os.environ,MDVIEW_SUPPORT=str(self.root.parent/"support"),PATH=str(self.root)+":"+os.environ["PATH"],
                       CODEX_HOME=str(self.root),CLAUDE_CONFIG_DIR=str(self.root/".claude"),HOME=str(self.root))
        env.start()
        self.addCleanup(env.stop)
        wid = store.register(self.root)["id"]
        os.environ["MDVIEW_WORKSPACE"] = wid
        store.trust(wid, True)
        store.configure(claudeEnabled=True, codexEnabled=True)
        self.state = store.state()
        (self.root/"models_cache.json").write_text(json.dumps({"models":[
            {"slug":"gpt-6.3-astra","visibility":"list"},
            {"slug":"gpt-6.2-sol","visibility":"list"},
            {"slug":"gpt-6.1-terra","visibility":"list"},
            {"slug":"gpt-6-luna","visibility":"list"},
            {"slug":"test-a","display_name":"Test A","visibility":"list"},
            {"slug":"test-b","display_name":"Test B","visibility":"list"},
            {"slug":"internal-test","visibility":"hide"}]}))
        self.cmd=[sys.executable,"-I",str(HERE/"mdview-chat.py"),"--root",str(self.root)]
        m.Handler.root=str(self.root)
        m.Handler.live=True
        m.Handler.save_cmd=["local"]
        m.Handler.sync=m.PageKeys()
        m.Handler.port=8766
        m.Handler.access_key="test-cookie"
        m.Handler.chat_cmd=self.cmd
        (self.root/"note.md").write_text("Before")
        self.sid="c0de0001-"+str(uuid.uuid4())[9:]
    def http(self,path,body=None,token=True,accept="*/*"):
        data=json.dumps(body).encode() if body else b""
        header=("POST" if body else "GET")+" "+path+" HTTP/1.0\r\nHost: 127.0.0.1:8766\r\nCookie: mdview_key=test-cookie\r\n"
        header+=f"Accept: {accept}\r\n"
        if token and m.Handler.sync: header+="X-Mdview-Token: "+m.Handler.sync.token+"\r\n"
        conn=Connection((header+f"Content-Length: {len(data)}\r\n\r\n").encode()+data)
        m.Handler(conn,("127.0.0.1",1),None)
        return conn.output.decode()
    def rpc(self,op,**fields):
        args=dict(op=op,sid=fields.pop("sid_override",self.sid),**fields)
        if op=="send" and fields.get("kind")=="user": args.setdefault("mode","workspace-write")
        if op=="send": args.setdefault("_approval_key",m.Handler.sync.approval_key)
        res=subprocess.run(self.cmd,input=json.dumps(args)+"\n",capture_output=True,text=True,timeout=8)
        self.assertEqual(res.returncode,0,res.stderr)
        return json.loads(res.stdout)
    def finish(self):
        for _ in range(55):
            res=self.rpc("load")
            if not res["live"]: return res["items"]
            time.sleep(.08)
        self.fail("runner timeout")
    def test_safe_default_despite_cli_config(self):
        (self.root/"config.toml").write_text('approvals_reviewer = "auto_review"')
        url=re.search(r'Location: (\S+)',self.http(m.CHAT_PATH+"?new=codex"))[1]
        page=self.http(url)
        self.assertIn('value="read-only" selected',page)
        self.assertIn('"defaultMode": "read-only"',page)

    def test_ui(self):
        self.assertIn("chat-frame",self.http(m.SPLIT_PATH))
        page=self.http(m.CHATS_PATH)
        for name in ["codex","claude"]:
            self.assertIn("new="+name,page)
            url=re.search(r'Location: (\S+)',self.http(m.CHAT_PATH+"?new="+name))[1]
            page2=self.http(url)
            self.assertEqual('id="chat-spin" class="provider codex"' in page2,name=="codex")
            self.assertEqual('<span id="chat-spin" hidden>✻</span>' in page2,name=="claude")
            self.assertEqual('value="test-a">Test A' in page2,name=="codex")
            self.assertNotIn('id="chat-model" disabled',page2)
            self.assertNotIn("internal-test",page2)
            self.assertIn('<span id="meter" role="img"><canvas id="meter-horse"></canvas>'
                          '<canvas id="meter-digits"></canvas>'
                          '<span id="meter-watch"><canvas id="watch-frames"></canvas></span></span>',page2)
            self.assertNotIn('id="meter-label"',page2)
            self.assertEqual('value="read-only" selected' in page2,name=="codex")
            self.assertEqual('value="auto-review"' in page2,name=="codex")
            self.assertEqual('value="full-access"' in page2,name=="codex")
            self.assertEqual('id="effort-range" type="range"' in page2,name=="codex")
            self.assertEqual('id="fast-btn"' in page2,name=="codex")
            if name=="codex":
                self.assertIn('value="plan"',page2)
                self.assertIn('value="read-only"',page2)
            self.assertEqual("Accept edits" in page2,name=="claude")
            for js in re.findall(r'<script nonce="[^"]+">([\s\S]*?)</script>',page2):
                subprocess.run(["node","--check"],input=js,text=True,check=True)
    def test_find_in_reading_panes(self):
        (self.root/"notes.txt").write_text("A text document")
        (self.root/"sample.html").write_text("<b>Source</b>")
        for path in ("/note.md", "/notes.txt", "/sample.html", m.SPLIT_PATH, m.CHATS_PATH,
                     m.CHATS_PATH+"?trash=1", m.CHAT_PATH+"?sid="+self.sid,
                     m.CHAT_PATH+"?sid="+str(uuid.uuid4())):
            with self.subTest(path=path):
                page = self.http(path)
                self.assertEqual(page.count(m.FIND_JS),1)
                self.assertIn('<script nonce="',page)
        for path in ("/note.md?edit=1", "/note.md?raw=1", "/sample.html?mdview-preview=1"):
            self.assertNotIn(m.FIND_JS,self.http(path))
        subprocess.run(["node","--check"], input=m.FIND_JS,text=True,check=True)

    def test_chat_rename(self):
        self.assertTrue(self.send_card(kind="user",text="Original")["ok"])
        self.finish()
        page=self.http(m.CHATS_PATH)
        self.assertIn('data-action="rename"',page)
        self.assertFalse(self.send_card(kind="rename",title="a"*161)["ok"])
        self.assertTrue(self.send_card(kind="rename",title="  새 제목 <test> ")["ok"])
        self.assertEqual(self.rpc("load")["title"],"새 제목 <test>")
        self.assertIn("새 제목 &lt;test&gt;",self.http(m.CHATS_PATH))
        self.assertTrue(self.send_card(kind="trash")["ok"])
        self.assertFalse(self.send_card(kind="rename",title="x")["ok"])
        self.assertTrue(self.send_card(kind="restore")["ok"])
        self.assertEqual(self.rpc("list")["sessions"][0]["title"],"새 제목 <test>")
        self.assertEqual(self.send_card(kind="rename",title="  ")["title"],"Original")
        self.assertEqual(self.rpc("load")["title"],"Original")

    def test_chat_list_trash(self):
        # Include a Claude CLI transcript that has no mdview runner directory.
        claude=str(uuid.uuid4())
        directory=self.root/".claude/projects"/re.sub("[^a-zA-Z0-9]", "-", str(self.root))
        directory.mkdir(parents=True)
        transcript=directory/(claude+".jsonl")
        original=json.dumps(dict(type="user",cwd=str(self.root),message=dict(content="Claude <sample>")))+"\n"
        transcript.write_text(original)
        self.assertNotIn("Claude &lt;sample&gt;", self.http(m.CHATS_PATH))
        self.assertTrue(self.rpc("load",sid_override=claude)["new"])
        mark = self.state/"runs"/claude
        mark.mkdir(parents=True)
        (mark/"origin.json").write_text("{}")
        self.assertTrue(self.send_card(kind="user",text="Codex test")["ok"])
        history=self.finish()
        page=self.http(m.CHATS_PATH)
        for name in ("Claude","Codex"):
            self.assertIn('data-provider="'+name+'"', page)
            self.assertIn('aria-label="New '+name+' chat"', page)
            self.assertIn('role="img" aria-label="'+name+'"', page)
        self.assertEqual(re.findall(r'<button data-filter="(\w+)"',page),["All","Codex","Claude"])
        self.assertIn('<option value="All">All</option><option value="Codex">Codex</option><option value="Claude">Claude</option>',page)
        self.assertLess(page.index('data-filter="Claude"'),page.index('class="trash-link"'))
        self.assertIn('Claude &lt;sample&gt;',page)
        self.assertEqual(page.count('<button data-action="trash"'),2)
        self.assertIn('403',self.http(m.CHAT_SEND,dict(kind="trash",sid=self.sid),token=False).splitlines()[0])
        self.assertFalse(self.send_card(kind="trash",dir="../")["ok"])
        self.assertTrue(self.send_card(kind="trash")["ok"])
        self.assertNotIn('data-sid="'+self.sid+'"',self.http(m.CHATS_PATH))
        preview=self.rpc("load")
        self.assertTrue(preview["trashed"])
        self.assertEqual(preview["items"],history)
        self.assertEqual(self.rpc("send",kind="interrupt")["error"],"trashed")
        self.assertEqual(self.send_card(kind="user",text="blocked")["error"],"trashed")
        trash=self.http(m.CHATS_PATH+"?trash=1")
        self.assertIn('data-action="restore"',trash)
        self.assertIn('<a class="chat-info" href=',trash)
        self.assertNotIn('data-sid="'+claude+'"',trash)
        self.assertTrue(self.send_card(kind="restore")["ok"])
        self.assertEqual(self.finish(),history)
        self.sid=claude
        self.assertTrue(self.send_card(kind="rename",title="Claude 연구")["ok"])
        self.assertIn("Claude 연구",self.http(m.CHATS_PATH))
        self.assertEqual(self.rpc("load")["title"],"Claude 연구")
        self.assertEqual(self.send_card(kind="rename",title="")["title"],"Claude <sample>")
        self.assertTrue(self.send_card(kind="trash")["ok"])
        self.assertNotIn("Claude &lt;sample&gt;",self.http(m.CHATS_PATH))
        preview=self.rpc("load")
        self.assertTrue(preview["trashed"])
        self.assertIn("Claude <sample>",str(preview["items"]))
        self.assertEqual(self.send_card(kind="user",text="blocked")["error"],"trashed")
        self.assertEqual(transcript.read_text(),original)
        self.assertTrue(self.send_card(kind="restore")["ok"])
        self.assertFalse(self.rpc("load").get("trashed"))
        self.assertIn("Claude &lt;sample&gt;",self.http(m.CHATS_PATH))
        self.sid=str(uuid.uuid4())
        self.assertEqual(self.send_card(kind="trash")["error"],"not_found")

    def trash_fixture(self, codex=False):
        self.sid = str(uuid.uuid4())
        if codex:
            self.sid = "c0de0001-" + self.sid[9:]
        folder = self.state/"runs"/self.sid
        folder.mkdir(parents=True)
        if not codex: (folder/"origin.json").write_text("{}")
        (folder/"images").mkdir()
        (folder/"images/sample.png").write_bytes(b"image")
        uploads = self.state/"uploads"/self.sid
        uploads.mkdir(parents=True)
        (uploads/"sample.md").write_text("attached")
        if codex:
            thread = str(uuid.uuid4())
            (folder/"codex.json").write_text(json.dumps(dict(thread=thread, dir="", title="test", count=1)))
            path = self.root/"sessions/2026/12/24"/("rollout-test-"+thread+".jsonl")
            data = dict(type="session_meta",payload=dict(id=thread,cwd=str(self.root)))
        else:
            path = self.root/".claude/projects"/re.sub("[^a-zA-Z0-9]", "-", str(self.root))/(self.sid+".jsonl")
            data = dict(type="user",cwd=str(self.root),message=dict(content="sample"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data)+"\n")
        self.assertTrue(self.send_card(kind="rename",title="renamed")["ok"])
        self.assertTrue(self.send_card(kind="trash")["ok"])
        return path, folder, uploads

    def test_private_codex_trash(self):
        old, folder, uploads = self.trash_fixture(True)
        private = self.root/"mdview"/old.relative_to(self.root)
        private.parent.mkdir(parents=True)
        self.assertTrue(self.send_card(kind="restore")["ok"])
        private.write_bytes(old.read_bytes())
        self.assertTrue(self.send_card(kind="trash")["ok"])
        targets = {r["id"]:r["stamp"] for r in self.rpc("list",trash=True)["sessions"]}
        self.assertEqual(self.send_card(kind="purge",targets=targets)["removed"],[self.sid])
        self.assertTrue(old.exists())
        self.assertTrue(private.exists())

    def test_empty_trash_sources(self):
        files = self.trash_fixture() + self.trash_fixture(True)
        page = self.http(m.CHATS_PATH+"?trash=1")
        for label in ("Empty Trash", 'data-action="purge">Delete</button>', "Permanently delete this chat?", "Deletes in 30 days"):
            self.assertIn(label, page)
        targets = {r["id"]:r["stamp"] for r in self.rpc("list",trash=True)["sessions"]}
        saved = self.sid
        untouched = self.trash_fixture()
        self.sid = saved
        self.assertFalse(self.send_card(kind="purge",targets=targets,dir="sessions")["ok"])
        self.assertTrue(all(p.exists() for p in files))
        result = self.send_card(kind="purge",targets=targets)
        self.assertCountEqual(result["removed"],targets)
        for i, file in enumerate(files):
            self.assertEqual(file.exists(), i % 3 == 0)
        self.assertTrue(all(p.exists() for p in untouched))
        for name in ("index","trash","titles"):
            text = (self.state/(name+".json")).read_text()
            for sid in targets:
                self.assertNotIn(sid,text)
        self.assertTrue((self.root/"note.md").exists())

    def test_trash_expiration_and_migration(self):
        files = self.trash_fixture()
        trash = self.state/"trash.json"
        trash.write_text(json.dumps([self.sid]))
        self.assertTrue(self.rpc("cleanup")["ok"])
        records = json.loads(trash.read_text())
        self.assertAlmostEqual(records[self.sid]["at"],time.time(),delta=5)
        records[self.sid]["at"] -= 29*86400
        trash.write_text(json.dumps(records))
        self.assertTrue(self.rpc("cleanup")["ok"])
        self.assertTrue(all(p.exists() for p in files))
        records[self.sid]["at"] -= 86401
        trash.write_text(json.dumps(records))
        runner = files[1]/"runner.json"
        runner.write_text("{}")
        self.assertFalse(self.rpc("cleanup")["ok"])
        self.assertTrue(all(p.exists() for p in files))
        runner.unlink()
        self.assertEqual(self.rpc("cleanup")["removed"],[self.sid])
        for i, file in enumerate(files):
            self.assertEqual(file.exists(), i % 3 == 0)

    def test_purge_rejects_stale_or_changed_chat(self):
        source, folder, uploads = self.trash_fixture(True)
        def targets():
            return {self.sid:self.rpc("list",trash=True)["sessions"][0]["stamp"]}
        old = targets()
        self.assertTrue(self.send_card(kind="restore")["ok"])
        self.assertFalse(self.send_card(kind="purge",targets=old)["ok"])
        self.assertTrue(self.send_card(kind="trash")["ok"])
        self.assertFalse(self.send_card(kind="purge",targets=old)["ok"])
        current = targets()
        uploads.rename(self.root/"original")
        uploads.symlink_to(self.root/"original")
        self.assertFalse(self.send_card(kind="purge",targets=current)["ok"])
        uploads.unlink()
        with source.open("a") as f:
            f.write("{}\n")
        self.assertTrue(self.send_card(kind="purge",targets=current)["ok"])
        self.assertTrue(source.exists() and not folder.exists() and (self.root/"original/sample.md").exists())

    def test_running_chat_cannot_be_trashed(self):
        self.wait_partial("stream-stop")
        try:
            self.assertEqual(self.send_card(kind="trash")["error"],"running")
            self.assertNotIn('<button data-action="trash"',self.http(m.CHATS_PATH))
        finally:
            self.rpc("send",kind="interrupt")
            self.finish()

    def test_chat_filters(self):
        script="""
        const assert=require('node:assert/strict');
        const stored={}, localStorage={getItem:k=>stored[k],setItem:(k,v)=>stored[k]=v};
        const rows=["Claude","Codex"].map(provider=>({dataset:{provider}}));
        const buttons=["All","Codex","Claude"].map(filter=>({
          dataset:{filter},setAttribute(k,v){this[k]=v},addEventListener(k,f){this[k]=f}
        }));
        const bar={querySelectorAll:()=>buttons}, list={querySelectorAll:()=>rows,addEventListener(){}};
        const empty={}, feedback={}, window={addEventListener(){}};
        const menu={addEventListener(k,f){this[k]=f}};
        const document={querySelector:s=>s===".chat-filter-select"?menu:s===".chatlist"?list:bar,
          getElementById:id=>id==="chat-empty"?empty:id==="chat-feedback"?feedback:null};
        function openList(){
        """+m.CHAT_LIST_JS+"""
        }
        openList();
        assert.deepEqual(rows.map(r=>r.hidden),[false,false]);
        buttons[2].click();assert.deepEqual(rows.map(r=>r.hidden),[false,true]);
        assert.equal(menu.value,"Claude");
        menu.value="Codex";menu.change();openList();
        assert.deepEqual(rows.map(r=>r.hidden),[true,false]);
        assert.equal(buttons[1]["aria-pressed"],"true");
        rows.pop();buttons[1].click();assert.equal(empty.hidden,false);
        buttons[0].click();assert.equal(empty.hidden,true);
        """
        subprocess.run(["node"],input=JS_UI+script,text=True,check=True)

    def test_fable_startup(self):
        from datetime import datetime, timezone
        now=datetime(2026,12,31,20,tzinfo=timezone.utc).timestamp()
        sample=m.claude_usage_snapshot(
            "Current session: 10% used · 11m of 5h · resets Dec 31 at 11:20pm (UTC)\n"
            "Current week (Fable): 42% used · resets Jan 1 at 7am (UTC)\n"
            "Current week (all models): 90% used",now)
        self.assertEqual(sample,dict(w=dict(five_hour=.1,seven_day=.42),at=now,f=now+12000,r=now+39600))
        with patch.object(m.time,"time",return_value=now):
            data=m.remaining_usage(str(self.root),sample)["claude"]
            self.assertEqual((data["5h"]["left"],data["7d"]["left"]),(90,58))
        with patch.object(m.subprocess,"check_output",side_effect=FileNotFoundError):
            self.assertEqual(m.query_claude_usage(),{})

    def test_remaining_usage(self):
        folder=self.state
        folder.mkdir(exist_ok=True)
        now=m.time.time()
        (folder/"limits.json").write_text(json.dumps({
            "claude-fable-5-2":dict(w=dict(seven_day_overage_included=.82,five_hour=.15),at=now-5,r=now+300),
            "claude-opus-5-5":dict(w=dict(seven_day=.99,five_hour=.06),at=now,f=now+100)}))
        (folder/"codex-limits.json").write_text(json.dumps(
            dict(w=dict(seven_day=.07,five_hour=.8),r=now+300,f=now-1,at=now)))
        data=json.loads(self.http("/__mdview/usage").split("\r\n\r\n")[1])
        self.assertEqual(data["claude"]["7d"]["left"],18)
        self.assertEqual(data["claude"]["5h"]["left"],94)
        self.assertEqual(data["codex"]["7d"]["left"],93)
        self.assertNotIn("5h",data["codex"])
        self.assertIn("404",self.http("/__mdview/usage",token=False).splitlines()[0])
        page=self.http("/")
        self.assertIn('id="usage-panel"',page)
        self.assertIn('aria-label="Remaining Quota"',page)
        self.assertIn('<header>Remaining Quota<span>Resets in</span></header>',page)
        self.assertEqual(re.findall(r'data-provider="\w+"[^>]*>(\w+)<small>(\w+)</small>',page),
                         [("Codex","7d"),("Fable","7d"),("Claude","5h")])
        timer=m.USAGE_PANEL_JS.split("    function resetIn",1)[1].split("    function drawUsage",1)[0]
        subprocess.run(["node"],input="function resetIn"+timer+"""
        const assert=require('assert');
        Date.now=()=>0;
        assert.equal(resetIn("7d",288000),"3d 8h");
        assert.equal(resetIn("5h",8100),"2h 15m");
        assert.equal(resetIn("5h",25),"<1m");
        assert.equal(resetIn("7d",null),"—");
        const idle={left:100, reset:null};
        function display(name,period,sample){
          return resetIn(period,sample?.reset,awaitingFirstUse(name,period,sample));
        }
        assert.equal(display("claude","5h",idle),"5h");
        assert.equal(display("claude","5h",{left:100,reset:17999}),"4h 59m");
        assert.equal(display("claude","5h",{left:85,reset:null}),"—");
        assert.equal(display("claude","5h",undefined),"—");
        assert.equal(display("claude","7d",idle),"—");
        assert.equal(display("codex","5h",idle),"—");
        """,text=True,check=True)
        with patch.object(m.Handler,"live",False):
            self.assertNotIn('id="usage-panel"',self.http("/"))
        (folder/"codex-limits.json").write_text("invalid")
        run=folder/"runs"/"c0de0001-legacy"
        run.mkdir(parents=True)
        (run/"events.jsonl").write_text(json.dumps(dict(k="limits",w=dict(seven_day=1),r=now+90)))
        self.assertEqual(m.remaining_usage(str(self.root))["codex"]["7d"]["left"],0)

    def test_usage_follows_document_without_repolling(self):
        subprocess.run(["node"], input=r"""
        const assert = require("node:assert/strict");
        const window = {}; window.top = window;
        const frame = {};
        let requests = 0, tick, displayed;
        const document = {getElementById:()=>frame, addEventListener(){}};
        const setInterval = (fn, ms) => { assert.equal(ms,10000); assert(!tick); tick=fn; };
        const fetch = async () => ({ok:true, json:async()=>({id:++requests})});
        """ + m.USAGE_SOURCE_JS + r"""
        function openFile(){
          frame.contentWindow = {mdviewDrawUsage: s => displayed = s.id};
          return window.mdviewWatchUsage("test");
        }
        openFile();
        openFile(); // Navigating while the initial request is in flight.
        setImmediate(async () => {
          assert.equal(displayed,1);
          assert.equal(openFile().id,1);
          assert.equal(requests,1);
          displayed = null;
          await tick();
          assert.equal(displayed,2);
          assert.equal(openFile().id,2);
        });
        """, text=True, check=True)

    def test_chat_folder(self):
        bar=self.http(m.SPLIT_PATH).split('id="split-head">')[1].split('</div>')[0]
        self.assertLess(bar.index('id="split-folder"'),bar.index('id="split-kill"'))
        self.assertIn('Go to Folder</button>',bar)
        self.assertIn(f'id="split-kill" hidden>{m.END_ICON}End Process</button>',bar)
        self.assertIn(f'id="split-list">{m.LIST_ICON}<span>Chat List</span>',bar)
        def load(sid,directory=""):
            url=m.CHAT_LOAD+"?"+m.urllib.parse.urlencode(dict(sid=sid,dir=directory))
            return json.loads(self.http(url).split("\r\n\r\n")[1])
        rel="work/테스트 + #1%"
        folder=self.root/rel
        folder.mkdir(parents=True)
        expected=m.url_of(rel)+"/"
        self.assertEqual(load(self.sid,rel)["folder"],expected)
        self.assertEqual(load(self.sid)["folder"],"/")
        # Both providers can be opened from an ancestor's list.
        meta=self.state/"runs"/self.sid/"codex.json"
        self.assertFalse(meta.parent.exists())  # Viewing a blank chat creates no session.
        meta.parent.mkdir(parents=True)
        meta.write_text(json.dumps(dict(dir=rel,title="Codex",count=1)))
        self.assertEqual(load(self.sid,"work")["folder"],expected)
        claude=str(uuid.uuid4())
        transcript=self.root/".claude/projects"/re.sub("[^a-zA-Z0-9]","-",str(folder))/(claude+".jsonl")
        transcript.parent.mkdir(parents=True)
        transcript.write_text(json.dumps(dict(type="user",cwd=str(folder),message=dict(content="test")))+"\n")
        owned=self.state/"runs"/claude
        owned.mkdir(parents=True)
        (owned/"origin.json").write_text("{}")
        self.assertEqual(load(claude)["folder"],expected)
        meta.write_text(json.dumps(dict(dir=".")))
        self.assertEqual(load(self.sid,"work")["folder"],"/")
        for invalid in ("../", ".mdview"):
            meta.write_text(json.dumps(dict(dir=invalid)))
            self.assertNotIn("folder",load(self.sid))

    def test_finder(self):
        def post(path, token="page", origin="http://127.0.0.1:8766"):
            req = (f"POST {m.FINDER_PATH} HTTP/1.0\r\nHost: 127.0.0.1:8766\r\nCookie: mdview_key=test-cookie\r\n"
                   f"Origin: {origin}\r\nX-Mdview-Token: {token}\r\nContent-Type: text/plain\r\n"
                   f"Content-Length: {len(path)}\r\n\r\n{path}").encode()
            conn = Connection(req)
            m.Handler(conn, ("127.0.0.1",1), None)
            return conn.output.splitlines()[0]
        folder = self.root/"new folder"
        folder.mkdir()
        (folder/"test.md").touch()
        (self.root/"escape").symlink_to(self.root.parent)
        m.Handler.sync.token = "page"
        with patch.object(m.sys, "platform", "darwin"), patch.object(m.subprocess,"run") as run:
            with patch.object(m, "finder_icon", return_value='<img class="ic finder" alt="">'):
                self.assertRegex(self.http("/note.md"),r'id="mdview-finder"[^>]*><img class="ic finder"[^>]*>Open in Finder</button>')
            run.reset_mock()
            for path in ("/new%20folder/", "/new%20folder/test.md"):
                self.assertIn(b"200",post(path))
                run.assert_called_with(["/usr/bin/open","-a","Finder",str(folder)],
                                       check=True, timeout=5, stdin=subprocess.DEVNULL)
            run.reset_mock()
            for path in ("/escape/", "/%2e%2e/", "/missing/", "/.mdview"):
                self.assertIn(b"404",post(path))
            self.assertIn(b"403",post("/",token="bad"))
            self.assertIn(b"403",post("/",origin="https://example.org"))
            with patch.object(m.Handler,"live",False):
                self.assertIn(b"403",post("/"))
            run.assert_not_called()

    def test_root_up(self):
        (self.root/"child").mkdir()
        self.assertIn('<a class="up" role="link" aria-disabled="true">↑ Up</a>',self.http("/"))
        self.assertIn('<a class="up" href="/">↑ Up</a>',self.http("/child/"))

    def test_unauthenticated(self):
        with patch.object(m.Handler, "access_key", "wrong"):
            self.assertIn("403", self.http("/note.md").splitlines()[0])
        self.assertIn("mdview-refresh", self.http("/"))
        self.assertNotIn("cdn.jsdelivr.net", self.http("/note.md"))
        self.assertFalse((self.root/".mdview").exists())

    def test_explicit_chat_links(self):
        # Exercise the actual renderer callbacks without a network dependency on Marked.
        subprocess.run(["node"],input=JS_UI+m.RENDER_JS+r"""
        const assert = require("node:assert/strict");
        let r;
        const marked = {Marked:class {use(opts){r=opts.renderer}}};
        mdviewChatRenderer("notes");
        for(const name of ["preview.html","LICENSE","a/b.xyz","시안 1.html","x.yaml","/tmp/a.js"])
          assert(r.link(name,null,"label").includes("open?p="+encodeURIComponent(name)+"&amp;dir=notes"));
        assert(r.link("a%20b.html#top",null,"x").includes("p=a%20b.html&amp;"));
        assert(r.link("a.py:42",null,"x").includes("p=a.py&amp;"));
        assert(r.image("a.gif",null,"<alt>").includes("&lt;alt&gt;</a>"));
        assert.equal(r.image("https://example.org/p.png",null,"alt"),"alt");
        assert.equal(r.codespan("a.py"),"<code>a.py</code>");
        const nested=r.link("a.js",null,r.codespan("b/c.py"));
        assert(nested.includes("p=a.js") && !nested.includes("p=b") && nested.includes("<code>b/c.py</code>"));
        for(const bad of ["//host/x","data:text/html,x","javascript:alert(1)","file:///x","%2F%2Fhost/x","#top"])
          assert.equal(r.link(bad,null,"label"),"label");
        """,text=True,check=True)
        (self.root/"notes").mkdir()
        (self.root/"notes/note.md").write_text("local")
        (self.root/"notes/a b.xyz").write_text("data")
        for name in ("note.md","a%20b.xyz"):
            self.assertIn("Location: /notes/"+name,self.http(m.OPEN_PATH+"?dir=notes&p="+name))
        (self.root/"hidden.html").symlink_to(Path(m.__file__))
        self.assertIn("No file or folder",self.http(m.OPEN_PATH+"?p=hidden.html"))
        self.assertIn("No file or folder",self.http(m.OPEN_PATH+"?p=/unrelated/note.md"))
        absolute = m.urllib.parse.urlencode({"p":str(self.root/"notes/note.md")})
        self.assertIn("Location: /notes/note.md",self.http(m.OPEN_PATH+"?"+absolute))

    def test_html_preview(self):
        source="<script>window.example=1</script>"
        (self.root/"a b.html").write_text(source)
        page=self.http("/a%20b.html")
        self.assertIn('sandbox="allow-scripts" data-url="/a%20b.html?mdview-preview=1" hidden',page)
        self.assertIn("&lt;script&gt;window.example",page)
        self.assertNotIn(source,page)
        preview=self.http("/a%20b.html?mdview-preview=1")
        self.assertTrue(preview.endswith(source))
        self.assertIn("Content-Security-Policy: sandbox allow-scripts; default-src 'none'",preview)
        self.assertNotIn("allow-same-origin",preview)
        self.assertIn("Content-Type: text/plain",self.http("/a%20b.html?raw=1&mdview-preview=1"))
        self.assertNotIn("sandbox allow-scripts",self.http("/note.md?mdview-preview=1"))
        with patch.object(m,"MAX_TEXT",4):
            self.assertIn("415",self.http("/a%20b.html?mdview-preview=1").splitlines()[0])

    def test_picture_themes(self):
        (self.root/"plot.png").write_bytes(b"original")
        self.assertTrue(self.http("/plot.png?mdview-theme=dark").endswith("original"))
        (self.root/"plot.dark.png").write_bytes(b"alternate")
        self.assertTrue(self.http("/plot.png?mdview-theme=dark").endswith("alternate"))
        self.assertTrue(self.http("/plot.png?raw=1").endswith("original"))
        self.assertIn('<picture><source media="(prefers-color-scheme: dark)"',self.http("/plot.png",accept="text/html"))
        self.assertIn("mdview-theme",self.http("/note.md"))
        (self.root/"plot.dark.png").unlink()
        (self.root/"plot.dark.png").symlink_to(self.root/"note.md")
        self.assertTrue(self.http("/plot.png?mdview-theme=dark").endswith("original"))

    def test_edit(self):
        page = self.http("/note.md?edit=1")
        self.assertLess(page.index('id="save-status"'),page.index('class="edit-actions"'))
        self.assertIn('<div class="edit-actions"><button id="save-button">Save</button>',page)
        body=dict(path="/note.md",base=hashlib.sha256(b"Before").hexdigest(),content="After")
        self.assertIn("403",self.http(m.SAVE_PATH,body,False).splitlines()[0])
        self.assertIn("200",self.http(m.SAVE_PATH,body).splitlines()[0])
        self.assertEqual((self.root/"note.md").read_text(),"After")
        self.assertNotIn("200",self.http(m.SAVE_PATH,body).splitlines()[0])
        self.assertIn("404",self.http("/.mdview/runs").splitlines()[0])
    def test_codex(self):
        self.assertTrue(self.rpc("load")["new"])
        r=self.rpc("send",kind="user",text="hi",images=[dict(media="image/png",data="YWJj")],
                   files=[dict(name="file.txt",data="YWJj")])
        self.assertTrue(r["ok"],r)
        items=self.finish()
        self.assertEqual(json.loads(items[-2]["t"])["sandbox"],"workspace-write")
        self.assertIn("mdview-file",items[0]["t"])
        self.assertEqual(self.rpc("image",ref=items[0]["images"][0])["data"],"YWJj")
        self.assertEqual(self.rpc("list")["sessions"][0]["provider"],"Codex")
        r=self.rpc("send",kind="user",mode="workspace-write",text="next")
        events=self.http(m.CHAT_EVENTS+"?sid="+self.sid+"&offset="+str(r["offset"]))
        self.assertIn("workspace-write",events)
        self.assertIn("thread/resume",events)
        self.assertEqual(events.count('"k": "turn_start"'),1)
        self.assertEqual(len(self.finish()),10)
    def wait_partial(self, text):
        self.assertTrue(self.rpc("send",kind="user",text=text,effort="medium")["ok"])
        for _ in range(35):
            result=self.rpc("load")
            if result["items"] and result["items"][-1].get("t")=="안녕 세계":
                self.assertTrue(result["live"])
                self.assertEqual(result["items"][0]["effort"],"medium")
                self.assertEqual(result["items"][-1]["k"],"d")
                return result["offset"]
            time.sleep(.04)
        self.fail("No live message")
    def test_stream_rendering(self):
        js=m.CHAT_JS.split("// ---------- streaming text ----------")[1].split("// ---------- tools ----------")[0]
        script="""
        const assert=require("node:assert/strict");
        const cfg={interview:false}, streams=new Map(), nodes=[], timers=new Set();
        let replaying=false, pinned=false, scrolls=0;
        const atBottom=()=>pinned, toEnd=()=>scrolls++;
        const el=()=>({}), add=node=>{nodes.push(node); return node};
        const setMd=(node,text)=>node.text=text;
        const setTimeout=f=>{timers.add(f); return f}, clearTimeout=f=>timers.delete(f);
        function paint(){for(const f of timers) f();timers.clear()}
        """+js+"""
        delta("안녕 ", "a"); delta("세계", "a"); delta("second","b");
        assert.equal(timers.size,2);
        paint();
        assert.deepEqual(nodes.map(n=>n.text),["안녕 세계","second"]);
        assert.equal(scrolls,0);
        finalText("second!", "b");
        delta("!", "a");
        finalText("**안녕** $x$", "a");
        assert.equal(timers.size,0);
        assert.deepEqual(nodes.map(n=>n.text),["**안녕** $x$","second!"]);
        pinned=true;
        delta("partial","c"); finishStreams();
        assert.equal(nodes[2].text,"partial");
        assert.equal(streams.size,0);
        assert.equal(scrolls,1);
        delta("Claude"); finalText("Claude OK");
        assert.equal(nodes.length,4);
        assert.equal(nodes[3].text,"Claude OK");
        """
        subprocess.run(["node"],input=JS_UI+script,text=True,check=True)

    def test_stream_resume(self):
        offset=self.wait_partial("stream-test")
        (self.root/"continue").touch()
        events=self.http(m.CHAT_EVENTS+"?sid="+self.sid+"&offset="+str(offset))
        self.assertEqual(events.count('"k": "d"'),1)
        self.assertEqual(events.count('"k": "text"'),1)
        items=self.finish()
        self.assertEqual([i["k"] for i in items],["turn_start","text","done"])
        self.assertEqual(items[1]["t"],"안녕 세계!!")
    def test_stream_stop(self):
        self.wait_partial("stream-stop")
        self.assertTrue(self.rpc("send",kind="interrupt")["ok"])
        items=self.finish()
        self.assertEqual(items[-2]["t"],"안녕 세계")
        self.assertEqual(items[-1]["subtype"],"error_during_execution")
    def test_codex_meter(self):
        for turn in range(2):
            r=self.rpc("send",kind="user",text="usage")
            self.assertTrue(r["ok"])
            events=self.http(m.CHAT_EVENTS+"?sid="+self.sid+"&offset="+str(r["offset"]))
            items=[json.loads(line[6:])["e"] for line in events.splitlines() if line.startswith("data: ")]
            self.assertEqual([e["n"] for e in items if e["k"]=="meter"],[30,120])
            self.assertEqual(items[-2]["k"],"done")
            loaded=self.rpc("load",limit=1)
            self.assertEqual(loaded["limits"]["w"],dict(seven_day=.02,five_hour=.25))
            self.assertEqual(loaded["limits"]["r"],2000000000)
            self.assertEqual(loaded["limits"]["f"],1999990000)
            self.assertEqual(loaded["items"][-2],dict(k="meter",n=120))
            self.assertTrue(list((self.state/"codex/sessions").rglob("rollout-*.jsonl")))
            self.assertFalse((self.root/"sessions").exists())
            self.assertFalse((self.root/"mdview/sessions").exists())

    def test_codex_meter_fallback(self):
        self.assertTrue(self.rpc("send",kind="user",text="fallback")["ok"])
        self.assertEqual(self.finish()[-2],dict(k="meter",n=51))

    def send_card(self, **fields):
        if fields.get("kind")=="user": fields.setdefault("mode","workspace-write")
        response=self.http(m.CHAT_SEND,dict(sid=self.sid,**fields))
        return json.loads(response.split("\r\n\r\n",1)[1])

    def pending_cards(self,text="approve",count=3):
        self.assertTrue(self.send_card(kind="user",text=text)["ok"])
        for _ in range(35):
            snapshot=self.rpc("load",limit=1)
            cards=[e for e in snapshot["items"] if e["k"]=="perm"]
            if len(cards)==count: return cards
            if not snapshot["live"]: break
            time.sleep(.05)
        self.fail(snapshot)

    def test_approvals(self):
        cards=self.pending_cards()
        self.assertEqual(cards[0]["input"]["command"],"pwd")
        self.assertIn("+after",cards[1]["input"]["changes"][0]["diff"])
        self.assertEqual(len({c["id"] for c in cards}),3)
        request=dict(kind="perm",id=cards[0]["id"],behavior="allow")
        self.assertIn("403",self.http(m.CHAT_SEND,dict(sid=self.sid,**request),False).splitlines()[0])
        self.assertFalse(self.send_card(kind="perm",id="unknown",behavior="allow")["ok"])
        self.assertFalse(self.send_card(kind="perm",id=cards[0]["id"],behavior="always")["ok"])
        self.assertTrue(self.send_card(**request)["ok"])
        self.assertFalse(self.send_card(**request)["ok"])
        self.assertTrue(self.send_card(kind="perm",id=cards[2]["id"],behavior="allow")["ok"])
        self.assertTrue(self.send_card(kind="perm",id=cards[1]["id"],behavior="deny")["ok"])
        items=self.finish()
        self.assertEqual(items[-2]["t"],"Verified answers")
        self.assertFalse(items[-1]["err"])
        self.assertEqual(len([e for e in items if e["k"]=="perm_done"]),3)
        self.assertFalse(self.send_card(**request)["ok"])

    def test_approval_choices(self):
        card=self.pending_cards("session-check",1)[0]
        self.assertEqual(card["choices"],["similar","cancel"])
        self.assertFalse(self.send_card(kind="perm",id=card["id"],behavior="allow")["ok"])
        self.assertTrue(self.send_card(kind="perm",id=card["id"],behavior="similar")["ok"])
        self.assertFalse(self.finish()[-1]["err"])

    def test_stop_pending_approval(self):
        cards=self.pending_cards()
        self.assertTrue(self.rpc("send",kind="interrupt")["ok"])
        items=self.finish()
        self.assertEqual(items[-1]["subtype"],"error_during_execution")
        self.assertEqual([e["behavior"] for e in items if e["k"]=="perm_done"],["cancelled"]*3)
        self.assertFalse(self.send_card(kind="perm",id=cards[0]["id"],behavior="allow")["ok"])

    def test_tuning(self):
        for effort,fast in [("persistent",True),("low",False)]:
            self.assertTrue(self.rpc("send",kind="user",text="hi",model="gpt-6.3-astra",
                                     effort=effort,fast=fast)["ok"])
            settings=json.loads(self.finish()[-2]["t"])
            self.assertEqual(settings["effort"],effort)
            self.assertEqual(settings["serviceTier"],"fast" if fast else "default")
            self.assertEqual(settings["method"]=="thread/resume",not fast)
        self.assertFalse(self.rpc("send",kind="user",text="hi",effort="bad")["ok"])
        self.assertFalse(self.rpc("send",kind="user",text="hi",fast="false")["ok"])

    def meter_ui(self,controls,checks):
        js=m.CHAT_JS
        meter=js[js.index("  var HORSE ="):js.index("  // Pasted blocks and attached files")]
        turns=js[js.index("  var proposal ="):js.index("  // ---------- streaming text")] + \
              js[js.index("  function stopFollow()"):js.index("  function follow(from)")]
        slider=js[js.index("var tuning ="):js.index("// The menu names")]
        script = 'const cfg = '+json.dumps(dict(codex=True,controls=controls,sid="s"))+';'+"""
        const assert=require("assert"), fields={}, store={};
        let now=0, replaying=false, busy=false, sending=false, following=false, source=null, running={}, background=0;
        const stopBtn={},sendBtn={},compact=()=>{},status=()=>{},reportProcess=()=>{},addUser=()=>{},dropWaiting=()=>{};
        const performance={now:()=>now}, setInterval=fn=>fn, clearInterval=()=>{};
        const localStorage={getItem:k=>store[k],setItem:(k,v)=>store[k]=v,removeItem:k=>delete store[k]};
        class Path2D {
            constructor(){this.cells=[]}
            rect(x,y,size){this.cells.push([x,y,size])}
        }
        function $(k){return fields[k] ||= {focus(){},hidden:true,
            classList:{toggle(){},contains(){return false}},
            getContext(){const canvas=this, pitch=k==="meter-digits"?6:4;
                return {clearRect(){canvas.pixels=[];canvas.layers=[];canvas.rects=[]},save(){},restore(){},
                    setTransform(){},translate(){},
                    fillRect(x,y,w,h){(canvas.rects ||= []).push([x,y,w,h,this.fillStyle])},
                    drawImage(src){canvas.layerGlow=this.shadowColor;canvas.layers.push(src.pixels);canvas.pixels.push(...src.pixels)},
                    fill(path){for(const [x,y,size] of path.cells)
                        canvas.pixels.push([Math.floor(x/pitch),Math.floor(y/pitch),this.fillStyle,
                                            this.shadowColor,this.shadowBlur,size])}}},
            parentElement:{clientWidth:240},offsetWidth:200,offsetLeft:80,
            style:{setProperty(k,v){this[k]=v}},replaceChildren(...nodes){this.children=nodes;}, setAttribute(k,v){this[k]=v},
                                             addEventListener(k,v){this[k]=v}};}
        const document=$("document"),window=$("window"),modelEl=$("model");
        document.documentElement=$("html"); document.hidden=false;
        document.createElement=k=>k==="canvas"?$("layer"):{classList:{toggle(){}}};
        modelEl.options=[{textContent:"6.3 Astra"},{textContent:"6 Luna"}];
        modelEl.selectedOptions=[modelEl.options[0]]; modelEl.value="a";
        """+meter+slider+turns+checks
        subprocess.run(["node"],input=JS_UI+script,text=True,check=True)

    def test_turn_effort(self):
        self.meter_ui({"a":dict(levels=["low","medium","persistent"],effort="medium",fast=True),
                       "b":dict(levels=["low"],effort="low")},"""
        const slider=$("effort-range"), medium=codexLooks.get("medium"), persistent=codexLooks.get("persistent");
        function select(n){slider.value=n; slider.input()}
        function land(){
          for(let n=0;n<60 && meter.timer;n++){now+=METER_STEP; meter.timer()}
          assert.equal(meter.timer,null);
          assert.equal(meter.pose,"stand");
        }
        // A selection change during POST or before the first event only changes the next request.
        sending=true; select(2);
        assert.equal(meter.look,medium);
        sending=false; following=true; select(0);
        startTurn({effort:"medium"});
        assert.equal(meter.look,medium);
        select(2); $("fast-btn").click();
        assert.equal(tuning.effort,"persistent");
        assert.equal($("effort-current").textContent,"Persistent");
        assert.equal(meter.look,medium);
        setMeter(20); land();
        assert.equal(meter.look,medium);  // waiting for the next token batch
        setBusy(false);
        assert.equal(meter.look,medium);  // between queued turns
        startTurn({ids:["queued"],effort:"low"});
        assert.equal(meter.look,LOOKS.blue);
        assert.equal(tuning.effort,"persistent");
        setMeter(45); setBusy(false); stopFollow();
        assert.equal(meter.look,LOOKS.blue);
        land();
        assert.equal(meter.shown,45);
        assert.equal(meter.look,persistent);
        // Refreshing an active turn restores its own selection. Reset/model changes stay pending.
        replaying=true; startTurn({effort:"medium"}); setMeter(128); replaying=false;
        assert.equal(meter.look,medium);
        $("effort-reset").click();
        modelEl.value="b"; modelEl.change();
        assert.equal(tuning.effort,"low");
        assert.equal(meter.look,medium);
        assert.equal(meter.shown,128);
        setBusy(false);
        assert.equal(meter.look,LOOKS.blue);
        modelEl.value="a"; modelEl.change();
        startTurn({effort:null});
        assert.equal(meter.look,LOOKS.blue);
        setBusy(false);
        startTurn({}); select(2);  // legacy stream without effort
        assert.equal(meter.look,medium);
        setBusy(false);
        assert.equal(meter.look,persistent);
        """)

    def test_slider(self):
        (self.root/"config.toml").write_text('model_reasoning_effort = "ultra"\nservice_tier = "priority"')
        (self.root/"models_cache.json").write_text(json.dumps({"models":[
            dict(slug="a",visibility="list",supported_reasoning_levels=[dict(effort=k) for k in ("low","ultra","persistent")],
                 additional_speed_tiers=["fast"]),
            dict(slug="b",visibility="list",supported_reasoning_levels=[dict(effort="low")])]}))
        controls={}
        m.codex_options(controls)
        self.meter_ui(controls,"""
        assert.deepEqual(tuning,{effort:"ultra",fast:true});
        assert.equal(meter.look,codexLooks.get("ultra"));
        assert.equal($("effort-model").textContent,"6.3 Astra");
        assert.equal($("effort-current").textContent,"Ultra");
        assert.equal($("effort-stops").children.length,3);
        $("effort-btn").click();
        assert.equal($("effort-panel").style.left,"40px");
        assert.equal($("effort-panel").hidden,false);
        $("effort-range").value=2; $("effort-range").input(); $("fast-btn").click();
        assert.deepEqual(tuning,{effort:"persistent",fast:false});
        assert.equal(meter.look,codexLooks.get("persistent"));
        assert.equal($("effort-btn")["data-fast"],"off");
        modelEl.value="b"; modelEl.selectedOptions=[modelEl.options[1]]; modelEl.change();
        assert.equal($("effort-choice").textContent,"6 Luna");
        assert.equal($("effort-panel").hidden,false);
        assert.equal($("effort-stops").children.length,1);
        assert.equal($("fast-btn").disabled,true); assert.equal(tuning.effort,"low");
        assert.equal(meter.look,LOOKS.blue);
        modelEl.value="a"; modelEl.selectedOptions=[modelEl.options[0]]; modelEl.change();
        assert.deepEqual(tuning,{effort:"persistent",fast:false});
        assert.equal(meter.look,codexLooks.get("persistent"));
        $("effort-reset").click();
        assert.deepEqual(tuning,{effort:"ultra",fast:true});
        assert.equal(meter.look,codexLooks.get("ultra"));
        assert.equal($("effort-btn")["data-fast"],"on");
        $("effort-panel").keydown({key:"Escape",stopPropagation(){}});
        assert.equal($("effort-panel").hidden,true);
        """)

    def test_horse(self):
        levels=["low","medium","high","xhigh","max","ultra","persistent"]
        self.meter_ui({"a":dict(levels=levels,effort="low")},"""
        const horse=$("meter-horse"), digits=$("meter-digits"), slider=$("effort-range");
        const counts=digits.pixels, outlines=new Set();
        assert(counts.some(p=>p[2]==="#dcf7ff" && p[3]==="#369dff96" && p[4]===7.5));
        assert(counts.some(p=>p[2]==="#0c1b31" && p[3]==="transparent"));
        function checkGlow(){
          assert.equal($("meter").style["--meter-glow"],meter.look.glow+"e5");
          assert.equal($("meter").style["--meter-halo"],meter.look.glow+"66");
          assert.equal($("meter").style["--meter-glass"],meter.look.glow+"37");
          assert(horse.pixels.some(p=>p[2]===meter.look.dots[2] && p[3]===meter.look.glow+"d1"
                                      && p[4]===6.4 && p[5]===3));
        }
        function choose(i){slider.value=i; slider.input()}
        for (const [i,effort] of cfg.controls.a.levels.entries()) {
          choose(i);
          setModelLook("gpt-6.3-astra",false);
          assert.equal(meter.look,codexLooks.get(effort));
          const palette=meter.look.dots;
          checkGlow();
          outlines.add(palette[2]);
          const flames=horse.pixels.filter(([x,y,c])=>[3,4,6].includes(palette.indexOf(c)));
          assert.equal(flames.some(([x])=>x>=35),i>=1);
          assert.equal(flames.some(([x,y])=>x<=20 && y<10),i>=2);
          assert.equal(flames.some(([x,y])=>x<35 && y>=20),i>=4);
          const back=poses.stand.findIndex(row=>row[26]==="2");
          assert.equal(flames.some(([x,y])=>x===26 && y===back),i>=4);
          if(i>=4) assert.equal(meter.look.glow,"#ffa120");
          assert.equal(horse.layers.length,i>=5?2:0);
          if(i>=5){
            assert.equal(horse.layerGlow,meter.look.glow+"ea");
            const outline=layer=>layer.filter(p=>p[2]===palette[1] || p[2]===palette[2]);
            assert.deepEqual(outline(horse.layers[0]),outline(horse.layers[1]));
            assert.notDeepEqual(horse.layers[0],horse.layers[1]);
            assert.deepEqual([...new Set(horse.rects.map(r=>r[1]))],[26.6,32]);
          }
          assert.equal(!!meter.look.watch,i===6);
          assert.deepEqual(digits.pixels,counts);
          assert.equal(meter.timer,null);
        }
        assert.equal(outlines.size,5);
        assert.equal(codexLooks.get("xhigh"),LOOKS.fable);
        // The gold crest continues over the back throughout the stride and landing.
        for(const f of [...HORSE,...Object.values(poses)]){
          const fire=codexLooks.get("max").fire(f,0);
          for(let x=22;x<=30;x++){
            const y=f.findIndex(row=>row[x]==="2");
            assert.equal(fire[x+","+y],4);
          }
          assert(Object.values(fire).includes(6));
        }
        for (const name of ["ultra","persistent"]) {
          assert.strictEqual(codexLooks.get(name).fire,codexLooks.get("max").fire);
          assert.strictEqual(codexLooks.get(name).dots,codexLooks.get("max").dots);
        }
        const watch=$("watch-frames");
        assert.equal(watch.width,24*64);
        assert(watch.rects.some(([x,y,w,h,c])=>c==="#4affcd" && w===.88 && h===.88));
        const count=watch.rects.length;
        choose(4); assert.equal(horse.width,HW*4);
        choose(6); assert.equal(watch.rects.length,count);
        setMeter(100);
        function tick(){now+=METER_STEP; meter.timer()}
        tick(); tick();
        assert(meter.shown>0 && meter.flick>0);
        const state=[meter.shown,meter.phase,meter.flick,meter.timer];
        choose(0); choose(6);
        assert.deepEqual([meter.shown,meter.phase,meter.flick,meter.timer],state);
        while(now<1000) tick();
        assert.equal(meter.shown,100);
        const atEnd=meter.flick;
        for(let n=0;n<30 && meter.timer;n++) tick();
        assert.equal(meter.flick,atEnd);
        assert.equal(meter.pose,"stand"); assert.equal(meter.timer,null);
        replaying=true;
        for (const [n,expected] of [[8426,"8426"],[9999,"9999"],[10000," 10K"],[99999,"100K"],
                                    [123456,"123K"],[123500,"124K"],[999500,"  1M"],[229," 229"],[0,"   0"]]) {
          setMeter(n);
          assert.equal(digits.width,23*6);
          const lit=digits.pixels.filter(([x,y,c])=>c==="#dcf7ff");
          const decoded=Array.from({length:4},(_,i)=>{
            const rows=Array(7).fill(0);
            for(const [x,y] of lit) if(Math.floor(x/6)===i) rows[y]|=1<<(4-x%6);
            return Object.keys(FONT).find(k=>String(FONT[k])===String(rows));
          }).join("");
          assert.equal(decoded,expected);
          assert.equal($("meter").title,n+" output tokens this turn");
        }
        assert(!fields["meter-label"]);
        setMeter(180); setModelLook("test",true);
        assert.equal(meter.look,codexLooks.get("persistent"));
        assert.equal(meter.timer,null); assert.equal(meter.flick,atEnd);
        modelEl.value="b"; modelEl.change(); assert.equal(meter.look,LOOKS.blue);
        cfg.codex=false;
        setModelLook("claude-fable"); assert.equal(meter.look,LOOKS.fable); checkGlow();
        setModelLook("claude-fable",true); assert(!meter.look.fire); checkGlow();
        setModelLook("claude-opus"); assert(meter.look.storm); checkGlow();
        setModelLook("claude-opus",true); assert(!meter.look.storm); checkGlow();
        for(const name of ["claude-sonnet","claude-haiku"]){
          setModelLook(name); assert.equal(meter.look,LOOKS.blue); checkGlow();
        }
        """)

    def test_plan_controls(self):
        js=m.CHAT_JS
        script="""
        const assert=require("node:assert/strict");
        let proposal=null,busy=false,sending=false,confirmed=false,request=null,offset=null;
        const cfg={sid:"s"}, input={value:"draft",focus(){}}, attachments=["pic"];
        const previewCodexLook=()=>{};
        const modeEl={value:"plan",dispatchEvent(){}},modelEl={value:"test-b"},tuning={},sendBtn={};
        const el=()=>({classList:{add(){}},append(...args){this.children=args},remove(){}}),confirm=()=>confirmed;
        const post=async body=>{request=body;return {ok:true,offset:10}},follow=n=>offset=n;
        """+js[js.index("  function planCard("):js.index("  var sending = false;")]+"""
        (async()=>{
          planCard(el(),"My plan");
          const [run,revise]=proposal.actions.children;
          await run.onclick();assert.equal(request,null);
          confirmed=true;await run.onclick();
          assert.equal(request.mode,"workspace-write");
          assert.equal(modeEl.value,"workspace-write");
          assert(request.text.endsWith("My plan"));assert.equal(offset,10);
          assert.equal(input.value,"draft");assert.equal(attachments.length,1);
          revise.onclick();assert.equal(modeEl.value,"plan");
        })().catch(e=>{console.error(e);process.exitCode=1});
        """
        subprocess.run(["node"],input=JS_UI+script,text=True,check=True)

    def test_async_choice_ui(self):
        js=m.CHAT_JS
        script=r"""
        const assert=require("node:assert/strict"), cfg={sid:"s",codex:true}, tuning={},
              modeEl={value:"auto-review"}, modelEl={value:"default"};
        let request, closed, offset;
        const document={createTextNode:t=>el("text","",t)};
        function el(tag,cls,text){
          return {tag,text,value:"",children:[],classList:{add(){}},
            appendChild(c){this.children.push(c)},addEventListener(k,f){this[k]=f},
            querySelectorAll(sel){
              return this.children.flatMap(c=>[
                ...(sel==="button"?c.tag==="button":c.checked)?[c]:[], ...c.querySelectorAll(sel)]);
            }};
        }
        const post=async body=>{request=body;return {ok:true,offset:7}};
        const closePerm=e=>closed=e, follow=n=>offset=n;
        """+js[js.index("  function answerCard("):js.index("  function isLooking(")]+r"""
        const card=el("div");
        questionCard({k:"question",id:"call_123",input:{questions:[
          {id:"0",question:"배너가 보였나요?",options:[{label:"네"},{label:"아니요"}]}]}},card);
        card.children[0].children[2].children[0].checked=true;
        card.querySelectorAll("button")[0].click();
        setImmediate(()=>{
          assert.equal(request.text,"배너가 보였나요?\n아니요");
          assert.equal(request.kind,"user");assert.equal(request.answerTo,"call_123");
          assert.equal(request.now,true);assert.equal(request.mode,"auto-review");
          assert.equal(closed.behavior,"answer");assert.equal(offset,7);
        });
        """
        subprocess.run(["node"],input=JS_UI+script,text=True,check=True)

    def test_async_card_after_exit(self):
        class App(m.Handler):
            native_alerts = True
            alert_timers = {}
            alerted = set()
        self.assertTrue(self.send_card(kind="user",mode="auto-review",text="async-card")["ok"])
        items = self.finish()
        card = items[-2]
        self.assertEqual(card["k"],"question")
        self.assertEqual(card["input"]["questions"][0]["options"],[{"label":"네"},{"label":"아니요"}])
        self.assertFalse(self.rpc("load")["live"])
        with patch.object(m.threading,"Timer") as timer, patch("sys.stdout",new_callable=io.StringIO) as pipe:
            App.scan_prompts({})
            App.scan_prompts({})
            timer.assert_called_once()
            _, callback, args = timer.call_args.args
            callback(*args)
            payload = json.loads(pipe.getvalue())
            self.assertIn(self.sid,payload["chat"])
            self.assertIn("async-card",payload["title"])
            self.assertIn("question",payload["title"])
        answer = dict(kind="user",text="배너가 보였나요?\n네",answerTo=card["id"],now=True,mode="auto-review")
        self.assertTrue(self.send_card(**answer)["ok"])
        result = self.finish()
        self.assertFalse(result[-1]["err"])
        self.assertIn(dict(k="perm_done",id=card["id"],behavior="answer"),result)
        self.assertTrue(any(e["k"]=="turn_start" and e["t"]==answer["text"] for e in result))
        self.assertEqual(self.send_card(**answer)["error"],"closed")
        self.assertFalse((self.state/"runs"/self.sid/"questions.json").exists())

    def test_unopened_choice_and_approval(self):
        class App(m.Handler):
            native_alerts = True
            alert_timers = {}
            alerted = set()
        directory = "한 글&+"
        (self.root/directory).mkdir()
        cursors = {}
        for mode, text in [("auto-review","ordinary-input"), ("workspace-write","session-check")]:
            self.assertTrue(self.send_card(kind="user",mode=mode,dir=directory,text=text)["ok"])
            (self.state/"titles.json").write_text(json.dumps({self.sid:"실험 조건"}))
            # No chat page, load request or event stream until the simulated click.
            with patch("sys.stdout",new_callable=io.StringIO) as pipe, patch.object(m,"ALERT_DELAY",0.05):
                for _ in range(100):
                    App.scan_prompts(cursors)
                    if pipe.getvalue(): break
                    time.sleep(.03)
                payload = json.loads(pipe.getvalue())
                self.assertIn("실험 조건",payload["title"])
                self.assertIn("question" if mode=="auto-review" else "permission",payload["title"])
                chat = payload["chat"]
                self.assertEqual(m.urllib.parse.parse_qs(m.urllib.parse.urlsplit(chat).query),
                                 {"sid":[self.sid],"dir":[directory],"notification":["1"]})
                split = m.SPLIT_PATH + "?" + m.urllib.parse.urlencode(dict(doc="/README.ko.md",chat=chat))
                self.assertIn(m.html.escape(chat),self.http(split))
                self.assertIn(self.sid,self.http(chat))
                card=self.rpc("load")["items"][-1]
                self.assertEqual(card["k"],"perm")
                reply = (dict(behavior="answer",answers={"method":"HF","detail":"고정 밀도"})
                         if mode=="auto-review" else dict(behavior="similar"))
                self.assertTrue(self.send_card(kind="perm",id=card["id"],**reply)["ok"])
                self.assertFalse(self.finish()[-1]["err"])
                App.scan_prompts(cursors)
                self.assertEqual(len(pipe.getvalue().splitlines()),1)

    def test_background_claude(self):
        class App(m.Handler):
            native_alerts = True
            alert_timers = {}
            alerted = set()
        sid = str(uuid.uuid4())
        folder = self.state/"runs"/sid
        folder.mkdir(parents=True)
        (folder/"runner.json").write_text(json.dumps(dict(dir="work")))
        events = folder/"events.jsonl"
        events.write_text(json.dumps(dict(k="turn_start",t="첫 대화"))+"\n"+
                          json.dumps(dict(k="perm",id="a",tool="Bash")))
        cursors = {}
        with patch.object(m.threading,"Timer") as timer, patch("sys.stdout",new_callable=io.StringIO) as pipe:
            App.scan_prompts(cursors)
            timer.assert_not_called()
            with events.open("a") as stream: stream.write("\n")
            App.scan_prompts(cursors)
            App.scan_prompts(cursors)
            timer.assert_called_once()
            _,callback,args=timer.call_args.args
            callback(*args)
            payload=json.loads(pipe.getvalue())
            self.assertIn("첫 대화",payload["title"])
            self.assertIn("dir=work",payload["chat"])
            with events.open("a") as stream:
                for kind in ["perm","perm_done"]:
                    stream.write(json.dumps(dict(k=kind,id="b",tool="Bash"))+"\n")
            App.scan_prompts(cursors)
            callback(*timer.call_args.args[2])
            App.schedule_prompt(sid,dict(k="perm",id="c",tool="Edit"),(folder/"runner.json").stat().st_ino)
            (folder/"runner.json").unlink()
            callback(*timer.call_args.args[2])
            self.assertEqual(len(pipe.getvalue().splitlines()),1)

    def test_native_plan(self):
        for skip in (False,True):
            self.assertTrue(self.send_card(kind="user",mode="plan",model="test-b",
                                           text="plan-skip" if skip else "plan-input")["ok"])
            for _ in range(40):
                items=self.rpc("load")["items"]
                if items and items[-1]["k"]=="perm": break
                time.sleep(.05)
            card=items[-1]
            self.assertEqual(card["tool"],"AskUserQuestion")
            request=dict(kind="perm",id=card["id"])
            self.assertFalse(self.send_card(**request,behavior="allow")["ok"])
            self.assertFalse(self.send_card(**request,behavior="answer",answers={"detail":"x"})["ok"])
            if skip:
                self.assertTrue(self.send_card(**request,behavior="skip")["ok"])
            else:
                self.assertTrue(self.send_card(**request,behavior="answer",answers={"method":"HF","detail":"고정 밀도"})["ok"])
            events=self.finish()
            self.assertFalse(events[-1]["err"],events[-1])
            self.assertTrue(events[-2]["plan"])
            self.assertEqual(events[-2]["t"],"Final plan")
            self.assertTrue(self.send_card(kind="user",mode="workspace-write",implement=True,text="implement-check")["ok"])
            self.assertFalse(self.finish()[-1]["err"])

    def test_mode_mismatch(self):
        (self.root/"reject-mode").touch()
        self.assertTrue(self.rpc("send",kind="user",mode="read-only",text="check")["ok"])
        items=self.finish()
        self.assertEqual([i["k"] for i in items],["turn_start","done"])
        self.assertTrue(items[-1]["err"])
        self.assertIn("did not accept",items[-1]["text"])

    def test_permissions(self):
        for mode, sandbox, policy, reviewer in [
                ("plan","read-only","never","user"),
                ("auto-review","workspace-write","on-request","auto_review"),
                ("full-access","danger-full-access","never","user"),
                ("read-only","read-only","never","user"),
                ("workspace-write","workspace-write","on-request","user")]:
            text="plan-check" if mode=="plan" else "next"
            self.assertTrue(self.rpc("send",kind="user",mode=mode,text=text)["ok"])
            settings=json.loads(self.finish()[-2]["t"])
            self.assertEqual((settings["sandbox"],settings["policy"],settings["reviewer"]),(sandbox,policy,reviewer))
            self.assertEqual(settings["method"]=="thread/resume",mode!="plan")
        self.assertFalse(self.rpc("send",kind="user",mode="danger-full-access",text="bad")["ok"])
    def test_model_labels(self):
        self.assertTrue(m.codex_options().startswith('<option value="gpt-6.3-astra" selected>6.3 Astra</option>'))
        (self.root/"config.toml").write_text('model = "gpt-6.2-sol"\n[other]\nmodel="gpt-6-luna"')
        options=m.codex_options()
        self.assertTrue(options.startswith('<option value="gpt-6.3-astra">6.3 Astra</option>'
                                           '<option value="gpt-6.2-sol" selected>6.2 Sol</option>'))
        self.assertEqual(options.count(" selected"),1)
        for label in ("6.3 Astra","6.1 Terra","6 Luna"):
            self.assertIn(label,options)
        self.assertNotIn("CLI default",options)
        self.assertNotIn('value="default"',options)
    def test_model_switch(self):
        for name in ("test-a","test-b","default"):
            self.assertTrue(self.rpc("send",kind="user",model=name,text="hi")["ok"])
            settings=json.loads(self.finish()[-2]["t"])
            self.assertEqual(settings["method"]=="thread/resume",name!="test-a")
            self.assertEqual(settings["model"],None if name=="default" else name)
        self.assertFalse(self.rpc("send",kind="user",model="--bad",text="hi")["ok"])
    def test_queue_controls(self):
        js=m.CHAT_JS
        script="""
        const assert=require("node:assert/strict"),cfg={codex:true,sid:"test"};
        const sent=[],busy=true,input={value:""},attachments=[],provider="Codex";
        const post=async data=>{sent.push(data);return {ok:true}};
        const send=(force,how)=>sent.push({how});
        const atBottom=()=>false, userText=(n,t)=>n.value=t;
        const Node={DOCUMENT_POSITION_FOLLOWING:4};
        function el(){
          return {
            children:[],classList:{add(){},remove(){}},
            get firstChild(){return this.children[0]},
            get lastChild(){return this.children.at(-1)},
            appendChild(n){this.children.push(n);n.parentNode=this},
            removeChild(n){this.children.splice(this.children.indexOf(n),1);n.parentNode=null},
            insertBefore(n,other){
              if(n.parentNode)n.parentNode.removeChild(n);
              this.children.splice(this.children.indexOf(other),0,n);n.parentNode=this
            },
            compareDocumentPosition(n){return log.children.indexOf(this)<log.children.indexOf(n)?4:0},
            addEventListener(k,fn){this[k]=fn}
          }
        }
        const log=el(),setBusy=()=>{},setMeter=()=>{};
        """+js[js.index("  function add(node, queued)"):js.index("  function setMd(")] + \
            js[js.index("  let interviewPrompt ="):js.index("  // ---------- streaming text")] + \
            js[js.index("  function sendNow()"):js.index("  function denyNewestCard()")] + """
        addWaiting({id:"1",t:"first"});addWaiting({id:"2",t:"second"});
        add({value:"reply"});
        sendNow(); assert.equal(sent[0].id,"2");
        promoteWaiting({id:"2",k:"promoted"});
        assert.deepEqual(log.children.map(n=>n.value),["reply","second","first"]);
        waiting[0].row.lastChild.click();assert.equal(sent[1].id,"1");
        input.value="draft";sendNow();assert.equal(sent[2].how,"now");
        startTurn({ids:["1"],t:"first"});
        assert.equal(waiting.length,0);
        assert.deepEqual(log.children.map(n=>n.value),["reply","second","first"]);
        """
        subprocess.run(["node"],input=JS_UI+script,text=True,check=True)

    def test_queue_and_selected_steer(self):
        start=self.rpc("send",kind="user",text="steer-test",effort="medium")
        first=self.rpc("send",kind="user",text="first",model="test-a",effort="persistent")
        second=self.rpc("send",kind="user",text="second",effort="high")
        last=self.rpc("send",kind="user",text="last",model="test-b",effort="low")
        self.assertTrue(first["queued"] and last["queued"])
        saved=self.rpc("load")
        self.assertTrue(saved["live"])
        self.assertEqual([e["t"] for e in saved["items"] if e["k"]=="queued"],["first","second","last"])
        self.assertTrue(self.rpc("send",kind="sendnow",id=second["id"])["ok"])
        items=self.finish()
        self.assertEqual([e["t"] for e in items if e["k"]=="turn_start"],["steer-test","first","last"])
        self.assertEqual([e["effort"] for e in items if e["k"]=="turn_start"],["medium","persistent","low"])
        answers=[e["t"] for e in items if e["k"]=="text"]
        self.assertEqual(answers[0],"second")
        self.assertEqual([json.loads(a)["model"] for a in answers[1:]],["test-a","test-b"])
        self.assertEqual([json.loads(a)["effort"] for a in answers[1:]],["persistent","low"])
        self.assertEqual([e["id"] for e in items if e["k"]=="promoted"],[second["id"]])
        stream=self.http(m.CHAT_EVENTS+"?sid="+self.sid+"&offset="+str(start["offset"]))
        self.assertEqual(stream.count('"k": "exit"'),1)
        self.assertEqual(stream.count('"k": "turn_start"'),3)
    def test_steer_draft(self):
        self.rpc("send",kind="user",text="steer-test")
        reply=self.rpc("send",kind="user",now=True,text="수정",images=[dict(media="image/png",data="YWJj")],
                       files=[dict(name="file.txt",data="YWJj")])
        self.assertTrue(reply["steering"])
        items=self.finish()
        self.assertIn("mdview-file",next(e["t"] for e in items if e["k"]=="text"))
        self.assertEqual(sum(e["k"]=="turn_start" for e in items),1)
        self.assertFalse(self.rpc("send",kind="sendnow",id=reply["id"])["ok"])
    def test_steer_boundary(self):
        for scenario,expected in [("late","promoted"),("reject","deferred"),("unknown","unconfirmed")]:
            self.sid="c0de0001-"+str(uuid.uuid4())[9:]
            self.rpc("send",kind="user",text="steer-"+scenario)
            sent=self.rpc("send",kind="user",now=True,text="next")
            items=self.finish()
            self.assertEqual([e["id"] for e in items if e["k"]==expected],[sent["id"]])
            self.assertEqual(sum(e["k"]=="turn_start" for e in items),2 if scenario=="reject" else 1)
    def test_stop_and_queue(self):
        self.rpc("send",kind="user",text="wait")
        sent=self.rpc("send",kind="user",text="next",mode="read-only",now=True)
        self.assertFalse(sent["steering"])
        self.assertEqual(self.rpc("send",kind="sendnow",id=sent["id"])["error"],"different_mode")
        self.assertTrue(self.rpc("send",kind="interrupt")["ok"])
        items=self.finish()
        self.assertEqual(json.loads(items[-2]["t"])["sandbox"],"read-only")
        self.assertEqual([e["subtype"] for e in items if e["k"]=="done"],["error_during_execution","success"])
    def test_queue_integrity(self):
        self.rpc("send",kind="user",text="wait")
        self.rpc("send",kind="user",text="next")
        path=self.state/"runs"/self.sid/"queue.json"
        state=json.loads(path.read_text())
        state["waiting"][0]["mode"]="full-access"
        path.write_text(json.dumps(state))
        items=self.finish()
        self.assertEqual(sum(e["k"]=="turn_start" for e in items),1)
        self.assertIn("Queue verification failed",items[-1]["text"])

    def test_shutdown_with_queue(self):
        self.rpc("send",kind="user",text="wait")
        sent=self.rpc("send",kind="user",text="never run")
        self.assertTrue(self.rpc("send",kind="shutdown")["ok"])
        items=self.finish()
        self.assertEqual([e["id"] for e in items if e["k"]=="unsent"],[sent["id"]])
        self.assertEqual(sum(e["k"]=="turn_start" for e in items),1)

    def test_stop(self):
        self.rpc("send",kind="user",text="wait")

        self.assertTrue(self.rpc("send",kind="interrupt")["ok"])
        self.assertEqual(self.finish()[-1]["subtype"],"error_during_execution")
    def test_error(self):
        self.assertFalse(self.rpc("send",kind="user",text="bad",dir="../")["ok"])
        self.assertFalse(self.rpc("send",kind="user",text="bad",mode="auto")["ok"])
        self.rpc("send",kind="user",text="fail")
        self.assertEqual(self.finish()[-1]["text"],"mock failure")
    def test_claude(self):
        self.sid=str(uuid.uuid4())
        r=self.rpc("send",kind="user",text="test",mode="manual")
        self.assertTrue(r["ok"],r)
        self.finish()
        events=(self.state/"runs"/self.sid/"events.jsonl").read_text()
        self.assertIn("Claude OK",events)
        saved = self.rpc("load")
        self.assertTrue(saved["archived"])
        self.assertIn("Claude OK",str(saved["items"]))
        self.assertEqual(self.rpc("list")["sessions"][0]["id"],self.sid)
        self.assertFalse(self.rpc("send",kind="user",text="cannot resume")["ok"])

if __name__=="__main__":
    unittest.main()
