#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
[[ $(id -u) == 0 && $# == 1 ]]
A=$1
BASE=/opt/console-mcp-deploy
CS=480a55d52d435bf943dd5a00fed67c2ca100477c
OLD_BS=a890f866787f4d7147fd3591dc902d4c05890dad
NEW_BS=6399fa7c4ae26ddc2167b1acf3b0f3c18caef5ad
R=$BASE/releases/$CS
OLD=$BASE/browsing-releases/$CS/$OLD_BS
NEW=$BASE/browsing-releases/$CS/$NEW_BS
[[ $(systemctl show console-mcp.service -p WorkingDirectory --value) == "$R" && -d "$OLD" && ! -L "$OLD" && ! -L "$NEW" ]]
C=/etc/console-mcp
FILES=("$C/console-mcp.env" "$C/visible-worker.env")
OWNER=$(python3 -c 'import json;print(json.load(open("/etc/console-browser-node/site.json"))["owner"])')
UIDN=$(id -u "$OWNER")
UR=(runuser -u "$OWNER" -- env XDG_RUNTIME_DIR="/run/user/$UIDN" DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$UIDN/bus")
EDGE=$("${UR[@]}" systemctl --user show console-browser-node-edge.service -p MainPID --value)
CORE=$(systemctl show console-mcp.service -p MainPID --value)
[[ $EDGE =~ ^[1-9][0-9]*$ && $CORE =~ ^[1-9][0-9]*$ ]]
systemctl is-active --quiet console-mcp.service console-mcp-visible-worker.service
"${UR[@]}" systemctl --user is-active --quiet console-browser-node-agent.service console-mcp-desktop-agent.service
ST=$(mktemp -d /opt/.attach-worker.XXXXXX)
BK=$(mktemp -d /var/backups/mcpp-attach-worker.XXXXXX)
changed=0
adapter=0
rollback(){
 rc=$?;trap - EXIT
 if ((rc && changed));then
  set +e
  for x in "${FILES[@]}";do cp -a "$BK$x" "$x";done
  systemctl restart console-mcp-visible-worker.service
  echo ATTACH_WORKER_ROLLED_BACK
 fi
 if ((adapter));then "${UR[@]}" systemctl --user start console-browser-node-agent.service||true;fi
 rm -rf "$ST";exit "$rc"
}
trap rollback EXIT
for x in "${FILES[@]}";do [[ -f "$x" && ! -L "$x" && $(stat -c %u "$x") == 0 ]];cp -a --parents "$x" "$BK";done
install -m600 "$A/browser.tar.gz" "$ST/browser.tar.gz"
(cd "$ST";printf '%s  %s\n' 2988724baaf66581588dc86459f22071adf96e9dff430bd02fcd39ba80217245 browser.tar.gz|sha256sum -c -)
python3 -I -B - "$ST" "$OLD" "$NEW" <<'PY'
import sys,pathlib,tarfile,json,subprocess,os,stat,hashlib
d,old,new=map(pathlib.Path,sys.argv[1:]); r=d/'browser';r.mkdir()
assert json.loads((old/'artifact-release.json').read_text())['source_sha']=='a890f866787f4d7147fd3591dc902d4c05890dad'
with tarfile.open(d/'browser.tar.gz') as t:t.extractall(r,filter='data')
m=json.loads((r/'artifact-release.json').read_text())
assert m['source_sha']=='6399fa7c4ae26ddc2167b1acf3b0f3c18caef5ad' and m['source_tree']=='5cb1fad68e0e033cd0b3f2f5e9f3ef84bab40ff5'
subprocess.run(['sha256sum','-c','--quiet','SHA256SUMS'],cwd=r,check=True)
links={}
for dp,ds,fs in os.walk(r,followlinks=False):
 os.chmod(dp,0o755)
 for n in ds+fs:
  p=pathlib.Path(dp)/n;s=p.lstat()
  if p.is_symlink():assert p.resolve().is_relative_to(r.resolve());links[str(p.relative_to(r))]=os.readlink(p)
  elif p.is_file():os.chmod(p,0o755 if s.st_mode&0o111 else 0o644)
  else:assert p.is_dir()
assert links==json.loads((r/'SYMLINKS.json').read_text())
for f in ('web-domain-tool-definitions.cjs','capability-contract.js','console-consumer-service.mjs'):
 assert (old/'mcp-server/src'/f).read_bytes()==(r/'mcp-server/src'/f).read_bytes()
if new.exists():
 assert new.is_dir() and not new.is_symlink()
 def entries(root):
  result={}
  for dp,ds,fs in os.walk(root,followlinks=False):
   for n in ds+fs:
    p=pathlib.Path(dp)/n;s=p.lstat();rel=str(p.relative_to(root))
    assert s.st_uid==0 and (p.is_symlink() or not s.st_mode&0o022)
    if p.is_symlink():result[rel]=('link',os.readlink(p))
    elif p.is_file():
     with p.open('rb') as f:result[rel]=('file',hashlib.file_digest(f,'sha256').hexdigest())
    else:assert p.is_dir();result[rel]=('dir',)
  return result
 assert entries(new)==entries(r),'RETAINED_BROWSER_ARTIFACT_DRIFT'
print('ATTACH_WORKER_PINNED_ARTIFACT_PASS')
PY
[[ -e "$NEW" ]] || mv "$ST/browser" "$NEW"
runuser -u console-mcp-visible -- env BROWSER_MCP_CONSOLE_ROOT="$R" BROWSER_MCP_VISIBLE_WORKER_ENTRY="$NEW/playwright-worker/src/worker.js" /usr/bin/python3 -B "$R/ops/ubuntu/script/visible-worker.py" --check-release
# Do not interrupt an active browser operation or reopen any Edge tab.
"${UR[@]}" systemctl --user stop console-browser-node-agent.service
adapter=1
python3 -I -B - <<'PY'
import pathlib,os,fcntl,stat
root=pathlib.Path('/var/lib/console-mcp/browser-leases');fds=[]
assert root.is_dir() and not root.is_symlink()
for p in root.iterdir():
 fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK);fds.append(fd);s=os.fstat(fd)
 assert stat.S_ISREG(s.st_mode) and s.st_nlink==1 and s.st_size==0,'UNRESOLVED_BROWSER_LEASE'
 fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
print('ATTACH_WORKER_LEASES_IDLE')
PY
changed=1
python3 -I -B - "$OLD" "$NEW" "${FILES[@]}" <<'PY'
from pathlib import Path
import os,sys
old,new=sys.argv[1:3]
for name in sys.argv[3:]:
 p=Path(name);s=p.read_text()
 if new in s and old not in s:continue
 if old not in s:raise RuntimeError('BROWSER_PAIR_PATH_DRIFT')
 t=p.with_name(p.name+'.attach-new')
 with t.open('x') as f:f.write(s.replace(old,new))
 os.chmod(t,p.stat().st_mode&0o777);os.chown(t,p.stat().st_uid,p.stat().st_gid);os.replace(t,p)
PY
systemctl restart console-mcp-visible-worker.service
for i in $(seq 1 30);do curl -fsS --max-time 2 http://127.0.0.1:8793/healthz >/dev/null 2>&1&&break;sleep 1;done
curl -fsS --max-time 3 http://127.0.0.1:8793/healthz >/dev/null
# The wrapper is a stable Python process; confirm its child is the new JS path.
pid=$(systemctl show console-mcp-visible-worker.service -p MainPID --value)
python3 -I -B - "$pid" "$NEW" <<'PY'
import pathlib,sys
pid=int(sys.argv[1]);argv=(sys.argv[2]+'/playwright-worker/src/worker.js').encode()
children=pathlib.Path(f'/proc/{pid}/task/{pid}/children').read_text().split()
assert any(argv in pathlib.Path(f'/proc/{n}/cmdline').read_bytes().split(b'\0') for n in children),'NEW_WORKER_CHILD_UNVERIFIED'
PY
"${UR[@]}" systemctl --user start console-browser-node-agent.service
adapter=0
[[ $CORE == $(systemctl show console-mcp.service -p MainPID --value) && $EDGE == $("${UR[@]}" systemctl --user show console-browser-node-edge.service -p MainPID --value) ]]
echo "ATTACH_WORKER_READY=$(hostname) EDGE_PID_PRESERVED=$EDGE CONSOLE_PID_PRESERVED=$CORE"
echo "ROLLBACK=$BK"
