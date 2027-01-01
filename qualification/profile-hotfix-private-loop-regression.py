#!/usr/bin/python3
import copy, tempfile, pathlib, runpy, unittest, json
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1]
h=runpy.run_path(str(ROOT/"provision/profile-hotfix-private-loop.py"))
g=h["switch"].__globals__;api=h["api"];P=pathlib.Path
def fixture(root,fail):
    config=root/"config";system=root/"units";config.mkdir();system.mkdir()
    runtime=root/"console";runtime.mkdir();(runtime/"witness").write_text("old")
    stage=root/".console-loop-candidate-fixture";stage.mkdir();(stage/"witness").write_text("new")
    journal=config/"profile-install.json"
    site={"schemaVersion":1,"platform":"linux","profile":"headless","workspaceRoot":"/srv/work","deploymentRoot":str(runtime),"stateRoot":"/var/lib/console-mcp","ownerUid":1000,"sharedGid":1000,"serviceUid":999}
    old={"schemaVersion":1,"profiles":["console-core"],"console":{"site":site,"sourceRoot":"/home/owner/source","sourceCommit":"1"*40,"runtimeManifestSha256":"2"*64,"nodePath":"/usr/bin/node","serviceUser":"console-mcp","serviceGroup":"console-mcp","privateTunnel":{"scope":"read-write"}}}
    new=copy.deepcopy(old);new["console"].update(sourceCommit="3"*40,runtimeManifestSha256="4"*64,privateTunnel={"scope":"read-write","loopConsumerPort":3337})
    oldraw=api["encode"](old);newraw=api["encode"](new)
    content=api["render_core"](old);content["credentials.token"]=("a"*64+"\n").encode()
    owned=lambda k:(system if k.endswith(".service") else config)/k
    for k,v in content.items():owned(k).write_bytes(v);owned(k).chmod(0o600 if k.startswith("credentials.") else 0o644)
    j={"schemaVersion":1,"manifestPin":api["digest"](oldraw),"phase":"active","started":True,"files":{k:api["digest"](v) for k,v in content.items()}}
    journal.write_bytes(api["encode"](j));journal.chmod(0o600)
    tunnel="console-control-tunnel.service";running=[True];starts=[]
    def run(args,**kw):
        if "show" in args:return (f"ActiveState=active\nBindsTo=console-mcp.service\nPartOf=console-mcp.service\nFragmentPath={system/tunnel}",0)
        if "stop" in args:running[0]=False
        return "",0
    def start(m,pin,t,health):
        isnew=m==new;starts.append(isnew)
        if isnew and fail:raise ValueError("FIXTURE_FAILURE")
        running[0]=True
        return {"status":"LOCAL_CORE_READY"}
    am={"read_journal":lambda pin:j,"verify_release":lambda *a:None,"identity":lambda *a:None,"doctor":lambda *a:{},
        "rpc_list":lambda *a:("p",[]),"request":lambda *a:(200,{"result":{"structuredContent":{"ingress":{"state":"open","activeHandlers":0}}}}),
        "listeners_for":lambda m:{3336:[]} if running[0] else {},"verify_unit_syntax":lambda *a:None,
        "owned_path":owned,"save_journal":lambda j:journal.write_bytes(api["encode"](j))}
    gm={"CONFIG":config,"SYSTEM":system,"JOURNAL":journal,"protected":lambda *a,**k:None,"read":lambda p,**k:P(p).read_bytes(),"run":run,
        "tunnel_ready":lambda p:running[0],"start_and_check":start}
    return old,oldraw,new,newraw,stage,content,owned,journal,starts,runtime,am,gm
class Test(unittest.TestCase):
    def test_direct_and_rollback(self):
        for fail in (False,True):
            with self.subTest(fail=fail),tempfile.TemporaryDirectory() as d:
                vals=fixture(P(d),fail);old,oldraw,new,newraw,stage,content,owned,journal,starts,runtime,am,gm=vals
                with patch.dict(api,am),patch.dict(g,gm):
                    if fail:
                        with self.assertRaisesRegex(ValueError,"FIXTURE_FAILURE"):h["switch"](old,oldraw,new,newraw,stage,"console-control-tunnel.service",18770)
                        self.assertEqual(starts,[True,False]);self.assertEqual((runtime/"witness").read_text(),"old")
                        self.assertFalse(owned("credentials.loop-token").exists());self.assertEqual(json.loads(journal.read_text())["manifestPin"],api["digest"](oldraw))
                        for k,v in content.items():self.assertEqual(owned(k).read_bytes(),v)
                    else:
                        result=h["switch"](old,oldraw,new,newraw,stage,"console-control-tunnel.service",18770)
                        self.assertEqual(starts,[True]);self.assertEqual((runtime/"witness").read_text(),"new")
                        self.assertEqual(result["status"],"DIRECT_PRIVATE_HOTFIX_READY")
                        self.assertEqual(owned("credentials.token").read_bytes(),content["credentials.token"])
                        self.assertNotEqual(owned("credentials.loop-token").read_bytes(),content["credentials.token"])
                        self.assertEqual(json.loads(journal.read_text())["manifestPin"],api["digest"](newraw))
                self.assertEqual(len(list(P(d).glob(".console-loop-hotfix-backup-*"))),1)
if __name__=="__main__":unittest.main(verbosity=2)
