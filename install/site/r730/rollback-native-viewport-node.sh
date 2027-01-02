#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
[[ $(id -u) == 0 && $# == 0 ]]
MARK=/var/backups/mcpp-native-viewport-atomics-rollback
R=/opt/console-mcp-deploy/releases/480a55d52d435bf943dd5a00fed67c2ca100477c
OLD=/opt/console-mcp-deploy/releases/b73d54a47c50c2c36ef81b5ef152325def92d717
[[ $(systemctl show console-mcp.service -p WorkingDirectory --value) == "$R" && -f "$MARK" && ! -L "$MARK" && $(stat -c %u "$MARK") == 0 ]]
BK=$(cat "$MARK"); [[ $BK =~ ^/var/backups/mcpp-native-viewport\.[a-zA-Z0-9]+$ && -d "$BK" && ! -L "$BK" && $(stat -c %u "$BK") == 0 ]]
C=/etc/console-mcp
FILES=("$C/site.json" "$C/console-mcp.env" "$C/visible-worker.env" /etc/systemd/system/console-mcp.service /etc/systemd/system/console-mcp-visible-worker.service /etc/xdg/systemd/user/console-mcp-desktop-agent.service /opt/console-browser-node/node-agent.mjs)
for x in "${FILES[@]}"; do [[ -f "$BK$x" && ! -L "$BK$x" && $(stat -c %u "$BK$x") == 0 ]]; done
OWNER=$(python3 -c 'import json; print(json.load(open("/etc/console-browser-node/site.json"))["owner"])')
UIDN=$(id -u "$OWNER"); UR=(runuser -u "$OWNER" -- env XDG_RUNTIME_DIR="/run/user/$UIDN" DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$UIDN/bus")
EDGE=$("${UR[@]}" systemctl --user show console-browser-node-edge.service -p MainPID --value)
"${UR[@]}" systemctl --user stop console-browser-node-agent.service
# Never roll back while an independent browser operation owns a lease.
if ! python3 -I -B - <<'PY'
import pathlib,fcntl,os,stat
root=pathlib.Path('/var/lib/console-mcp/browser-leases');fds=[]
assert root.is_dir() and not root.is_symlink()
for p in root.iterdir():
 f=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK);fds.append(f);s=os.fstat(f)
 assert stat.S_ISREG(s.st_mode) and s.st_nlink==1 and s.st_size==0
 fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
PY
then "${UR[@]}" systemctl --user start console-browser-node-agent.service; echo ROLLBACK_BUSY; exit 1; fi
systemctl stop console-mcp.service console-mcp-visible-worker.service
"${UR[@]}" systemctl --user stop console-mcp-desktop-agent.service
for x in "${FILES[@]}"; do cp -a "$BK$x" "$x"; done
systemctl daemon-reload
"${UR[@]}" systemctl --user daemon-reload
"${UR[@]}" systemctl --user start console-mcp-desktop-agent.service
systemctl start console-mcp-visible-worker.service console-mcp.service
for i in $(seq 1 30);do curl -fsS --max-time 2 http://127.0.0.1:8793/healthz >/dev/null 2>&1 && break;sleep 1;done
curl -fsS --max-time 3 http://127.0.0.1:8793/healthz >/dev/null
"${UR[@]}" systemctl --user start console-browser-node-agent.service
[[ $(systemctl show console-mcp.service -p WorkingDirectory --value) == "$OLD" && "$EDGE" == $("${UR[@]}" systemctl --user show console-browser-node-edge.service -p MainPID --value) ]]
mv "$MARK" "$MARK.rolledback-$(date -u +%Y%m%dT%H%M%SZ)"
echo "NATIVE_VIEWPORT_ROLLBACK_VERIFIED=$(hostname)"
