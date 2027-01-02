#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
[[ $(id -u) == 0 && $# == 1 ]]
A=$1
CS=480a55d52d435bf943dd5a00fed67c2ca100477c
BASE=/opt/console-mcp-deploy
R=$BASE/releases/$CS
BS=e9a240e2f349e05a3b5dc8aae8694f30f2d67358
B=$BASE/browsing-releases/$CS/$BS
OLD=$(systemctl show console-mcp.service -p WorkingDirectory --value)
case "$OLD" in "$BASE/releases/b73d54a47c50c2c36ef81b5ef152325def92d717") ;; "$R") echo NATIVE_VIEWPORT_ALREADY_INSTALLED;exit 0;; *) echo UNEXPECTED_BASE;exit 1;; esac
OB=$BASE/browsing-releases/${OLD##*/}/ffdeb2b644e4a3cfd64a3496c8b261cf8135ae77
C=/etc/console-mcp
NAP=/opt/console-browser-node/node-agent.mjs
MARK=/var/backups/mcpp-native-viewport-atomics-rollback
[[ ! -e "$MARK" && ! -L "$MARK" ]]
[[ $(sha256sum "$NAP" | cut -d" " -f1) == b63b3bd26e03677953ddda3e4ff2cd6e08591eade3ab0a537bf16a0822bc9641 ]]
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
BK=$(mktemp -d /var/backups/mcpp-native-viewport.XXXXXX)
FILES=("$C/site.json" "$C/console-mcp.env" "$C/visible-worker.env" "$U" "$V" "$D")
for x in "${FILES[@]}" "$NAP"; do [[ -f $x && ! -L $x && $(stat -c %u "$x") == 0 ]]; cp -a --parents "$x" "$BK"; done
changed=0
adapter_stopped=0
rollback(){ rc=$?; trap - EXIT; if (( rc && changed )); then
 set +e
 systemctl stop console-mcp.service console-mcp-visible-worker.service
 "${UR[@]}" systemctl --user stop console-mcp-desktop-agent.service
 for x in "${FILES[@]}" "$NAP"; do cp -a "$BK$x" "$x"; done
 systemctl daemon-reload; "${UR[@]}" systemctl --user daemon-reload
 "${UR[@]}" systemctl --user start console-mcp-desktop-agent.service
 systemctl start console-mcp-visible-worker.service console-mcp.service
 rm -f "$MARK"
 echo NATIVE_VIEWPORT_ROLLED_BACK
fi
if (( adapter_stopped )); then "${UR[@]}" systemctl --user start console-browser-node-agent.service || true; fi
rm -rf "$ST"; exit "$rc"; }
trap rollback EXIT
install -m600 "$A/console.tar.gz" "$ST/console.tar.gz"
(cd "$ST"; printf '%s  %s\n' 6b67a1389eff54c90d20a576db00e9a2d3022bfb0e89779f0b126a39bdd72eda console.tar.gz | sha256sum -c -)
install -m600 "$A/browser.tar.gz" "$ST/browser.tar.gz"
(cd "$ST"; printf '%s  %s\n' 963480359695437772e6c250ea0dbb63dcec9bdfb701f1f9787384359f5a50f8 browser.tar.gz | sha256sum -c -)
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
for name,sha,dest in [('console','480a55d52d435bf943dd5a00fed67c2ca100477c',sys.argv[2]),('browser','e9a240e2f349e05a3b5dc8aae8694f30f2d67358',sys.argv[3])]:
 r=d/name;r.mkdir()
 with tarfile.open(d/(name+'.tar.gz')) as t:t.extractall(r,filter='data')
 m=json.loads((r/'artifact-release.json').read_text())
 assert m['source_sha']==sha
 if name=='console':assert m['source_tree']=='092baf87753fae7b9ced135e6db3c180c65b388f'
 else:assert m['source_tree']=='c00c824fb09f0c7d8c0ab2743b581a82a56477d6'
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
 if p.name=='console-mcp.env':
  for before,after in [('7c28a6b6a540f8aad3adce73ac8c1af2cd6700475c5c8cbf1ffb20a8985c66e4','532eb3247c60054500d09b539afe7a056d1425d4fbe9e5569ac7f025739313ad'),('71b10e028fbea70aaf595db3e128831de9e8e256b2dc4248e4e7eae2ba9bdd6a','026546f20deeee8e2ba11c0161714213c765d1d3a671648ff5143dec06dea23f')]:
   assert s.count(before)==1,'PINNED_CONTRACT_HASH_DRIFT';s=s.replace(before,after)
 with t.open('x') as f:f.write(s.replace(old,new).replace(ob,b))
 os.chmod(t,p.stat().st_mode & 0o777);os.chown(t,p.stat().st_uid,p.stat().st_gid);os.replace(t,p)
PY
runuser -u console-mcp-visible -- env BROWSER_MCP_CONSOLE_ROOT="$R" BROWSER_MCP_VISIBLE_WORKER_ENTRY="$B/playwright-worker/src/worker.js" /usr/bin/python3 -B "$R/ops/ubuntu/script/visible-worker.py" --check-release
install -o root -g root -m644 "$R/ops/browser-node/node-agent.mjs" "$NAP"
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
assert len(ts)==len({x['name'] for x in ts})==23
assert {'read_.web.page.viewport','read_.web.page.element.inspect','write.web.page.scroll'}<={x['name'] for x in ts}
v=rpc('tools/call',{'name':'read_.web.browser.targets','arguments':{'browserSession':'visible'}})
x=json.loads(v['content'][0]['text']);assert x.get('ok') is True
print('NATIVE_FOREGROUND_RUNTIME_PROJECTION_PASS',len(x.get('targets',[])))
PY
"${UR[@]}" systemctl --user start console-browser-node-agent.service
adapter_stopped=0
"${UR[@]}" systemctl --user is-active --quiet console-browser-node-agent.service
[[ $EDGE == $("${UR[@]}" systemctl --user show console-browser-node-edge.service -p MainPID --value) ]]
printf "%s\n" "$BK" > "$MARK"
chmod 600 "$MARK"
echo "NATIVE_VIEWPORT_RUNTIME_READY=$(hostname) EDGE_PID_PRESERVED=$EDGE"
echo "ROLLBACK=$BK"

