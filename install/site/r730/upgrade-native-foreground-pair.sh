#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
[[ $(id -u) == 0 && $# == 1 ]]
A=$1
CS=b73d54a47c50c2c36ef81b5ef152325def92d717
BASE=/opt/console-mcp-deploy
R=$BASE/releases/$CS
BS=ffdeb2b644e4a3cfd64a3496c8b261cf8135ae77
B=$BASE/browsing-releases/$CS/$BS
OLD=$(systemctl show console-mcp.service -p WorkingDirectory --value)
case "$OLD" in "$BASE/releases/cb2574a05e99473eff3cf9aa3448d538b0787fb9"|"$BASE/releases/4cf420cc391872008b399d042d29a610377ac999") ;; "$R") echo NATIVE_FOREGROUND_ALREADY_INSTALLED;exit 0;; *) echo UNEXPECTED_BASE;exit 1;; esac
OB=$BASE/browsing-releases/${OLD##*/}/$BS
C=/etc/console-mcp
U=/etc/systemd/system/console-mcp.service
V=/etc/systemd/system/console-mcp-visible-worker.service
D=/etc/xdg/systemd/user/console-mcp-desktop-agent.service
T=$C/credentials.browser-node-token
OWNER=$(python3 -c 'import json;print(json.load(open("/etc/console-browser-node/site.json"))["owner"])')
UIDN=$(id -u "$OWNER")
UR=(runuser -u "$OWNER" -- env XDG_RUNTIME_DIR="/run/user/$UIDN" DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$UIDN/bus")
EDGE=$("${UR[@]}" systemctl --user show console-browser-node-edge.service -p MainPID --value)
[[ $EDGE =~ ^[1-9][0-9]*$ && ! -L $R && ! -L $B && -d $OB && ! -L $OB ]]
systemctl is-active --quiet console-mcp.service console-mcp-visible-worker.service
"${UR[@]}" systemctl --user is-active --quiet console-browser-node-agent.service console-mcp-desktop-agent.service
ST=$(mktemp -d /opt/.native-foreground.XXXXXX)
BK=$(mktemp -d /var/backups/mcpp-native-foreground.XXXXXX)
FILES=("$C/site.json" "$C/console-mcp.env" "$C/visible-worker.env" "$U" "$V" "$D")
for x in "${FILES[@]}"; do [[ -f $x && ! -L $x && $(stat -c %u "$x") == 0 ]]; cp -a --parents "$x" "$BK"; done
changed=0
adapter_stopped=0
rollback(){ rc=$?; trap - EXIT; if (( rc && changed )); then
 set +e
 systemctl stop console-mcp.service console-mcp-visible-worker.service
 "${UR[@]}" systemctl --user stop console-mcp-desktop-agent.service
 for x in "${FILES[@]}"; do cp -a "$BK$x" "$x"; done
 systemctl daemon-reload; "${UR[@]}" systemctl --user daemon-reload
 "${UR[@]}" systemctl --user start console-mcp-desktop-agent.service
 systemctl start console-mcp-visible-worker.service console-mcp.service
 echo NATIVE_FOREGROUND_ROLLED_BACK
fi
if (( adapter_stopped )); then "${UR[@]}" systemctl --user start console-browser-node-agent.service || true; fi
rm -rf "$ST"; exit "$rc"; }
trap rollback EXIT
install -m600 "$A/console.tar.gz" "$ST/console.tar.gz"
(cd "$ST"; printf '%s  %s\n' ddc34c6ab3fed0d035d684497b6d21e5882b94d109b8c69908596c23f60e439c console.tar.gz | sha256sum -c -)
install -m600 "$A/browser.tar.gz" "$ST/browser.tar.gz"
(cd "$ST"; printf '%s  %s\n' b530a6c2ad41e01a2b15d51c57acedc537432f1a4ce614102099cd23082a36c9 browser.tar.gz | sha256sum -c -)
python3 -I -B - "$ST" "$R" "$B" <<'PY'
import pathlib,tarfile,json,subprocess,sys,os,stat
d=pathlib.Path(sys.argv[1])
import hashlib
def entries(r):
 out={}
 for dp,ds,fs in os.walk(r,followlinks=False):
  for n in ds+fs:
   p=pathlib.Path(dp)/n; st=p.lstat(); rel=str(p.relative_to(r))
   assert st.st_uid==0 and (p.is_symlink() or not st.st_mode&0o022), 'UNSAFE_RELEASE_CUSTODY'
   if p.is_symlink(): out[rel]=('l',os.readlink(p))
   elif p.is_file(): out[rel]=('f',hashlib.file_digest(p.open('rb'),'sha256').hexdigest())
   else: assert p.is_dir(); out[rel]=('d',)
 return out
for name,sha,dest in [('console','b73d54a47c50c2c36ef81b5ef152325def92d717',sys.argv[2]),('browser','ffdeb2b644e4a3cfd64a3496c8b261cf8135ae77',sys.argv[3])]:
 r=d/name;r.mkdir()
 with tarfile.open(d/(name+'.tar.gz')) as t:t.extractall(r,filter='data')
 m=json.loads((r/'artifact-release.json').read_text())
 assert m['source_sha']==sha
 if name=='console':assert m['source_tree']=='cef8ac185caae9d8ebc18226a17b773f2a805324'
 subprocess.run(['sha256sum','-c','--quiet','SHA256SUMS'],cwd=r,check=True)
 links={}
 for dp,ds,fs in os.walk(r,followlinks=False):
  os.chmod(dp,0o755)
  for n in ds+fs:
   p=pathlib.Path(dp)/n;st=p.lstat()
   if p.is_symlink():assert p.resolve().is_relative_to(r.resolve());links[str(p.relative_to(r))]=os.readlink(p)
   elif p.is_file():os.chmod(p,0o755 if st.st_mode&0o111 else 0o644)
   else:assert p.is_dir()
 assert links==json.loads((r/'SYMLINKS.json').read_text())
 dest=pathlib.Path(dest)
 if dest.exists():
  assert dest.is_dir() and not dest.is_symlink() and dest.stat().st_uid==0 and not dest.stat().st_mode&0o022
  expected=entries(r)
  if name=='console':
   for n in ('var','var/run','var/log','var/transcript'):expected.setdefault(n,('d',))
  assert entries(dest)==expected, 'EXISTING_CANDIDATE_DRIFT'
  print('VERIFIED_EXISTING_CANDIDATE',name)
print('PINNED_RELEASE_PAIR_PASS')
PY
# Drain remote admission briefly, then refuse an active or unresolved browser lease.
"${UR[@]}" systemctl --user stop console-browser-node-agent.service
adapter_stopped=1
python3 -I -B - <<'PY'
import pathlib,os,fcntl,stat
root=pathlib.Path('/var/lib/console-mcp/browser-leases')
assert root.is_dir() and not root.is_symlink()
fds=[]
for p in root.iterdir():
 fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK);fds.append(fd)
 s=os.fstat(fd)
 assert stat.S_ISREG(s.st_mode) and s.st_nlink==1 and s.st_size==0,'UNRESOLVED_BROWSER_LEASE'
 fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
print('NATIVE_FOREGROUND_LEASES_IDLE')
PY
[[ -e "$R" ]] || mv "$ST/console" "$R"
[[ ! -L "$(dirname "$B")" ]]
install -d -m755 "$(dirname "$B")"
[[ -e "$B" ]] || mv "$ST/browser" "$B"
install -d -m755 "$R/var" "$R/var/run" "$R/var/log" "$R/var/transcript"
changed=1
systemctl stop console-mcp.service console-mcp-visible-worker.service
"${UR[@]}" systemctl --user stop console-mcp-desktop-agent.service
python3 -I -B - "$OLD" "$R" "$OB" "$B" "${FILES[@]}" <<'PY'
from pathlib import Path
import sys,os
old,new,ob,b=sys.argv[1:5]
for name in sys.argv[5:]:
 p=Path(name);s=p.read_text()
 if old not in s:raise RuntimeError('DEPLOYMENT_ROOT_DRIFT: '+name)
 # Absolute Console path only; independently pinned Browsing release remains unchanged.
 t=p.with_name(p.name+'.foreground-new')
 if t.exists() or t.is_symlink():raise RuntimeError('UNEXPECTED_STAGE')
 if p.name in ('console-mcp.env','visible-worker.env') and ob not in s:raise RuntimeError('BROWSING_PAIR_PATH_DRIFT')
 with t.open('x') as f:f.write(s.replace(old,new).replace(ob,b))
 os.chmod(t,p.stat().st_mode & 0o777);os.chown(t,p.stat().st_uid,p.stat().st_gid);os.replace(t,p)
PY
runuser -u console-mcp-visible -- env BROWSER_MCP_CONSOLE_ROOT="$R" BROWSER_MCP_VISIBLE_WORKER_ENTRY="$B/playwright-worker/src/worker.js" /usr/bin/python3 -B "$R/ops/ubuntu/script/visible-worker.py" --check-release
systemd-analyze verify "$U" "$V"
systemctl daemon-reload; "${UR[@]}" systemctl --user daemon-reload
"${UR[@]}" systemctl --user start console-mcp-desktop-agent.service
for i in $(seq 1 20); do [[ -S /run/console-mcp-desktop/agent.sock ]] && break; sleep 1; done
[[ -S /run/console-mcp-desktop/agent.sock ]]
systemctl start console-mcp-visible-worker.service
for i in $(seq 1 30); do curl -fsS --max-time 1 http://127.0.0.1:8793/healthz >/dev/null 2>&1 && break; sleep 1; done
curl -fsS --max-time 3 http://127.0.0.1:8793/healthz >/dev/null
systemctl start console-mcp.service
python3 -I -B - "$T" <<'PY'
import sys,urllib.request,json,time,pathlib
key=pathlib.Path(sys.argv[1]).read_text().strip()
def rpc(method,params):
 q=urllib.request.Request('http://127.0.0.1:18772/mcp',data=json.dumps({'jsonrpc':'2.0','id':1,'method':method,'params':params}).encode(),headers={'Authorization':'Bearer '+key,'Content-Type':'application/json','Accept':'application/json, text/event-stream'})
 with urllib.request.urlopen(q,timeout=30) as r:
  raw=r.read()
  if 'text/event-stream' in r.headers.get('Content-Type',''):raw=next(l[5:].strip() for l in raw.splitlines() if l.startswith(b'data:'))
  return json.loads(raw)['result']
for i in range(30):
 try:ts=rpc('tools/list',{})['tools'];break
 except OSError:time.sleep(1)
else:raise RuntimeError('NATIVE_PROJECTION_NOT_READY')
assert len(ts)==len({x['name'] for x in ts})==20
v=rpc('tools/call',{'name':'read_.web.browser.targets','arguments':{'browserSession':'visible'}})
x=json.loads(v['content'][0]['text']);assert x.get('ok') is True
print('NATIVE_FOREGROUND_RUNTIME_PROJECTION_PASS',len(x.get('targets',[])))
PY
"${UR[@]}" systemctl --user start console-browser-node-agent.service
adapter_stopped=0
"${UR[@]}" systemctl --user is-active --quiet console-browser-node-agent.service
[[ $EDGE == $("${UR[@]}" systemctl --user show console-browser-node-edge.service -p MainPID --value) ]]
echo "NATIVE_FOREGROUND_RUNTIME_READY=$(hostname) EDGE_PID_PRESERVED=$EDGE"
echo "ROLLBACK=$BK"

