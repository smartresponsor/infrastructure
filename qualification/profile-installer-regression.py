#!/usr/bin/python3
"""Offline qualification of fresh-only plan, fail-closed host mutation and doctor behavior."""
import copy
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=ROOT/"provision/profile-installer.py"
api=runpy.run_path(str(SCRIPT))
g=api["install"].__globals__

def manifest(user="servicea", owner=1234, uid=901, gid=1212,
             workspace="/srv/lab-a/work", deploy="/opt/lab-a/console", node="/opt/node22/bin/node"):
    return {"schemaVersion":1,"profiles":["console-core"],"console":{
        "sourceRoot":"/home/owner/source", "sourceCommit":"1"*40, "runtimeManifestSha256":"2"*64,
        "nodePath":node,"serviceUser":user,"serviceGroup":user,
        "site":{"schemaVersion":1,"platform":"linux","profile":"headless","ownerUid":owner,
                "serviceUid":uid,"sharedGid":gid,"workspaceRoot":workspace,"deploymentRoot":deploy,
                "stateRoot":"/var/lib/console-mcp"},
        "oauth":{"publicOrigin":"https://mcp.example.invalid","issuer":"https://login.example.invalid","audience":"https://mcp.example.invalid"}}}

class Profiles(unittest.TestCase):
    def test_two_sites_headless_plan(self):
        cases=[manifest(),manifest("serviceb",2240,910,4001,"/srv/test-b","/opt/releases/test-b","/usr/local/node/bin/node")]
        for m in cases:
            p=api["plan"](api["validate"](m))
            self.assertFalse(p["writesHost"])
            self.assertFalse(p["startsServices"])
            self.assertFalse(p["publicIngress"])
            self.assertEqual(set(p["coreFiles"]),{"console-mcp.service","console-mcp.env","site.json"})
            unit=p["coreFiles"]["console-mcp.service"];env=p["coreFiles"]["console-mcp.env"]
            c=m["console"];s=c["site"]
            self.assertIn("User="+c["serviceUser"]+"\n",unit)
            self.assertIn("ExecStart="+c["nodePath"]+" --enable-source-maps "+s["deploymentRoot"]+"/dist/index.js",unit)
            self.assertIn("ReadWritePaths="+s["workspaceRoot"]+" /var/lib/console-mcp",unit)
            self.assertIn("ProtectSystem=strict",unit)
            self.assertIn("NoNewPrivileges=true",unit)
            self.assertIn("CapabilityBoundingSet=\n",unit)
            self.assertIn("EnvironmentFile=/etc/console-mcp/credentials.env",unit)
            self.assertNotIn("BEARER_TOKEN",env)
            self.assertNotIn("/home/alex",unit+env)
            self.assertEqual(json.loads(p["coreFiles"]["site.json"]),s)
            self.assertEqual([k for k,v in p["profiles"].items() if v["status"]=="PLANNED"],["console-core"])
            self.assertTrue(all(v["status"]=="NOT_SELECTED" for k,v in p["profiles"].items() if k!="console-core"))
            self.assertEqual([x["port"] for x in p["ports"]],[3333,3334,3335])

    def test_private_plan_no_legacy_ingress(self):
        m=manifest();del m["console"]["oauth"];m["console"]["privateTunnel"]={"scope":"read"}
        p=api["plan"](api["validate"](m))
        self.assertEqual(p["ports"],[{"port":3336,"bind":"127.0.0.1"}])
        self.assertEqual(p["ingress"],"PRIVATE_OPENAI_TUNNEL")
        unit=p["coreFiles"]["console-mcp.service"];env=p["coreFiles"]["console-mcp.env"]
        self.assertIn("LoadCredential=console-private-token:/etc/console-mcp/credentials.token",unit)
        self.assertNotIn("credentials.env",unit)
        self.assertIn("CONSOLE_MCP_PRIVATE_TUNNEL_SCOPE='read'",env)
        self.assertNotIn("CONSOLE_MCP_OAUTH",env)
        self.assertNotIn("TOKEN",env)
        self.assertFalse(p["publicIngress"])
        bad=copy.deepcopy(m);bad["console"]["oauth"]=manifest()["console"]["oauth"]
        with self.assertRaises(api["Refused"]):api["validate"](bad)
        bad=copy.deepcopy(m);bad["console"]["privateTunnel"]["scope"]="all"
        with self.assertRaises(api["Refused"]):api["validate"](bad)
        bad=copy.deepcopy(m);bad["console"]["privateTunnel"]["token"]="not-admitted"
        with self.assertRaises(api["Refused"]):api["validate"](bad)

    def test_private_loop_consumer_plan(self):
        m=manifest();del m["console"]["oauth"];m["console"]["privateTunnel"]={"scope":"read-write","loopConsumerPort":3337}
        p=api["plan"](api["validate"](m))
        self.assertEqual([x["port"] for x in p["ports"]],[3336,3337])
        unit=p["coreFiles"]["console-mcp.service"];env=p["coreFiles"]["console-mcp.env"]
        self.assertIn("LoadCredential=console-loop-token:/etc/console-mcp/credentials.loop-token",unit)
        self.assertIn("CONSOLE_MCP_LOOP_CONSUMER_PORT='3337'",env)
        self.assertIn("credentials.loop-token",api["selected_members"](m))
        for scope,port in (("read",3337),("read-write",3336),("read-write",3335)):
            bad=copy.deepcopy(m);bad["console"]["privateTunnel"]={"scope":scope,"loopConsumerPort":port}
            with self.assertRaises(api["Refused"]):api["validate"](bad)
        hot=runpy.run_path(str(ROOT/"provision/profile-hotfix-private-loop.py"))
        old=copy.deepcopy(m);del old["console"]["privateTunnel"]["loopConsumerPort"]
        m["console"]["sourceCommit"]="9"*40;m["console"]["runtimeManifestSha256"]="8"*64
        hot["validate_update"](old,m)
        bad=copy.deepcopy(m);bad["console"]["site"]["workspaceRoot"]="/srv/other"
        with self.assertRaises(ValueError):hot["validate_update"](old,bad)
        self.assertEqual(api["credential_names"](m),("credentials.token","credentials.loop-token"))

    def test_private_doctor(self):
        m=manifest();del m["console"]["oauth"];m["console"]["privateTunnel"]={"scope":"read"}
        tok="a"*64
        bound={3336:[("127.0.0.1:3336","users:((node,pid=77,fd=3))")]}
        def req(port,path,body=None,token=None,protocol=None):
            self.assertEqual(port,3336);self.assertEqual(path,"/mcp")
            if token!=tok:return 401,None
            if body["method"]=="initialize":return 200,{"id":1,"result":{"protocolVersion":"2024-11-05"}}
            if body["method"]=="notifications/initialized":return 202,None
            if body["method"]=="tools/list":return 200,{"id":2,"result":{"tools":[{"name":"read_.system.console.health","annotations":{"readOnlyHint":True}}]}}
            return 200,{"id":3,"result":{"structuredContent":{"ok":True}}}
        with patch.dict(g,{"read_journal":lambda pin:{"phase":"active"},"loaded_core":lambda:{"MainPID":"77","ActiveState":"active","FragmentPath":"/etc/systemd/system/console-mcp.service"},
                           "listeners":lambda:bound,"process_identity":lambda *a:None,"read_bounded":lambda *a,**k:(tok+"\n").encode(),"request":req}):
            r=api["doctor"](m,"pin")
            self.assertEqual(r["oauthAuthenticated"],"NOT_SELECTED")
            self.assertEqual(r["bearerAuthenticated"],[3336])
            self.assertEqual(r["privateCatalogCount"],1)
            self.assertNotIn(tok,json.dumps(r))
            bound[3334]=[("127.0.0.1:3334","users:((node,pid=77,fd=3))")]
            with self.assertRaises(api["Refused"]):api["doctor"](m,"pin")

    def test_selection_and_explicit_gates(self):
        m=manifest();m["profiles"]=["watchdog"]
        with self.assertRaises(api["Refused"]):api["validate"](m)
        m=manifest();m["profiles"]=["console-core","watchdog"]
        p=api["plan"](api["validate"](m))
        self.assertEqual(p["profiles"]["watchdog"]["status"],"BLOCKED")
        with self.assertRaises(api["Refused"]):api["gate"](m)
        m={"schemaVersion":1,"profiles":["bootstrap-executor"]}
        p=api["plan"](api["validate"](m))
        self.assertEqual(p["profiles"]["bootstrap-executor"]["status"],"BLOCKED")
        self.assertNotIn("coreFiles",p)
        with self.assertRaises(api["Refused"]):api["gate"](m)
        m=manifest();m["profiles"]=["console-core","browser-worker"]
        with self.assertRaises(api["Refused"]):api["validate"](m)
        m["console"]["site"].update(profile="desktop",desktop={"username":"bob","profileRoot":"/home/bob/edge","nodeExecutable":"/usr/bin/node"})
        self.assertEqual(api["plan"](api["validate"](m))["profiles"]["browser-worker"]["status"],"BLOCKED")

    def test_fail_closed_config(self):
        edits=[
            ("nodePath","/tmp/node name"),
            ("nodePath","/tmp/../node"),
            ("sourceCommit","abc"),
            ("runtimeManifestSha256","bad"),
            ("serviceUser","root"),
            ("serviceGroup","lxd"),
        ]
        for key,value in edits:
            m=manifest();m["console"][key]=value
            with self.subTest(key=key,value=value),self.assertRaises(api["Refused"]):api["validate"](m)
        for key,value in [("ownerUid",901),("sharedGid",0),("workspaceRoot","/opt/lab-a/console/evil"),
                          ("workspaceRoot","/"),("deploymentRoot","/etc/console-mcp/runtime"),("uploadRoot","/etc")]:
            m=manifest();m["console"]["site"][key]=value
            with self.subTest(key=key,value=value),self.assertRaises(api["Refused"]):api["validate"](m)
        for key,value in [("issuer","http://login.example.invalid"),("issuer","https://login.example.invalid/\nBAD=1"),
                          ("audience","https://other.example.invalid"),("issuer","https://a:b@login.example.invalid")]:
            m=manifest();m["console"]["oauth"][key]=value
            with self.subTest(key=key,value=value),self.assertRaises(api["Refused"]):api["validate"](m)
        m=manifest();m["console"]["site"]["secret"]="not admitted"
        with self.assertRaises(api["Refused"]):api["validate"](m)
        with self.assertRaises(api["Refused"]):api["decode"](b'{"schemaVersion":1,"schemaVersion":2}')
        m=manifest();m["console"]["site"]["stateRoot"]="/var/lib/other-state"
        api["validate"](m)
        with self.assertRaises(api["Refused"]):api["gate"](m)

    def test_command_phase_separation(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"profile.json";f.write_text(json.dumps(manifest()))
            before=f.read_bytes()
            plan=subprocess.run([sys.executable,"-I","-B",str(SCRIPT),"plan","--manifest",str(f)],capture_output=True,text=True)
            self.assertEqual(plan.returncode,0,plan.stderr)
            self.assertEqual(json.loads(plan.stdout)["profiles"]["console-core"]["status"],"PLANNED")
            self.assertEqual(f.read_bytes(),before)
            self.assertEqual([x.name for x in Path(d).iterdir()],["profile.json"])
            if os.geteuid()!=0:
                for action in ("install","activate","doctor","rollback"):
                    refused=subprocess.run([sys.executable,"-I","-B",str(SCRIPT),action,"--manifest",str(f)],capture_output=True,text=True)
                    self.assertNotEqual(refused.returncode,0)
                    self.assertIn("ROOT_ISOLATED_PYTHON_ADMIN_REQUIRED",refused.stderr)
            legacy=subprocess.run(["bash",str(ROOT/"provision/install-systemd.sh")],capture_output=True,text=True,
                env={**os.environ,"CONSOLE_MCP_SOURCE_ROOT":"/tmp","CONSOLE_MCP_WORKSPACE_ROOT":"/srv","CONSOLE_MCP_ROOT":"/opt"})
            self.assertNotEqual(legacy.returncode,0);self.assertIn("Legacy coupled native installation is retired",legacy.stderr)

    def test_doctor_requires_exact_loopback_pid_and_auth(self):
        m=manifest();j={"phase":"active"}
        mockconfig=Path("/etc/console-mcp/credentials.env")
        token="c"*64
        calls=[]
        def req(port,path,body=None,token=None,protocol=None):
            calls.append((port,path,bool(token)))
            if path.startswith("/.well-known"):
                return 200,{"resource":m["console"]["oauth"]["publicOrigin"],
                            "authorization_servers":[m["console"]["oauth"]["issuer"]+"/"]}
            if not token:return 401,None
            if body.get("method")=="initialize":return 200,{"id":1,"result":{"protocolVersion":"2024-11-05"}}
            if body.get("method")=="notifications/initialized":
                self.assertEqual(protocol,"2024-11-05");return 202,None
            return 200,{"id":2,"result":{"tools":[{"name":"read.health"}]}}
        bound={p:[("127.0.0.1:"+str(p),"users:((node,pid=77,fd=3))")] for p in api["LEGACY_PORTS"]}
        with patch.dict(g,{"read_journal":lambda pin:j,"loaded_core":lambda:{"MainPID":"77","ActiveState":"active",
                         "FragmentPath":"/etc/systemd/system/console-mcp.service"},
                         "listeners":lambda:bound,"process_identity":lambda pid,c:None,"read_bounded":lambda *a,**kw:("CONSOLE_MCP_BEARER_TOKEN="+token+"\n").encode(),
                         "request":req}):
            result=api["doctor"](m,"x")
            self.assertEqual(result["status"],"LOCAL_CORE_READY")
            self.assertEqual(result["oauthAuthenticated"],"OPERATOR_TOKEN_QUALIFICATION_PENDING")
            self.assertEqual(result["optional"]["watchdog"],"NOT_SELECTED")
            self.assertNotIn(token,json.dumps(result))
            self.assertEqual(calls,[(3333,"/mcp",False),(3334,"/mcp",False),(3335,"/mcp",False),
                                   (3334,"/mcp",True),(3334,"/mcp",True),(3334,"/mcp",True),
                                   (3335,"/mcp",True),(3335,"/mcp",True),(3335,"/mcp",True),(3333,"/.well-known/oauth-protected-resource",False)])
            bound[3334]=[("0.0.0.0:3334","users:((node,pid=77,fd=3))")]
            with self.assertRaises(api["Refused"]):api["doctor"](m,"x")
            bound[3334]=[("127.0.0.1:3334","users:((node,pid=76,fd=3))")]
            with self.assertRaises(api["Refused"]):api["doctor"](m,"x")
            bound[3334]=[("127.0.0.1:3334","users:((node,pid=77,fd=3))")]
            with patch.dict(g,{"request":lambda *a,**kw:(200,{"id":1})}):
                with self.assertRaises(api["Refused"]):api["doctor"](m,"x")

    def test_fresh_transaction_fixture_no_unselected_mutation(self):
        for profile in ("legacy","private","loop"):
            with self.subTest(profile=profile):self._transaction_fixture(profile)

    def _transaction_fixture(self,profile):
        private=profile!="legacy"
        # Isolated filesystem and mocked host privileges/systemd; no root/systemctl on this machine.
        with tempfile.TemporaryDirectory(prefix="profile-transaction-") as tmp:
            root=Path(tmp);config=root/"config";system=root/"units";system.mkdir();state=root/"state"
            m=manifest();m["console"]["site"]["stateRoot"]=str(state)
            cred="credentials.token" if private else "credentials.env"
            if private:del m["console"]["oauth"];m["console"]["privateTunnel"]={"scope":"read-write" if profile=="loop" else "read"}
            if profile=="loop":m["console"]["privateTunnel"]["loopConsumerPort"]=3337
            pin="8"*64;calls=[]
            def run(args,**kwargs):
                calls.append(args)
                if "is-enabled" in args:return "disabled",1
                if "is-active" in args:return "inactive",3
                return "",0
            global_mock={"CONFIG":config,"SYSTEM":system,"JOURNAL":config/"profile-install.json",
                         "LEGACY_CONTROLLER":root/"legacy-not-selected","gate":lambda m:None,
                         "fresh_authority":lambda:None,"verify_release":lambda c:None,"node_check":lambda *a,**k:None,
                         "identity":lambda c:(os.geteuid(),os.getegid()),
                         "protected_chain":lambda p,**kw:Path(p).lstat(),
                         "verify_unit_syntax":lambda raw:None,
                         "state_dirs":lambda s,uid,gid:state.mkdir(),
                         "listeners":lambda *a:{},
                         "loaded_core":lambda:{"ActiveState":"inactive"},
                         "doctor":lambda m,pin:{"status":"LOCAL_CORE_READY"},
                         "run":run}
            with patch.dict(g,global_mock):
                self.assertEqual(api["install"](m,pin)["status"],"INSTALLED_NOT_STARTED_NOT_ENABLED")
                self.assertEqual([p.name for p in system.iterdir()],["console-mcp.service"])
                self.assertEqual(calls,[["/usr/bin/systemctl","daemon-reload"]])
                self.assertEqual((config/cred).stat().st_mode&0o777,0o600)
                before=(config/cred).read_bytes()
                if profile=="loop":
                    self.assertNotEqual((config/"credentials.loop-token").read_bytes(),before)
                    self.assertEqual((config/"credentials.loop-token").stat().st_mode&0o777,0o600)
                if private:
                    self.assertRegex(before,rb"^[0-9a-f]{64}\n$")
                    self.assertNotIn(before.strip(),(config/"console-mcp.env").read_bytes())
                self.assertEqual(api["install"](m,pin)["status"],"ALREADY_INSTALLED")
                self.assertEqual((config/cred).read_bytes(),before)
                self.assertEqual(api["activate"](m,pin)["status"],"LOCAL_CORE_READY")
                self.assertIn(["/usr/bin/systemctl","start","console-mcp.service"],calls)
                self.assertEqual(api["rollback"](m,pin)["status"],"ROLLED_BACK_OWN_PROFILE")
                self.assertIn(["/usr/bin/systemctl","stop","console-mcp.service"],calls)
                self.assertFalse(config.exists());self.assertTrue(state.exists())
                self.assertEqual(api["rollback"](m,pin)["status"],"NO_PROFILE_INSTALLED_NO_MUTATION")
                self.assertFalse(any("enable" in cmd or any(x.startswith(("native-bootstrap","console-mcp-browser","console-mcp-watchdog")) for x in cmd) for cmd in calls))

    def test_unit_syntax(self):
        binary=shutil.which("systemd-analyze")
        if not binary:self.skipTest("systemd-analyze unavailable")
        node=shutil.which("node")
        if not node:self.skipTest("node unavailable")
        with tempfile.TemporaryDirectory(prefix="mcpp39-") as d:
            p=Path(d);droot=p/"runtime";droot.mkdir();(droot/"dist").mkdir();(droot/"dist/index.js").write_text("")
            w=p/"workspace";w.mkdir()
            m=manifest(user="nobody",owner=1,uid=65534,gid=65534,workspace=str(w),deploy=str(droot),node=str(Path(node).resolve()))
            unit=p/"console-mcp.service"
            for private in (False,True):
                if private:del m["console"]["oauth"];m["console"]["privateTunnel"]={"scope":"read"}
                unit.write_bytes(api["render_core"](api["validate"](m))[unit.name])
                check=subprocess.run([binary,"verify",str(unit)],capture_output=True,text=True,timeout=20)
                self.assertEqual(check.returncode,0,check.stderr)

if __name__=="__main__":
    unittest.main(verbosity=2)

