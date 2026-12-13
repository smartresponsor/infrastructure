#!/bin/bash
# Authorized deployment only. Does not touch isolated browser/worker, profiles or task state.
set -euo pipefail
[[ $EUID == 0 ]] || { echo 'Interactive root authorization required' >&2; exit 77; }
# The deployment controller must already have produced the reviewed pair.
# This installer does not build, exchange checkout dist or admit a release.
[[ $# == 2 && $1 =~ ^[a-f0-9]{40}$ && $2 =~ ^[a-f0-9]{40}$ ]] || {
    echo 'Usage: install-visible-runtime.sh <reviewed-console-sha> <reviewed-browser-sha>' >&2; exit 2;
}
base=/opt/console-mcp-deploy
root="$base/releases/$1"
worker_entry="$base/browsing-releases/$1/$2/playwright-worker/src/worker.js"
wrapper="$root/ops/ubuntu/script/visible-worker.py"
package="$(realpath -- "$(dirname "$(realpath -- "$0")")/..")"
unit="$package/service/console-mcp-visible-worker.service"
# Trust only a root-owned reviewed Infrastructure package and sealed releases.
# Reject symlinks, shared-writable paths and non-regular source members.
python3 - "$root" "$worker_entry" "$wrapper" "$unit" <<'CHECK'
from pathlib import Path
import stat, sys
root, worker, wrapper, unit = map(Path, sys.argv[1:])
def protected(path, directory=False):
    if not path.is_absolute():
        raise SystemExit('VISIBLE_RELEASE_PATH_INVALID')
    for member in reversed((path, *path.parents)):
        s = member.lstat()
        if s.st_uid != 0 or s.st_mode & 0o022 or stat.S_ISLNK(s.st_mode):
            raise SystemExit('VISIBLE_RELEASE_PATH_UNPROTECTED: '+str(member))
        if member != path or directory:
            if not stat.S_ISDIR(s.st_mode):
                raise SystemExit('VISIBLE_RELEASE_DIRECTORY_REQUIRED: '+str(member))
        elif not stat.S_ISREG(s.st_mode) or s.st_nlink != 1:
            raise SystemExit('VISIBLE_RELEASE_FILE_REQUIRED: '+str(member))
for member in (worker, wrapper, unit, root/'dist/service/visible-browser-session.js',
               root/'ops/ubuntu/config/console-mcp-desktop.tmpfiles',
               root/'ops/ubuntu/systemd/user/console-mcp-visible-edge.service',
               root/'ops/ubuntu/systemd/user/console-mcp-desktop-agent.service'):
    protected(member)
protected(worker.parent.parent/'node_modules', directory=True)
directory = Path('/etc/systemd/system/console-mcp-visible-worker.service.d')
if directory.exists() or directory.is_symlink():
    protected(directory, directory=True)
CHECK
getent group console-mcp-desktop >/dev/null || groupadd --system console-mcp-desktop
id console-mcp-visible >/dev/null 2>&1 || useradd --system --user-group --home-dir /var/lib/console-mcp-visible --shell /usr/sbin/nologin console-mcp-visible
# No worker token, CDP call or child launch is needed for this preflight.
check=$(runuser -u console-mcp-visible -- /usr/bin/env -i \
    BROWSER_MCP_CONSOLE_ROOT="$root" BROWSER_MCP_VISIBLE_WORKER_ENTRY="$worker_entry" \
    /usr/bin/timeout 5 /usr/bin/python3 -I -B "$wrapper" --check-release)
[[ $check == VISIBLE_WORKER_RELEASE_PAIR_PASS ]] || { echo 'VISIBLE_WORKER_RELEASE_PREFLIGHT_FAILED' >&2; exit 1; }
install -d -m 0755 /etc/systemd/system/console-mcp.service.d
printf '[Service]\nSupplementaryGroups=console-mcp-desktop\n' > /etc/systemd/system/console-mcp.service.d/60-desktop-ipc.conf
# Worker receives only its shared worker credential, never Console's bearer/OAuth secrets.
python3 - <<'CONFIG'
from pathlib import Path
import os, grp
entries = dict(line.split('=', 1) for line in Path('/etc/console-mcp/browsing.env').read_text().splitlines() if line and not line.startswith('#') and '=' in line)
token = entries.get('BROWSER_MCP_BROWSER_WORKER_TOKEN', '').strip()
if not token or '\n' in token:
    raise SystemExit('Worker credential missing')
p = Path('/etc/console-mcp/visible-worker.env')
p.write_text('BROWSER_MCP_BROWSER_WORKER_TOKEN=' + token + '\n')
os.chown(p, 0, grp.getgrnam('console-mcp-visible').gr_gid)
os.chmod(p, 0o640)
CONFIG
setfacl -m u:console-mcp-visible:--x /etc/console-mcp
setfacl -m u:console-mcp-visible:--x /home/alex
install -m 0644 "$root/ops/ubuntu/config/console-mcp-desktop.tmpfiles" /etc/tmpfiles.d/console-mcp-desktop.conf
systemd-tmpfiles --create /etc/tmpfiles.d/console-mcp-desktop.conf
install -d -o root -g root -m 0755 /etc/systemd/system/console-mcp-visible-worker.service.d
# Publish one release binding; execute the wrapper directly from the sealed
# Console release. Replace the old recovery drop-in rather than stacking it.
binding_tmp=$(mktemp /etc/systemd/system/console-mcp-visible-worker.service.d/.binding.XXXXXX)
trap 'rm -f -- "$binding_tmp"' EXIT
printf '[Service]\nEnvironment=BROWSER_MCP_VISIBLE_WRAPPER=%s\nEnvironment=BROWSER_MCP_CONSOLE_ROOT=%s\nEnvironment=BROWSER_MCP_VISIBLE_WORKER_ENTRY=%s\n' "$wrapper" "$root" "$worker_entry" > "$binding_tmp"
chmod 0644 "$binding_tmp"
install -o root -g root -m 0644 "$unit" /etc/systemd/system/console-mcp-visible-worker.service
mv -T -- "$binding_tmp" /etc/systemd/system/console-mcp-visible-worker.service.d/99-release-worker.conf
trap - EXIT
install -d -o alex -g alex -m 0755 /home/alex/.config/systemd/user
install -o alex -g alex -m 0644 "$root/ops/ubuntu/systemd/user/console-mcp-visible-edge.service" "$root/ops/ubuntu/systemd/user/console-mcp-desktop-agent.service" /home/alex/.config/systemd/user/
install -d -m 0755 /etc/systemd/system/console-mcp-browser.service.d
python3 - <<'INDEPENDENCE'
from pathlib import Path
p = Path('/etc/systemd/system/console-mcp-browser.service')
s = p.read_text()
if 'Requires=console-mcp.service' in s:
    backup = p.with_suffix('.service.before-visible')
    if not backup.exists():
        backup.write_text(s)
    p.write_text(s.replace('Requires=console-mcp.service', 'Wants=console-mcp.service'))
INDEPENDENCE
systemctl daemon-reload
# Share only review images, never worker state or browser profile data.
install -d -o console-mcp-visible -g console-mcp-visible -m 0700 /var/lib/console-mcp-visible /var/lib/console-mcp-visible/var /var/lib/console-mcp-visible/var/browser
setfacl -m u:console-mcp:--x,u:alex:--x /var/lib/console-mcp-visible /var/lib/console-mcp-visible/var
setfacl -m u:console-mcp:r-x,u:alex:r-x,d:u:console-mcp:r-x,d:u:alex:r-x /var/lib/console-mcp-visible/var/browser
systemctl enable console-mcp-visible-worker.service
systemctl restart console-mcp-visible-worker.service
runuser -u alex -- env XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus systemctl --user daemon-reload
runuser -u alex -- env XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus systemctl --user enable --now console-mcp-visible-edge.service console-mcp-desktop-agent.service
# Desktop IPC group changes take effect on the next separately authorized
# Console restart; never restart the production Console as a side effect here.
systemctl is-active console-mcp.service console-mcp-visible-worker.service console-mcp-browser.service browser-mcp-worker.service
