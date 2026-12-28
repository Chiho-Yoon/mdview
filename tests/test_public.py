"""Independent acceptance checks with isolated HOME, Git transports and mock tools."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE / "backend"))
from command import perform
from documents import files
from git import source
from research import layout
from workspace import store, tools


class Isolated(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.temp = Path(self.temporary.name).resolve()
        env = patch.dict(os.environ,HOME=str(self.temp),MDVIEW_SUPPORT=str(self.temp/"Support"),
                         GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null",PATH="/usr/bin:/bin")
        env.start()
        self.addCleanup(env.stop)
        self.root = self.temp / "연구 文件 one"
        self.root.mkdir()
        self.item = store.register(self.root)
        self.wid = self.item["id"]
        os.environ["MDVIEW_WORKSPACE"] = self.wid
        self.data = store.state()

    def call(self,op,**args):
        return perform(dict(op=op,id=self.wid,**args))


class WorkspaceTests(Isolated):
    def test_registry(self):
        self.assertFalse(self.item["trusted"])
        self.assertEqual(list(self.root.iterdir()),[])
        self.assertEqual(store.register(self.root)["id"], self.wid)
        self.assertNotEqual(store.register(self.temp)["id"],self.wid)
        self.assertFalse(files.resolve(str(self.temp),"/Support/settings.json"))
        store.trust(self.wid,True)
        new = self.root.rename(self.temp/"Moved")
        self.root.mkdir()
        with self.assertRaises(ValueError):
            store.workspace(self.wid,True)
        with self.assertRaises(ValueError):
            store.register(self.root,self.wid)
        self.assertFalse(store.register(new,self.wid)["trusted"])
        self.assertEqual(store.workspace(self.wid)["root"],str(new))

    def test_chat_and_git_gates(self):
        store.configure(codexEnabled=True, codexPath="/usr/bin/false")
        with patch("subprocess.run") as process:
            with self.assertRaises(ValueError):
                self.call("git",action="init")
            with self.assertRaises(ValueError):
                store.provider("codex")
            process.assert_not_called()
        store.trust(self.wid,True)
        self.assertEqual(store.provider("codex"),"/usr/bin/false")
        store.configure(codexEnabled=False)
        with self.assertRaises(ValueError):
            store.provider("codex")

    def test_hide_recent_preserves_state(self):
        store.write(self.data/"preferences.json",{"mdview-nav-width":"280"})
        self.call("hideRecent")
        self.assertTrue(self.call("info")["recent"][0]["hidden"])
        opened = self.call("open",path=self.root)
        self.assertEqual(opened["id"],self.wid)
        self.assertFalse(opened.get("hidden"))
        self.assertEqual(store.read(self.data/"preferences.json",{}),{"mdview-nav-width":"280"})

    def test_chat_setup(self):
        self.assertIn("Do not create",layout.assistant_prompt(layout.builtin()))
        self.assertIn("JSON",layout.assistant_prompt(layout.builtin()))
        with self.assertRaises(ValueError):
            self.call("configure",values={"codexMode":"full-access"})
        self.call("configure",values={"codexMode":"plan"})
        self.assertEqual(self.call("info")["settings"]["codexMode"],"plan")

    def test_render_gate(self):
        path = self.root/"README.md"
        path.symlink_to(self.temp/"secret.md")
        (self.temp/"secret.md").write_text("external hidden contents")
        (self.root/".mdview").mkdir()
        (self.root/".mdview/trash.json").write_text("DO NOT TOUCH")
        process = subprocess.Popen([sys.executable,"-I","-B",BASE/"backend/server/viewer.py",self.wid],
                                   stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:
            line = process.stdout.readline()
            self.assertTrue(line,process.stderr.read().decode() if not line else "")
            ready = json.loads(line)
            def fetch(path,cookie=ready["key"]):
                conn = http.client.HTTPConnection("127.0.0.1",ready["port"],timeout=5)
                try:
                    conn.request("GET",path,headers={"Cookie":"mdview_key="+cookie})
                    res = conn.getresponse()
                    return res.status,res.read()
                finally:
                    conn.close()
            self.assertEqual(fetch("/", "bad")[0],403)
            self.assertNotIn(b"external hidden contents",fetch("/")[1])
            self.assertEqual(fetch("/README.md")[0],404)
            self.assertEqual(fetch("/__mdview/assets/../backend/command.py")[0],404)
            self.assertEqual(fetch("/__mdview/assets/katex.min.js")[0],200)
            self.assertIn(b"mdview://assistants",fetch("/__mdview/chats")[1])
            self.assertEqual((self.root/".mdview/trash.json").read_text(),"DO NOT TOUCH")
        finally:
            process.stdin.close()
            process.wait(timeout=10)
            error = process.stderr.read().decode()
            process.stdout.close()
            process.stderr.close()
        self.assertEqual(process.returncode,0,error)

    def test_save(self):
        f = self.root/"file.md"
        f.write_text("before")
        digest = hashlib.sha256(f.read_bytes()).hexdigest()
        self.assertEqual(files.save(self.root,f.name,digest,b"now"),0)
        self.assertEqual(files.save(self.root,f.name,digest,b"stale"),10)
        self.assertEqual(f.read_text(),"now")
        path = self.root/"trick"
        path.symlink_to(self.temp)
        self.assertFalse(files.resolve(str(self.root),"/trick/secret.md"))
        self.assertFalse(files.resolve(str(self.root),"/%2e%2e/secret.md"))
        self.assertFalse(files.resolve(str(self.root),"/%2egit/config"))
        self.assertNotEqual(files.save(self.root,"trick/secret.md",digest,b"after"),0)

    def test_create_file_without_trust(self):
        path = self.root / "연구 + space #1.md"
        url = self.call("document",path=str(path))["url"]
        self.assertTrue(url.endswith("?edit=1"))
        self.assertEqual(path.read_bytes(),b"")
        path.write_text("safe")
        (self.root/"link").symlink_to(self.temp)
        for target in [path,self.temp/"outside.txt",self.root/"link/other.md",self.root/".hidden.md",self.root/"x.app"]:
            with self.assertRaises(ValueError):
                self.call("document",path=str(target))
        self.assertEqual(path.read_text(),"safe")


class ResearchTests(Isolated):
    def apply(self,structure=None):
        raw = structure or layout.builtin()
        expected = self.call("preview",layout=raw)["changes"]
        self.call("apply",layout=raw,expected=expected)

    def test_project_lifecycle(self):
        readme = self.root/"README.md"
        readme.write_text("# Preserve me\n")
        expected = self.call("preview",layout=layout.builtin())["changes"]
        self.assertIn("Keep  README.md",expected)
        self.assertEqual(list(self.root.iterdir()),[readme])
        self.apply()
        self.assertEqual(readme.read_text(),"# Preserve me\n")
        self.call("project",name="Study A",action="new")
        self.call("project",name="Study A",newName="실험 1",action="rename")
        self.call("project",name="실험 1",action="archive")
        records = self.call("projects")["items"]
        self.assertEqual(records[0]["status"],"Archived")
        self.assertIn("# Preserve me",readme.read_text())
        self.assertIn("Archived",readme.read_text())
        self.assertEqual(readme.read_text().count(layout.START),1)
        self.assertTrue((self.root/"projects/실험 1/manuscript").is_dir())
        self.assertIn("outputs/",(self.root/".gitignore").read_text())
        self.call("project",name="실험 1",action="activate")
        self.assertEqual(self.call("projects")["items"][0]["status"],"Active")
        with self.assertRaises(ValueError):
            self.call("project",name="실험 1",action="new")

    def test_custom_and_reset(self):
        structure = dict(layout.builtin(),projects="Studies",folders=["Drafts","Figures"],
                         private=["Drafts"],files={"Notes.md":"Custom\n"},instructions="Always document units.")
        self.call("default",layout=json.dumps(structure))
        self.assertEqual(self.call("info")["structure"],structure)
        self.assertEqual(list(self.root.iterdir()),[])
        self.apply(structure)
        self.call("default",layout=layout.builtin())
        self.assertEqual(self.call("projects")["structure"],structure)
        self.call("project",name="A",action="new")
        self.assertEqual((self.root/"Studies/A/Notes.md").read_text(),"Custom\n")
        self.assertTrue((self.root/"Studies/A/Figures").is_dir())
        self.assertIn("Always document units.",(self.root/"docs/SHARED.md").read_text())

    def test_readme_preserves_existing_bytes(self):
        original = b"# Existing notes  \r\n  spacing  \r\n\r\n\r\n"
        path = self.root/"README.md"
        path.write_bytes(original)
        self.apply()
        self.call("project",name="A",action="new")
        self.assertTrue(path.read_bytes().startswith(original+layout.START.encode()+b"\r\n"))
        with path.open("ab") as out:
            out.write(b"  After the table  \r\n")
        self.call("project",name="A",action="archive")
        self.assertTrue(path.read_bytes().startswith(original))
        self.assertTrue(path.read_bytes().endswith(b"  After the table  \r\n"))

    def test_conflicts_and_unsafe_proposals(self):
        standard = layout.builtin()
        for bad in [dict(folders=["../evil"]),dict(projects="docs"),dict(private=["x"]),
                    dict(files={".git/config":"bad"}),dict(files={"tool.py":"bad"}),
                    dict(folders=["data","Data","outputs"]),dict(hook="!do something")]:
            with self.assertRaises(ValueError):
                self.call("preview",layout=dict(standard,**bad))
        preview = self.call("preview",layout=standard)
        (self.root/"README.md").write_text("New")
        with self.assertRaises(ValueError):
            self.call("apply",layout=standard,expected=preview["changes"])
        (self.root/"docs").symlink_to(self.temp)
        with self.assertRaises(ValueError):
            self.apply()
        self.assertFalse((self.temp/"SHARED.md").exists())

    def test_portable_template_requires_confirmation(self):
        templates = self.root/"templates"
        templates.mkdir()
        structure = dict(layout.builtin(),projects="My Studies")
        (templates/"structure.json").write_text(json.dumps(structure))
        listing = self.call("projects")
        self.assertEqual(listing["candidate"],structure)
        self.assertIsNone(listing["structure"])
        self.assertEqual(list(self.root.iterdir()),[templates])
        self.apply(structure)
        (self.root/"README.md").write_text("User text\n"+layout.START+"\n")
        with self.assertRaisesRegex(ValueError,"markers"):
            self.call("project",name="A",action="new")
        self.assertFalse((self.root/"My Studies/A").exists())


class ToolTests(Isolated):
    def fake(self,name,content):
        tool = self.temp/name
        tool.write_text("#!/bin/sh\n"+content)
        tool.chmod(0o700)
        tools.action(dict(tool=name,action="path",path=str(tool)))
        return tool

    def test_connect_and_disconnect(self):
        self.fake("codex",'case "$1" in --version) echo "Codex test";; login) echo PRIVATE_MARKER;; esac\n')
        result = tools.probe("codex")
        self.assertTrue(result["enabled"])
        self.assertNotIn("PRIVATE_MARKER",json.dumps(result))
        self.assertNotIn("PRIVATE_MARKER",json.dumps(store.settings()))
        tools.action(dict(tool="codex",action="disconnect"))
        self.assertFalse(store.settings()["codexEnabled"])
        self.fake("claude",'case "$1" in --version) echo 1;; --help) echo --input-format --permission-prompts manual --include-partial-messages;; *) exit 1;; esac\n')
        self.assertFalse(tools.probe("claude")["enabled"])
        self.assertFalse(store.settings()["claudeEnabled"])

    def test_failed_install_preserves_previous(self):
        old = self.fake("gh","exit 0\n")
        with patch("subprocess.run",side_effect=subprocess.CalledProcessError(1,["test"])):
            with self.assertRaises(subprocess.CalledProcessError):
                tools.install("gh")
        self.assertEqual(store.executable("gh"),str(old))

    def test_login_completion_no_secrets_and_cancel(self):
        self.fake("claude",'echo "private account response"\nexit 1\n')
        store.configure(claudeEnabled=True)
        with patch.object(subprocess,"run") as start:
            result = tools.action(dict(tool="claude",action="login"))
            args = start.call_args.args[0]
        self.assertFalse(store.settings()["claudeEnabled"])
        self.assertEqual(args[:3],["/usr/bin/open","-a","Terminal"])
        # A fixture shell, no real terminal or provider, supplies a cancelled sign-in.
        command = subprocess.run([args[3]],capture_output=True)
        self.assertEqual(command.returncode,1)
        self.assertEqual((store.support()/"tools/claude.result").read_text(),result["attempt"]+" 1\n")
        self.assertNotIn("private account",json.dumps(store.settings()))

    def test_compatibility_and_expiration(self):
        self.fake("claude",'echo "--input-format"\n')
        with self.assertRaisesRegex(ValueError,"manual approvals"):
            tools.action(dict(tool="claude",action="connect"))
        self.fake("claude",'''case "$1" in
            --version) echo "Claude test";;
            --help) echo "--input-format --permission-prompts manual --include-partial-messages";;
            *) echo '{"loggedIn":true, "email":"demo@example.org", "other":"private"}';;
        esac''')
        result = tools.probe("claude")
        self.assertEqual(result["account"],"demo@example.org")
        self.assertNotIn("private",json.dumps(result))
        self.assertNotIn("demo@",json.dumps(store.settings()))
        self.fake("gh",'case "$1" in --version) echo "gh test";; *) echo test-user;; esac')
        self.assertEqual(tools.probe("gh")["account"],"test-user")
        Path(store.executable("gh")).write_text('''#!/bin/sh
            if [ "$1" = "--version" ]; then echo "gh test"; else exit 1; fi
        ''')
        self.assertFalse(tools.probe("gh")["enabled"])
        self.assertFalse(store.settings()["ghEnabled"])

    def test_codex_display_account_only(self):
        self.fake("codex",'''case "$1" in
            --version) echo "codex test";;
            app-server)
                if [ "$3" != "--enable" ]; then
                    read line
                    echo '{"id":1,"result":{}}'
                    read line
                    read line
                    echo '{"id":2,"result":{"account":{"email":"demo@example.org","extra":"private"}}}'
                fi;;
        esac''')
        result = tools.probe("codex")
        self.assertEqual(result["account"],"demo@example.org")
        self.assertNotIn("private",json.dumps(result))
        self.assertNotIn("demo@",json.dumps(store.settings()))


class GitTests(Isolated):
    def setUp(self):
        super().setUp()
        store.trust(self.wid,True)
        self.do("init")
        self.do("identity",name="Example",email="test@example.org")

    def do(self,action,**kwargs):
        return self.call("git",action=action,**kwargs)

    def local(self,*args):
        return source.line(self.root,*args)

    def commit(self,*paths):
        ticket=self.do("review",paths=list(paths))["ticket"]
        self.do("commit",paths=list(paths),ticket=ticket,message="Selected")

    def test_selective_and_partial(self):
        one = self.root/"a [x].md"
        two = self.root/"중국어 文.txt"
        one.write_text("first")
        two.write_text("second")
        self.local("add","--",two.name)
        self.commit(one.name)
        self.assertEqual(self.local("ls-tree","--name-only","HEAD"),one.name)
        self.assertEqual(self.local("show",":"+two.name),"second")
        two.write_text("unstaged change")
        with self.assertRaisesRegex(ValueError,"partially staged"):
            self.commit(two.name)
        one.write_text("later")
        self.commit(one.name)
        self.assertEqual(self.local("show",":"+two.name),"second")
        self.assertEqual(two.read_text(),"unstaged change")
        one.unlink()
        self.commit(one.name)
        self.assertEqual(self.local("ls-tree","--name-only","HEAD"),"")
        self.assertEqual(self.do("summary")["count"],1)

    def test_secret_warning_and_stale_review(self):
        f = self.root/".env.private"
        f.write_text("fake")
        review = self.do("review",paths=[f.name])
        self.assertIn("credentials",review["items"][0]["warning"])
        f.write_text("changed")
        with self.assertRaisesRegex(ValueError,"changed"):
            self.do("commit",paths=[f.name],message="test",ticket=review["ticket"])
        self.assertFalse(source.head(self.root))
        self.assertFalse((self.root/".git/index.lock").exists())

    def test_bad_remote(self):
        signed_url = "https://{authority}/repo".format(authority="user:example@host")
        for invalid in ["file:///etc", "-t", "http://github.com/a/b", signed_url, "ext::sh"]:
            with self.assertRaises(ValueError):
                self.do("remote",url=invalid)

    def test_branch_and_tag_share_name(self):
        (self.root/"draft.md").write_text("example")
        self.commit("draft.md")
        self.local("tag","main")
        self.assertEqual(self.do("status")["branches"],["main"])
        self.assertEqual(self.do("summary")["branch"],"main")
        self.do("branch",branch="draft")
        self.assertEqual(self.do("switch",branch="main")["branch"],"main")
        self.local("switch","--detach","HEAD")
        self.assertEqual(self.do("summary")["branch"],"")

    def test_staged_delete_and_failed_commit(self):
        (self.root/"remove.md").write_text("old")
        self.commit("remove.md")
        (self.root/"keep.md").write_text("keep")
        self.local("add","keep.md")
        self.local("rm","remove.md")
        self.commit("remove.md")
        self.assertEqual(self.local("show",":keep.md"),"keep")
        (self.root/"note.md").write_text("new")
        hook = self.root/".git/hooks/pre-commit"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o700)
        before = (self.root/".git/index").read_bytes()
        old = source.head(self.root)
        with self.assertRaises(ValueError):
            self.commit("note.md")
        self.assertEqual((self.root/".git/index").read_bytes(),before)
        self.assertFalse((self.root/".git/index.lock").exists())
        self.assertEqual(source.head(self.root),old)

    def test_recreated_staged_deletion(self):
        file = self.root/"repeat.md"
        file.write_text("old")
        self.commit(file.name)
        self.local("rm",file.name)
        file.write_text("replacement")
        rows = self.do("status")["changes"]
        self.assertEqual(len(rows),1)
        self.assertEqual(self.do("summary")["count"],1)
        self.assertIn("partially staged",rows[0]["blocked"])
        with self.assertRaisesRegex(ValueError,"partially staged"):
            self.commit(file.name)
        self.assertEqual(self.local("diff","--cached","--name-status"),"D\trepeat.md")
        self.assertEqual(file.read_text(),"replacement")

    def test_commit_review_binds_branch_and_mode(self):
        file = self.root/"run.sh"
        file.write_text("#!/bin/sh\n")
        self.commit(file.name)
        file.write_text("#!/bin/sh\nexit 0\n")
        ticket = self.do("review",paths=[file.name])["ticket"]
        self.do("branch",branch="next")
        with self.assertRaisesRegex(ValueError,"changed"):
            self.do("commit",paths=[file.name],message="review",ticket=ticket)
        ticket = self.do("review",paths=[file.name])["ticket"]
        file.chmod(0o755)
        with self.assertRaisesRegex(ValueError,"changed"):
            self.do("commit",paths=[file.name],message="review",ticket=ticket)

    def test_private_folders_and_large_files(self):
        structure = layout.builtin()
        (self.root/".gitignore").write_text("# Keep user content\n")
        preview = self.call("preview",layout=structure)
        self.call("apply",layout=structure,expected=preview["changes"])
        self.call("project",name="A",action="new")
        f = self.root/"projects/A/data/sample.dat"
        with f.open("wb") as out:
            out.truncate(11000000)
        item = self.do("review",paths=["projects/A/data/sample.dat"])["items"][0]
        self.assertIn("Private research",item["warning"])
        self.assertIn("Large file",item["warning"])
        self.assertEqual((self.root/".gitignore").read_text(),"# Keep user content\n")

    def test_mock_private_creation(self):
        path = self.temp/"gh"
        path.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > actions.txt\n')
        path.chmod(0o700)
        store.configure(ghEnabled=True,ghPath=str(path))
        self.do("github",name="my-project")
        arguments = (self.root/"actions.txt").read_text().splitlines()
        self.assertIn("--private",arguments)
        self.assertNotIn("--push",arguments)

    def test_local_transport(self):
        remote = self.temp/"remote.git"
        # Only the fixture permits file transport and maps a placeholder URL to
        # this one local bare repository. Production never allows local transport.
        url = "https://example.invalid/team/sample.git"
        original = source.environment()
        original.update(GIT_ALLOW_PROTOCOL="file",GIT_CONFIG_COUNT="1",
                        GIT_CONFIG_KEY_0="url."+remote.as_uri()+".insteadOf",GIT_CONFIG_VALUE_0=url)
        source.git(self.temp,"init","--bare","-b","main",str(remote))
        (self.root/"file").write_text("start")
        self.commit("file")
        self.local("tag","main")
        self.do("remote",url=url)
        with patch.object(source,"environment",return_value=original),patch.object(source,"origin",return_value=url):
            outgoing=self.do("outgoing")
            self.assertEqual(len(outgoing["commits"]),1)
            self.assertEqual(outgoing["branch"],"main")
            self.do("push",ticket=outgoing["ticket"])
            self.assertEqual(self.do("outgoing")["commits"],[])
            clone = self.temp/"clone"
            source.clone(clone,url)
            self.assertEqual((clone/"file").read_text(),"start")
            (clone/"file").write_text("other user")
            source.git(clone,"commit","-am","other",extra={"GIT_AUTHOR_NAME":"Tester","GIT_COMMITTER_NAME":"Tester",
                       "GIT_AUTHOR_EMAIL":"test@example.org","GIT_COMMITTER_EMAIL":"test@example.org"})
            source.git(clone,"push","origin","main")
            self.do("pull")
            self.assertEqual((self.root/"file").read_text(),"other user")
            self.do("branch",branch="feature")
            self.do("switch",branch="main")
            self.assertEqual(self.do("status")["branch"],"main")
            (self.root/"file").write_text("local")
            self.commit("file")
            ticket = self.do("outgoing")["ticket"]
            (self.root/"file").write_text("more")
            self.commit("file")
            with self.assertRaisesRegex(ValueError,"changed"):
                self.do("push",ticket=ticket)
            self.assertEqual(len(self.do("outgoing")["commits"]),2)
            (clone/"file").write_text("divergent remote")
            source.git(clone,"commit","-am","new remote",extra={"GIT_AUTHOR_NAME":"Tester","GIT_COMMITTER_NAME":"Tester",
                       "GIT_AUTHOR_EMAIL":"test@example.org","GIT_COMMITTER_EMAIL":"test@example.org"})
            source.git(clone,"push","origin","main")
            with self.assertRaisesRegex(ValueError,"divergence"):
                self.do("outgoing")
            with self.assertRaises(ValueError):
                self.do("pull")
            self.assertEqual((self.root/"file").read_text(),"more")


if __name__ == "__main__":
    unittest.main()
