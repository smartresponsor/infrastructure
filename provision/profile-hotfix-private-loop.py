#!/usr/bin/python3
"""Owner-invoked direct private Console hotfix: add only the scoped Loop consumer.
Preserve existing core identity, site, external credential, boot links and old bytes.
"""
import argparse, copy, fcntl, json, os, pathlib, re, runpy, secrets, stat, sys, time, urllib.request
P=pathlib.Path
api=runpy.run_path(str(P(__file__).resolve().with_name("profile-installer.py")))
require=api["require"];digest=api["digest"];read=api["read_bounded"];encode=api["encode"]
protected=api["protected_chain"];run=api["run"];write_new=api["write_new"]
CONFIG=api["CONFIG"];SYSTEM=api["SYSTEM"];JOURNAL=api["JOURNAL"]

def validate_update(old,new):
    api["validate"](old);api["validate"](new);api["gate"](old);api["gate"](new)
    a,b=copy.deepcopy(old["console"]),copy.deepcopy(new["console"])
    require(a.get("privateTunnel")=={"scope":"read-write"} and
            b.get("privateTunnel",{}).get("scope")=="read-write" and api["loop_consumer_port"](new),
            "PRIVATE_LOOP_HOTFIX_SCOPE_REQUIRED")
    for c in (a,b):
        for k in ("sourceRoot","sourceCommit","runtimeManifestSha256","privateTunnel"):c.pop(k)
    require(a==b and old["profiles"]==new["profiles"] and old["console"]["sourceCommit"]!=new["console"]["sourceCommit"],
            "HOTFIX_SITE_OR_IDENTITY_CHANGED")
    require(old["console"]["runtimeManifestSha256"]!=new["console"]["runtimeManifestSha256"],"HOTFIX_RELEASE_PIN_UNCHANGED")
def atomic(path,raw,mode):
    tmp=path.with_name(".loop-hotfix-"+secrets.token_hex(12))
    write_new(tmp,raw,mode);os.replace(tmp,path);api["sync"](path.parent)
def tunnel_ready(port):
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({}),api["NoRedirect"]()).open("http://127.0.0.1:"+str(port)+"/readyz",timeout=2) as r:
            return r.status==200
    except Exception:return False
def start_and_check(m,pin,tunnel,health):
    run(["/usr/bin/systemctl","start","console-mcp.service"],timeout=45)
    for _ in range(15):
        try:
            receipt=api["doctor"](m,pin)
            break
        except (ValueError,OSError,TimeoutError):time.sleep(1)
    else:raise ValueError("HOTFIX_CORE_DOCTOR_FAILED")
    run(["/usr/bin/systemctl","start",tunnel],timeout=45)
    for _ in range(30):
        if tunnel_ready(health):return receipt
        time.sleep(2)
    raise ValueError("HOTFIX_EXISTING_TUNNEL_NOT_READY")
def switch(old,oldraw,new,newraw,stage,tunnel,health):
    validate_update(old,new)
    require(re.fullmatch(r"console-[a-z0-9-]+-tunnel\.service",tunnel) and 1024<=health<=65535,"TUNNEL_IDENTITY_INVALID")
    op,np=digest(oldraw),digest(newraw)
    current=api["read_journal"](op)
    require(current["phase"]=="active" and current["started"] is True,"HOTFIX_CORE_NOT_ACTIVE")
    root=P(old["console"]["site"]["deploymentRoot"])
    require(stage.parent==root.parent and stage!=root and stage.name.startswith(".console-loop-candidate-"),"HOTFIX_STAGE_PATH_INVALID")
    protected(stage,directory=True);api["verify_release"](old["console"])
    staged=copy.deepcopy(new["console"]);staged["site"]["deploymentRoot"]=str(stage)
    api["verify_release"](staged)
    api["identity"](old["console"])
    api["doctor"](old,op)
    # The owner-approved local hotfix never changes other units or global release authority.
    state,_=run(["/usr/bin/systemctl","show",tunnel,"-p","ActiveState","-p","BindsTo","-p","PartOf","-p","FragmentPath"])
    fields=dict(line.split("=",1) for line in state.splitlines() if "=" in line)
    require(fields.get("ActiveState")=="active" and "console-mcp.service" in fields.get("BindsTo","").split()
            and "console-mcp.service" in fields.get("PartOf","").split()
            and fields.get("FragmentPath")==str(SYSTEM/tunnel) and tunnel_ready(health),"EXISTING_PRIVATE_TUNNEL_UNVERIFIED")
    token=read(CONFIG/"credentials.token",trusted=True,private=True).decode().strip()
    protocol,_=api["rpc_list"](api["PRIVATE_PORT"],token)
    _,h=api["request"](api["PRIVATE_PORT"],"/mcp",{"jsonrpc":"2.0","id":9,"method":"tools/call",
        "params":{"name":"read_.system.console.health","arguments":{}}},token,protocol)
    ingress=h["result"]["structuredContent"]["ingress"]
    require(ingress["state"]=="open" and ingress["activeHandlers"]==0,"ACTIVE_CONSOLE_WORK_RETRY_LATER")
    require(set(api["listeners_for"](new))==set(api["profile_ports"](old)),"HOTFIX_PORT_CONFLICT")
    content=api["render_core"](new);content["credentials.token"]=(token+"\n").encode()
    content["credentials.loop-token"]=(secrets.token_hex(32)+"\n").encode()
    require(set(content)==api["selected_members"](new),"HOTFIX_MEMBER_SET")
    api["verify_unit_syntax"](content["console-mcp.service"])
    backup=root.parent/(".console-loop-hotfix-backup-"+secrets.token_hex(8))
    backup.mkdir(mode=0o700);backup.chmod(0o700)
    prior={k:read(api["owned_path"](k),trusted=True,private=k.startswith("credentials.")) for k in current["files"]}
    for k,v in prior.items():write_new(backup/k,v,0o600)
    journal_bytes=read(JOURNAL,trusted=True,private=True)
    write_new(backup/"profile-install.json",journal_bytes,0o600)
    write_new(backup/"old-manifest.json",oldraw,0o600);write_new(backup/"new-manifest.json",newraw,0o600)
    write_new(backup/"phase",b"STAGED\n",0o600)
    updated=False;stopped=False
    try:
        stopped=True;run(["/usr/bin/systemctl","stop","console-mcp.service"],timeout=45)
        require(not api["listeners_for"](new),"OLD_CONSOLE_LISTENERS_REMAIN")
        require(not tunnel_ready(health),"OLD_TUNNEL_STILL_READY")
        root.rename(backup/"runtime");stage.rename(root);updated=True
        api["sync"](root.parent)
        for k,raw in content.items():
            atomic(api["owned_path"](k),raw,0o600 if k.startswith("credentials.") else 0o644)
        journal={"schemaVersion":1,"manifestPin":np,"phase":"activating","started":True,
                 "files":{k:digest(v) for k,v in content.items()}}
        api["save_journal"](journal)
        atomic(backup/"phase",b"SWITCHED\n",0o600)
        run(["/usr/bin/systemctl","daemon-reload"])
        result=start_and_check(new,np,tunnel,health)
        journal["phase"]="active";api["save_journal"](journal)
        atomic(backup/"phase",b"COMMITTED\n",0o600)
        return {"status":"DIRECT_PRIVATE_HOTFIX_READY","backup":str(backup),"qualification":result}
    except Exception:
        if stopped:
            run(["/usr/bin/systemctl","stop","console-mcp.service"],timeout=45,accepted=(0,1,5))
            if (backup/"runtime").exists():
                if root.exists():root.rename(backup/"failed-runtime")
                (backup/"runtime").rename(root)
            for k,raw in prior.items():atomic(api["owned_path"](k),raw,0o600 if k.startswith("credentials.") else 0o644)
            newsecret=api["owned_path"]("credentials.loop-token")
            if newsecret.exists():
                require(digest(read(newsecret,trusted=True,private=True))==digest(content["credentials.loop-token"]),"ROLLBACK_CREDENTIAL_DRIFT")
                newsecret.unlink()
            atomic(JOURNAL,journal_bytes,0o600);run(["/usr/bin/systemctl","daemon-reload"])
            start_and_check(old,op,tunnel,health)
            atomic(backup/"phase",b"ROLLED_BACK\n",0o600)
        raise
def main():
    p=argparse.ArgumentParser();p.add_argument("--old",required=True);p.add_argument("--new",required=True);p.add_argument("--stage",required=True);p.add_argument("--tunnel-unit",required=True);p.add_argument("--tunnel-health-port",required=True,type=int);a=p.parse_args()
    require(os.geteuid()==os.getuid()==0 and sys.flags.isolated,"ROOT_ISOLATED_OPERATOR_REQUIRED")
    protected(P(__file__).resolve());protected(P(__file__).resolve().with_name("profile-installer.py"));protected(api["BASE"]/"service/console-mcp.service")
    oldraw=read(P(a.old),trusted=True,private=True);newraw=read(P(a.new),trusted=True,private=True)
    lock=api["LOCK"];protected(lock.parent,directory=True)
    fd=os.open(lock,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        api["protected"](lock,private=True);fcntl.flock(fd,fcntl.LOCK_EX)
        result=switch(api["decode"](oldraw),oldraw,api["decode"](newraw),newraw,P(a.stage),a.tunnel_unit,a.tunnel_health_port)
    finally:os.close(fd)
    print(json.dumps(result,sort_keys=True,indent=2))
if __name__=="__main__":
    try:main()
    except Exception as e:print("DIRECT_PRIVATE_HOTFIX_FAILED:"+ (str(e) if type(e).__name__ in ("Refused","ValueError") else type(e).__name__),file=sys.stderr);raise SystemExit(1)
