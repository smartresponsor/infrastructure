#!/usr/bin/env python3
"""Apply an explicit site recovery graph, without restarting running services."""
import argparse
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

SITE = Path("/etc/mcp-watchdog/site.json")
DEST = Path("/etc/systemd/system")
RECORD = Path("/etc/mcp-watchdog/recovery.json")
NAME = "95-mcp-lifecycle-recovery.conf"
UNIT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.@-]{0,127}\.service\Z")
BROKER = "console-mcp-release-broker.service"
PROPS = ("LoadState","UnitFileState","ActiveState","MainPID","Type","Restart","RestartUSec","StartLimitIntervalUSec","StartLimitBurst","Wants","After","PartOf","BindsTo","Requisite")

def need(ok, reason):
    if not ok:
        raise ValueError(reason)

def unique(pairs):
    result={}
    for k,v in pairs:
        need(k not in result,"DUPLICATE_JSON_KEY")
        result[k]=v
    return result

def read_json(path, root_owned=False):
    if root_owned:
        for parent in (path.parent,*path.parent.parents):
            st=parent.lstat()
            need(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022,"SITE_CUSTODY")
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        s=os.fstat(f.fileno())
        need(stat.S_ISREG(s.st_mode) and 0<s.st_size<=65536,"PROFILE_FILE")
        if root_owned:
            need(s.st_uid==0 and s.st_nlink==1 and not s.st_mode&0o022,"SITE_CUSTODY")
        content=f.read(65537)
    need(len(content)==s.st_size,"PROFILE_CHANGED")
    return json.loads(content,object_pairs_hook=unique)

def model(site, profile):
    need(type(site) is dict and set(site)=={"version","services"} and site["version"]==1,"SITE_SCHEMA")
    need(type(site["services"]) is list and 0<len(site["services"])<=64,"SITE_SERVICES")
    names=[]
    for row in site["services"]:
        need(type(row) is dict and set(row) in ({"unit"},{"unit","ready_port"}),"SITE_ROW")
        n=row["unit"]
        need(type(n) is str and UNIT.fullmatch(n) and n!=BROKER and n not in names,"SITE_UNIT")
        names.append(n)
    need(type(profile) is dict and set(profile)=={"version","edges"} and profile["version"]==1,"PROFILE_SCHEMA")
    need(type(profile["edges"]) is list and len(profile["edges"])<=len(names),"PROFILE_EDGES")
    children={n:[] for n in names}
    parents={}
    for edge in profile["edges"]:
        need(type(edge) is list and len(edge)==2 and all(type(n) is str and n in children for n in edge),"PROFILE_EDGE")
        parent,child=edge
        need(parent!=child and child not in parents,"PROFILE_PARENT")
        children[parent].append(child)
        parents[child]=parent
    for n in names:
        seen=set()
        while n in parents:
            need(n not in seen,"PROFILE_CYCLE")
            seen.add(n);n=parents[n]
    return names,parents,children

def ctl(*args):
    result=subprocess.run(["/usr/bin/systemctl",*args],capture_output=True,text=True,timeout=30)
    need(result.returncode==0,"SYSTEMCTL_FAILED")
    return result.stdout

def observe(unit):
    p=ctl("show","--no-pager",*["--property="+n for n in PROPS],unit)
    d=dict(s.split("=",1) for s in p.splitlines() if "=" in s)
    need(all(n in d for n in PROPS),"UNIT_OBSERVATION")
    return d

def render(n,parents,children,state):
    lines=["[Unit]","StartLimitIntervalSec=120s","StartLimitBurst=6"]
    if children[n]:
        lines+=["Wants="+" ".join(sorted(children[n]))]
    if n in parents:
        parent=parents[n]
        lines+=["After="+parent,"PartOf="+parent]
        # Preserve an existing BindsTo/Requisite relation. A newly related
        # child never grants implicit authority to start its prerequisite.
        if parent not in (state["BindsTo"].split()+state["Requisite"].split()):
            lines+=["Requisite="+parent]
    lines+=["","[Service]","Restart=on-failure","RestartSec=5s",""]
    return "\n".join(lines)

def baseline(names):
    result={}
    for n in names:
        v=observe(n)
        need(v["LoadState"]=="loaded" and v["UnitFileState"]=="enabled" and v["ActiveState"]=="active"
             and v["MainPID"].isdigit() and int(v["MainPID"])>0 and v["Type"] in ("simple","exec","notify","notify-reload","forking"),"REQUIRED_SERVICE_NOT_RUNNING:"+n)
        result[n]=v
    return result

def validate_existing(names,parents,state):
    # Do not accidentally contradict pre-existing service prerequisites.
    for n in names:
        known=set(state[n]["BindsTo"].split()+state[n]["Requisite"].split()+state[n]["PartOf"].split()) & set(names)
        need(not known or known=={parents.get(n)},"EXISTING_DEPENDENCY_DRIFT:"+n)

def after_verify(names,parents,children,before):
    current=baseline(names)
    for n in names:
        s=current[n]
        need(s["MainPID"]==before[n]["MainPID"],"UNEXPECTED_PID_DRIFT:"+n)
        need(s["Restart"]=="on-failure" and s["RestartUSec"]=="5s" and s["StartLimitIntervalUSec"]=="2min" and s["StartLimitBurst"]=="6","RESTART_POLICY_DRIFT:"+n)
        need(set(children[n])<=set(s["Wants"].split()),"WANTS_DRIFT:"+n)
        if n in parents:
            p=parents[n]
            need(p in s["After"].split() and p in s["PartOf"].split() and p in (s["BindsTo"].split()+s["Requisite"].split()),"PARENT_DRIFT:"+n)
    return current

def check_health():
    r=subprocess.run(["/usr/bin/python3","-I","-B","/opt/mcp-watchdog/site-watchdog.py","observe"],capture_output=True,text=True,timeout=45)
    need(r.returncode==0,"WATCHDOG_BASELINE_NOT_HEALTHY")
    report=json.loads(r.stdout)
    need(report["status"]=="HEALTHY","WATCHDOG_NOT_HEALTHY")
    return report["broker"]

def secured_dir(p):
    s=p.lstat()
    need(stat.S_ISDIR(s.st_mode) and s.st_uid==0 and not s.st_mode&0o022,"SYSTEMD_CUSTODY")

def create_file(path,content):
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o644)
    with os.fdopen(fd,"w") as f:
        os.fchmod(f.fileno(),0o644)
        f.write(content);f.flush();os.fsync(f.fileno())

def run(profile_path,apply):
    site=read_json(SITE,root_owned=True)
    profile=read_json(profile_path)
    names,parents,children=model(site,profile)
    before=baseline(names)
    validate_existing(names,parents,before)
    plans={n:render(n,parents,children,before[n]) for n in names}
    print(json.dumps({"status":"RECOVERY_PLAN","units":len(names),"edges":len(parents),"restart":"on-failure","broker_modified":False}))
    if not apply:
        return
    need(os.geteuid()==0,"ROOT_REQUIRED")
    before_broker=check_health()
    for p in (DEST,*DEST.parents,RECORD.parent):
        secured_dir(p)
    need(not RECORD.exists() and not RECORD.is_symlink(),"RECOVERY_ALREADY_INSTALLED")
    paths={n:DEST/(n+".d")/NAME for n in names}
    for path in paths.values():
        if path.parent.exists() or path.parent.is_symlink():
            secured_dir(path.parent)
        need(not path.exists() and not path.is_symlink(),"EXISTING_DROPIN")
    made_files=[]; made_dirs=[]
    try:
        for n,path in paths.items():
            if not path.parent.exists():
                path.parent.mkdir(mode=0o755);made_dirs.append(path.parent)
            secured_dir(path.parent)
            create_file(path,plans[n]);made_files.append(path)
        r=subprocess.run(["/usr/bin/systemd-analyze","verify",*names],capture_output=True,text=True,timeout=45)
        need(r.returncode==0,"SYSTEMD_VERIFY_FAILED")
        ctl("daemon-reload")
        after_verify(names,parents,children,before)
        after_broker=check_health()
        need(before_broker==after_broker,"BROKER_MODE_DRIFT")
        create_file(RECORD,json.dumps(profile,sort_keys=True)+"\n");made_files.append(RECORD)
        print(json.dumps({"status":"RECOVERY_POLICY_INSTALLED","units":len(names),"edges":len(parents),"pids_unchanged":True,"broker_modified":False}))
    except BaseException:
        # Roll back only drop-ins made by this invocation. No runtime restart.
        for p in reversed(made_files):p.unlink(missing_ok=True)
        for p in reversed(made_dirs):
            try:p.rmdir()
            except OSError:pass
        ctl("daemon-reload")
        print("RECOVERY_DROPINS_ROLLED_BACK",file=sys.stderr)
        raise

def main():
    p=argparse.ArgumentParser()
    p.add_argument("profile",type=Path)
    p.add_argument("--apply",action="store_true")
    a=p.parse_args()
    try:run(a.profile,a.apply)
    except (OSError,ValueError,subprocess.SubprocessError) as e:
        print(str(e) if isinstance(e,ValueError) else "RECOVERY_INSTALL_ERROR",file=sys.stderr)
        return 1
    return 0
if __name__=="__main__":raise SystemExit(main())
