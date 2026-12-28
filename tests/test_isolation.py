"""Two real loopback servers and two local fake app-server conversations."""
import http.client
import json
import os
from pathlib import Path
import re
import select
import subprocess
import sys
import time
import unittest
import uuid

from test_public import BASE, Isolated, store
from test_viewer import FAKE


class Service:
    def __init__(self, workspace):
        self.process = subprocess.Popen([sys.executable,"-I","-B",BASE/"backend/server/viewer.py",workspace],
                                        stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        data = self.event()
        self.port = data["port"]
        self.cookie = data["key"]
        self.token = ""
        page = self.request("/__mdview/chats")[1].decode()
        self.token = re.search(r'"token": "([-_A-Za-z0-9]+)"',page)[1]

    def event(self):
        if not select.select([self.process.stdout],[],[],10)[0]:
            raise AssertionError("No server notification")
        return json.loads(self.process.stdout.readline())

    def request(self,path,obj=None,cookie=None,token=None,origin=None):
        headers = {"Cookie":"mdview_key="+(cookie or self.cookie),
                   "Origin":origin or f"http://127.0.0.1:{self.port}",
                   "X-Mdview-Token":token or self.token,"Content-Type":"application/json"}
        conn = http.client.HTTPConnection("127.0.0.1",self.port,timeout=8)
        try:
            conn.request("GET" if obj is None else "POST",path,
                         body=json.dumps(obj) if obj is not None else None,headers=headers)
            result = conn.getresponse()
            return result.status, result.read()
        finally:
            conn.close()

    def send(self,sid,**fields):
        return json.loads(self.request("/__mdview/chat/send",dict(sid=sid,**fields))[1])

    def load(self,sid):
        return json.loads(self.request("/__mdview/chat/load?sid="+sid)[1])

    def stop(self):
        if not self.process.stdin.closed:
            self.process.stdin.close()
            self.process.wait(timeout=10)
            self.process.stdout.close()
            self.process.stderr.close()


class IsolationTests(Isolated):
    def test_concurrent_windows_notifications_restart_and_trust(self):
        other = self.temp/"Other Space"
        other.mkdir()
        tool = self.temp/"codex"
        tool.write_text(FAKE.replace("#!/usr/bin/env python3","#!"+sys.executable))
        tool.chmod(0o700)
        os.environ["CODEX_HOME"] = str(self.temp/"Fake Home")
        store.configure(codexEnabled=True,codexPath=str(tool))
        wid2 = store.register(other)["id"]
        services = []
        for wid in (self.wid,wid2):
            store.trust(wid,True)
            service = Service(wid)
            self.addCleanup(service.stop)
            services.append(service)
        a,b = services
        self.assertNotEqual(a.port,b.port)
        self.assertEqual(a.request("/",cookie=b.cookie)[0],403)
        prefs = "/__mdview/preferences"
        pair = ["mdview-nav-width","340"]
        self.assertEqual(a.request(prefs,pair,token=b.token)[0],403)
        self.assertEqual(a.request(prefs,pair,origin="null")[0],403)
        self.assertEqual(a.request(prefs,pair)[0],200)
        self.assertFalse((store.data_for(wid2)/"preferences.json").exists())
        sid = "c0de0001-"+str(uuid.uuid4())[9:]
        try:
            names = ["First example","Second example"]
            for i,item in enumerate(services):
                self.assertTrue(item.send(sid,kind="user",mode="plan",model="test-b",text=names[i]+" plan-input")["ok"])
            for i,item in enumerate(services):
                alert = item.event()
                self.assertIn(names[i],alert["title"])
                self.assertNotIn(names[1-i],alert["title"])
                self.assertIn(sid,alert["chat"])
                card=item.load(sid)["items"][-1]
                self.assertEqual(card["tool"],"AskUserQuestion")
                if i == 0:
                    store.trust(self.wid,False)
                    self.assertFalse(item.send(sid,kind="perm",id=card["id"],behavior="answer",
                                               answers={"method":"HF","detail":"고정 밀도"})["ok"])
                    store.trust(self.wid,True)
                self.assertTrue(item.send(sid,kind="perm",id=card["id"],behavior="answer",
                                          answers={"method":"HF","detail":"고정 밀도"})["ok"])
            for i,item in enumerate(services):
                until = time.monotonic()+8
                while time.monotonic()<until:
                    history = item.load(sid)
                    if not history.get("live"):
                        break
                    time.sleep(.05)
                self.assertFalse(history["live"])
                self.assertFalse(history["items"][-1]["err"])
                self.assertIn(names[i],str(history))
                self.assertNotIn(names[1-i],str(history))
            homes = [store.data_for(wid)/"codex" for wid in (self.wid,wid2)]
            self.assertTrue(all(home.is_dir() for home in homes))
            self.assertFalse(homes[0].samefile(homes[1]))
            self.assertFalse((self.temp/"Fake Home"/"sessions").exists())
        finally:
            for item in services:
                if item.load(sid).get("live"):
                    item.send(sid,kind="shutdown")
        a.stop()
        restored = Service(self.wid)
        self.addCleanup(restored.stop)
        self.assertNotEqual(restored.cookie,a.cookie)
        self.assertEqual(restored.request("/",cookie=a.cookie)[0],403)
        self.assertIn(b'"mdview-nav-width": "340"',restored.request("/")[1])
        self.assertIn(names[0],str(restored.load(sid)))
        store.trust(self.wid,False)
        self.assertFalse(restored.send(sid,kind="user",mode="plan",text="blocked")["ok"])
        self.assertEqual(list(self.root.iterdir()),[])
        self.assertEqual(list(other.iterdir()),[])


if __name__ == "__main__":
    unittest.main()
