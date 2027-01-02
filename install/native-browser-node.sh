#!/usr/bin/env bash
# Fresh site installation of the existing native Console + visible worker pair.
# Preserve Edge, profile and session; upgrade mTLS node adapter only after local qualification.
set -Eeuo pipefail
umask 077
[[ $(id -u) == 0 && $# == 5 ]] || { echo 'Usage: install-native-desktop-pair.sh ARTIFACT_DIR NODE_EXECUTABLE WORKSPACE EXPECTED_NODE RETIRE_FIXTURE_0_OR_1'; exit 1; }
ART=$1
NODE=$2
W=$3
EXPECTED_NODE=$4
RETIRE_FIXTURE=$5
[[ $EXPECTED_NODE =~ ^[a-zA-Z0-9._-]{1,80}$ && $RETIRE_FIXTURE =~ ^[01]$ ]]
BASE=/opt/console-mcp-deploy
CSHA=480a55d52d435bf943dd5a00fed67c2ca100477c
BSHA=a890f866787f4d7147fd3591dc902d4c05890dad
R=$BASE/releases/$CSHA
# Existing sealed-pair layout is retained for the existing canonical wrapper.
B=$BASE/browsing-releases/$CSHA/$BSHA
C=/etc/console-mcp
STATE=/var/lib/console-mcp
VIS=/var/lib/console-mcp-visible
U=/etc/systemd/system/console-mcp.service
V=/etc/systemd/system/console-mcp-visible-worker.service
A=/etc/xdg/systemd/user/console-mcp-desktop-agent.service
AUTO=/etc/xdg/autostart/console-mcp-desktop-agent.desktop
TMPFILE=/etc/tmpfiles.d/console-mcp-desktop.conf
IPC=/run/console-mcp-desktop
NS=/etc/console-browser-node/site.json
NAP=/opt/console-browser-node/node-agent.mjs
NT=/etc/console-browser-node/native-console-token
T=$C/credentials.browser-node-token
[[ ! -e "$NT" && ! -L "$NT" ]]
for p in "$BASE" "$C" "$STATE" "$VIS" "$W" "$U" "$V" "$A" "$AUTO" "$TMPFILE" "$IPC"; do test ! -e "$p" && test ! -L "$p" || { echo "EXISTING_PATH:$p"; exit 1; }; done
for u in console-mcp console-mcp-visible; do ! getent passwd "$u" >/dev/null || { echo "EXISTING_USER:$u"; exit 1; }; done
for g in console-mcp console-mcp-visible console-mcp-desktop console-mcp-workspace console-mcp-uploads; do ! getent group "$g" >/dev/null || { echo "EXISTING_GROUP:$g"; exit 1; }; done
for u in console-mcp.service console-mcp-visible-worker.service; do [[ $(systemctl show "$u" -p LoadState --value) == not-found ]] || { echo "EXISTING_UNIT:$u"; exit 1; }; done
# Resolve owner/profile from the existing protected local node site, not from a
# machine name, duplicate profile, or user-supplied secret.
readarray -t facts < <(python3 -I -B - "$NODE" "$W" "$EXPECTED_NODE" "$RETIRE_FIXTURE" <<'PY'
import pathlib,sys,os,json,stat,pwd
node=pathlib.Path(sys.argv[1]);workspace=pathlib.Path(sys.argv[2]);s=pathlib.Path('/etc/console-browser-node/site.json')
for p in (s,*s.parents,node,*node.parents):
 t=p.lstat(); assert t.st_uid==0 and not t.st_mode&0o022 and not p.is_symlink()
assert node.is_file() and os.access(node,os.X_OK) and node.resolve()==node
assert workspace.is_absolute() and str(workspace)==os.path.normpath(workspace) and not workspace.exists() and workspace.parent.is_dir()
assert str(workspace).startswith('/srv/') and workspace.parent.resolve()==workspace.parent
x=json.loads(s.read_text());u=pwd.getpwnam(x['owner']);p=pathlib.Path(x['profileRoot'])
assert x['hostname']==os.uname().nodename and x['nodeId']==sys.argv[3] and 'native' not in x and (('fixture' in x)==(sys.argv[4]=='1')) and x['cdpPort']==9224 and x['browserExecutable']=='/opt/microsoft/msedge/msedge'
assert p.resolve()==p and p.is_dir() and p.stat().st_uid==u.pw_uid and not p.stat().st_mode&0o077
assert str(p).startswith(u.pw_dir+'/') and u.pw_uid>0
print(u.pw_name);print(u.pw_uid);print(p)
PY
)
[[ ${#facts[@]} == 3 ]] || { echo SITE_FACTS_INVALID; exit 1; }
OWNER=${facts[0]}; OWNER_UID=${facts[1]}; PROFILE=${facts[2]}
UR=(runuser -u "$OWNER" -- env XDG_RUNTIME_DIR="/run/user/$OWNER_UID" DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$OWNER_UID/bus")
"${UR[@]}" systemctl --user is-active --quiet console-browser-node-edge.service
"${UR[@]}" systemctl --user is-active --quiet console-browser-node-agent.service
EDGE_BEFORE=$("${UR[@]}" systemctl --user show console-browser-node-edge.service -p MainPID --value)
[[ $EDGE_BEFORE =~ ^[1-9][0-9]*$ ]]
if ss -H -ltn | awk '{print $4}' | grep -Eq ':(3333|8793|18772)$'; then echo PORT_COLLISION; exit 1; fi
# Copy/seal source archives before any runtime configuration changes.
tmp=$(mktemp -d /opt/.native-desktop.XXXXXX)
created=0; committed=0; node_changed=0
BK=$(mktemp -d /var/backups/mcpp-node-native-route.XXXXXX)
cp -a --parents "$NS" "$NAP" "$BK"
groups=(); users=()
rollback(){
 rc=$?; trap - EXIT
 if (( created && ! committed )); then
   set +e
   if (( node_changed )); then
     "${UR[@]}" systemctl --user stop console-browser-node-agent.service >/dev/null 2>&1
     cp -a "$BK$NS" "$NS"; cp -a "$BK$NAP" "$NAP"; rm -f "$NT"
     "${UR[@]}" systemctl --user start console-browser-node-agent.service
   fi
   systemctl disable --now console-mcp.service console-mcp-visible-worker.service >/dev/null 2>&1
   "${UR[@]}" systemctl --user stop console-mcp-desktop-agent.service >/dev/null 2>&1
   rm -f "$U" "$V" "$A" "$AUTO" "$TMPFILE"
   systemctl daemon-reload
   "${UR[@]}" systemctl --user daemon-reload
   rm -rf "$BASE" "$C" "$STATE" "$VIS" "$W" "$IPC"
   for u in "${users[@]}"; do userdel "$u" >/dev/null 2>&1 || true; done
   for g in "${groups[@]}"; do groupdel "$g" >/dev/null 2>&1 || true; done
   echo NATIVE_DESKTOP_NEW_COMPONENTS_ROLLED_BACK
 fi
 rm -rf "$tmp"
 exit "$rc"
}
trap rollback EXIT
install -m 600 "$ART/console.tar.gz" "$tmp/console.tar.gz"
install -m 600 "$ART/browser.tar.gz" "$tmp/browser.tar.gz"
(cd "$tmp"; sha256sum -c --quiet <<'EOF'
6b67a1389eff54c90d20a576db00e9a2d3022bfb0e89779f0b126a39bdd72eda  console.tar.gz
25e6dd0057ba3066496fa89ac3bfe4baabf170450ad55ef464c157b68ae9c6b3  browser.tar.gz
EOF
)
python3 -I -B - "$tmp" "$CSHA" "$BSHA" <<'PY'
import pathlib,sys,os,stat,subprocess,json,tarfile
d=pathlib.Path(sys.argv[1])
for n,sha in zip(('console','browser'),sys.argv[2:]):
 r=d/n;r.mkdir()
 with tarfile.open(d/(n+'.tar.gz'),'r:gz') as t:t.extractall(r,filter='data')
 m=json.loads((r/'artifact-release.json').read_text());assert m['source_sha']==sha
 if n=='console':assert m['source_tree']=='092baf87753fae7b9ced135e6db3c180c65b388f'
 else:assert m['source_tree']=='22356ca9992d88054b0ef1f4bddf9cad8f58fc9f'
 subprocess.run(['sha256sum','-c','--quiet','SHA256SUMS'],cwd=r,check=True)
 observed={}
 for dp,ds,fs in os.walk(r,followlinks=False):
  os.chmod(dp,0o755)
  for name in ds+fs:
   p=pathlib.Path(dp)/name; s=p.lstat()
   if stat.S_ISLNK(s.st_mode):
    assert p.resolve().is_relative_to(r.resolve());observed[str(p.relative_to(r))]=os.readlink(p)
   elif stat.S_ISREG(s.st_mode):os.chmod(p,0o755 if s.st_mode&0o111 else 0o644)
   else:assert stat.S_ISDIR(s.st_mode)
 assert observed==json.loads((r/'SYMLINKS.json').read_text())
print('PINNED_NATIVE_DESKTOP_ARTIFACTS_PASS')
PY
# ACL is an existing desktop profile prerequisite; install only this package
# when absent, without updating the OS or replacing Edge.
if ! command -v setfacl >/dev/null; then DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l apt-get install -y --no-install-recommends acl; fi
created=1
for g in console-mcp console-mcp-visible console-mcp-desktop console-mcp-workspace console-mcp-uploads; do groupadd --system "$g"; groups+=("$g"); done
useradd --system --gid console-mcp --no-create-home --home-dir "$STATE" --shell /usr/sbin/nologin console-mcp; users+=(console-mcp)
useradd --system --gid console-mcp-visible --no-create-home --home-dir "$VIS" --shell /usr/sbin/nologin console-mcp-visible; users+=(console-mcp-visible)
install -d -m 755 "$(dirname "$R")" "$(dirname "$B")" "$C"
mv "$tmp/console" "$R"; mv "$tmp/browser" "$B"
install -d -o "$OWNER" -g console-mcp-workspace -m 2770 "$W"
install -d -o "$OWNER" -g console-mcp-uploads -m 2770 "$W/uploads"
# Worker can traverse to the explicit upload root, not list the owner workspace.
setfacl -m u:console-mcp-visible:--x "$W"
install -d -o console-mcp -g console-mcp -m 700 "$STATE" "$STATE/run" "$STATE/log" "$STATE/transcript" "$STATE/browser-leases"
install -d -m 755 "$R/var" "$R/var/run" "$R/var/log" "$R/var/transcript"
install -d -o console-mcp-visible -g console-mcp-visible -m 700 "$VIS" "$VIS/approval-receipts" "$VIS/var" "$VIS/var/browser"
setfacl -m u:console-mcp:--x "$VIS" "$VIS/var"
setfacl -m u:console-mcp:r-x,d:u:console-mcp:r-x "$VIS/var/browser"
# No browser profile, Xauthority, browser password, or existing node credential
# is copied. Only independent fresh local service tokens are generated.
CORE_TOKEN=$(openssl rand -hex 32); WORKER_TOKEN=$(openssl rand -hex 32)
openssl rand -hex 32 > "$T"; chmod 400 "$T"
python3 -I -B - "$C/site.json" "$OWNER" "$OWNER_UID" "$PROFILE" "$NODE" "$W" "$R" "$STATE" <<'PY'
import sys,pwd,grp,json,pathlib
p,owner,uid,profile,node,workspace,root,state=sys.argv[1:]
site={'schemaVersion':1,'platform':'linux','profile':'desktop','workspaceRoot':workspace,'deploymentRoot':root,'stateRoot':state,'ownerUid':int(uid),'sharedGid':grp.getgrnam('console-mcp-workspace').gr_gid,'serviceUid':pwd.getpwnam('console-mcp').pw_uid,'desktop':{'username':owner,'profileRoot':profile,'nodeExecutable':node,'visibleServiceUid':pwd.getpwnam('console-mcp-visible').pw_uid},'uploadRoot':workspace+'/uploads'}
pathlib.Path(p).write_text(json.dumps(site,sort_keys=True)+'\n')
PY
chmod 644 "$C/site.json"
cat > "$C/console-mcp.env" <<ENV
CONSOLE_MCP_MANAGED_RUNTIME=systemd
CONSOLE_MCP_ROOT=$R
CONSOLE_MCP_WORKSPACE_ROOT=$W
CONSOLE_MCP_TRANSCRIPT_DIR=$STATE/transcript
CONSOLE_MCP_HOST=127.0.0.1
CONSOLE_MCP_PORT=3333
CONSOLE_MCP_AUTH_MODE=bearer
CONSOLE_MCP_BEARER_TOKEN=$CORE_TOKEN
CONSOLE_MCP_EXTERNAL_WATCHDOG_HOST=disabled
CONSOLE_MCP_BROWSER_CONSUMER=1
CONSOLE_MCP_BROWSER_CONSUMER_MODE=native-desktop
CONSOLE_MCP_BROWSER_CONSUMER_PORT=18772
CONSOLE_MCP_VISIBLE_OS_LEASES=required
CONSOLE_MCP_VISIBLE_LEASE_ROOT=$STATE/browser-leases
BROWSER_MCP_CORE_DOMAIN_DEFINITIONS_SHA256=$(sha256sum "$B/mcp-server/src/web-domain-tool-definitions.cjs" | cut -d' ' -f1)
BROWSER_MCP_CAPABILITY_CONTRACT_SHA256=$(sha256sum "$B/mcp-server/src/capability-contract.js" | cut -d' ' -f1)
BROWSER_MCP_CORE_DOMAIN_DEFINITIONS_PATH=$B/mcp-server/src/web-domain-tool-definitions.cjs
BROWSER_MCP_CAPABILITY_CONTRACT_PATH=$B/mcp-server/src/capability-contract.js
BROWSER_MCP_BROWSER_WORKER_TOKEN=$WORKER_TOKEN
BROWSER_MCP_VISIBLE_WORKER_URL=http://127.0.0.1:8793
BROWSER_MCP_UPLOAD_ROOT=$W/uploads
ENV
cat > "$C/visible-worker.env" <<ENV
BROWSER_MCP_BROWSER_WORKER_TOKEN=$WORKER_TOKEN
BROWSER_MCP_CONSOLE_ROOT=$R
BROWSER_MCP_VISIBLE_WORKER_ENTRY=$B/playwright-worker/src/worker.js
BROWSER_MCP_APPROVAL_RECEIPT_ROOT=$VIS/approval-receipts
BROWSER_MCP_UPLOAD_ROOT=$W/uploads
ENV
unset CORE_TOKEN WORKER_TOKEN
chmod 600 "$C/console-mcp.env" "$C/visible-worker.env"
# Local desktop IPC only: original verifier authenticates kernel peer UIDs.
printf 'd %s 2710 %s console-mcp-desktop -\n' "$IPC" "$OWNER" > "$TMPFILE"
chmod 644 "$TMPFILE"; systemd-tmpfiles --create "$TMPFILE"
cat > "$A" <<UNIT
[Unit]
Description=Canonical Console MCP desktop verifier
After=console-browser-node-edge.service
[Service]
Type=simple
ExecStart=/usr/bin/python3 $R/ops/ubuntu/script/desktop-session-agent.py
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
UMask=0007
UNIT
cat > "$AUTO" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Console MCP desktop verifier
Exec=/usr/bin/systemctl --user start console-mcp-desktop-agent.service
Terminal=false
X-GNOME-Autostart-enabled=true
DESKTOP
cat > "$V" <<UNIT
[Unit]
Description=Canonical visible Browser worker (9224 only)
After=network.target
[Service]
User=console-mcp-visible
Group=console-mcp-visible
SupplementaryGroups=console-mcp-desktop console-mcp-uploads
WorkingDirectory=$VIS
EnvironmentFile=$C/visible-worker.env
ExecStart=/usr/bin/python3 -B $R/ops/ubuntu/script/visible-worker.py
Restart=on-failure
RestartSec=5
StateDirectory=console-mcp-visible
NoNewPrivileges=true
PrivateTmp=true
PrivateDevices=true
ProtectHome=read-only
ProtectSystem=strict
ProtectProc=invisible
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
ReadWritePaths=$VIS
InaccessiblePaths=/run/user
IPAddressDeny=any
IPAddressAllow=localhost
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
CapabilityBoundingSet=
AmbientCapabilities=
UMask=0077
[Install]
WantedBy=multi-user.target
UNIT
cat > "$U" <<UNIT
[Unit]
Description=Canonical Console MCP local desktop runtime
After=network.target console-mcp-visible-worker.service
Wants=console-mcp-visible-worker.service
[Service]
Type=simple
User=console-mcp
Group=console-mcp
SupplementaryGroups=console-mcp-desktop console-mcp-workspace console-mcp-uploads
WorkingDirectory=$R
EnvironmentFile=$C/console-mcp.env
LoadCredential=console-browser-token:$T
ExecStart=$NODE --enable-source-maps $R/dist/index.js
Restart=on-failure
RestartSec=5
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
PrivateDevices=true
ProtectHome=read-only
ProtectSystem=strict
ProtectProc=invisible
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
ReadWritePaths=$W $STATE
BindPaths=$STATE/run:$R/var/run $STATE/log:$R/var/log $STATE/transcript:$R/var/transcript
InaccessiblePaths=/run/user
IPAddressDeny=any
IPAddressAllow=localhost
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK
CapabilityBoundingSet=
AmbientCapabilities=
[Install]
WantedBy=multi-user.target
UNIT
chmod 644 "$U" "$V" "$A" "$AUTO"
# Canonical user verifier, canonical local worker, canonical Console runtime.
# Native worker requires the Browser artifact under the selected Console SHA.
runuser -u console-mcp-visible -- env BROWSER_MCP_CONSOLE_ROOT="$R" BROWSER_MCP_VISIBLE_WORKER_ENTRY="$B/playwright-worker/src/worker.js" /usr/bin/python3 -B "$R/ops/ubuntu/script/visible-worker.py" --check-release
systemd-analyze verify "$U" "$V"
"${UR[@]}" systemctl --user daemon-reload
"${UR[@]}" systemctl --user start console-mcp-desktop-agent.service
for i in $(seq 1 30); do [[ -S "$IPC/agent.sock" ]] && break; sleep 1; done
[[ -S "$IPC/agent.sock" ]]
systemctl daemon-reload
systemctl start console-mcp-visible-worker.service
for i in $(seq 1 30); do if curl -fsS --max-time 1 http://127.0.0.1:8793/healthz >/dev/null; then break; fi; sleep 1; done
curl -fsS --max-time 3 http://127.0.0.1:8793/healthz >/dev/null
systemctl start console-mcp.service
python3 -I -B - "$T" <<'PY'
import pathlib,sys,urllib.request,json,time
key=pathlib.Path(sys.argv[1]).read_text().strip()
def rpc(m,p):
 req=urllib.request.Request('http://127.0.0.1:18772/mcp',data=json.dumps({'jsonrpc':'2.0','id':1,'method':m,'params':p}).encode(),headers={'Authorization':'Bearer '+key,'Content-Type':'application/json','Accept':'application/json, text/event-stream'})
 with urllib.request.urlopen(req,timeout=10) as r:
  raw=r.read();ct=r.headers.get('Content-Type','')
  if 'text/event-stream' in ct:raw=next(l[5:].strip() for l in raw.splitlines() if l.startswith(b'data:'))
 return json.loads(raw)['result']
for i in range(20):
 try:lst=rpc('tools/list',{});break
 except OSError:time.sleep(1)
else:raise RuntimeError('CONSOLE_LOCAL_NOT_READY')
tools=lst['tools'];names={t['name'] for t in tools}
required={'read_.web.browser.targets','write.web.browser.bind','write.web.target.open','write.web.job.open','read_.web.chatgpt.snapshot','read_.web.page.capture','read_.web.page.capture.dom','read_.web.page.capture.form','read_.web.page.wait','read_.web.form.inspect','read_.web.page.viewport','read_.web.page.element.inspect','write.web.page.scroll','write.web.page.click','read_.web.form.extract','write.web.form.proposal.preview','write.web.form.fill','write.web.form.upload','write.web.form.review.snapshot','write.web.form.submit'}
assert len(tools)==len(names)==23 and required<=names and all('unavailable because' not in t['description'].lower() for t in tools if t['name'] in required)
print('NATIVE_CONSOLE_20_TOOL_PROJECTION_PASS')
r=rpc('tools/call',{'name':'read_.web.browser.targets','arguments':{'browserSession':'visible'}})
v=r.get('structuredContent') or json.loads(r['content'][0]['text'])
print('NATIVE_BROWSER_TARGET_INVENTORY',v.get('status'),len(v.get('targets',[])))
assert v.get('ok') is True
PY
node_changed=1
"${UR[@]}" systemctl --user stop console-browser-node-agent.service
install -o "$OWNER" -g "$(id -gn "$OWNER")" -m400 "$T" "$NT"
python3 -I -B - "$NS" "$NT" "$EXPECTED_NODE" "$RETIRE_FIXTURE" <<'PY'
import pathlib,json,sys
p=pathlib.Path(sys.argv[1]);x=json.loads(p.read_text())
assert 'native' not in x and x['nodeId']==sys.argv[3]
if sys.argv[4]=='1':
 assert x.pop('fixture',None) is not None
else:
 assert 'fixture' not in x
x['native']={'endpoint':'http://127.0.0.1:18772/mcp','tokenFile':sys.argv[2]}
p.write_text(json.dumps(x,sort_keys=True)+'\n')
PY
install -o root -g root -m644 "$R/ops/browser-node/node-agent.mjs" "$NAP"
"${UR[@]}" systemctl --user start console-browser-node-agent.service
for i in $(seq 1 20); do ss -H -ltn | grep -q ':18775 ' && break; sleep 1; done
"${UR[@]}" systemctl --user is-active --quiet console-browser-node-agent.service
ss -H -ltn | grep -q ':18775 '
[[ $EDGE_BEFORE == $("${UR[@]}" systemctl --user show console-browser-node-edge.service -p MainPID --value) ]]
systemctl enable console-mcp.service console-mcp-visible-worker.service
echo NATIVE_DESKTOP_PAIR_READY_EDGE_PID_PRESERVED
echo "NODE_NATIVE_ROUTE_READY=$(hostname)"
echo "NODE_ROLLBACK=$BK"
committed=1
