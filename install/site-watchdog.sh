#!/usr/bin/env bash
# Independent Watchdog installer. The caller supplies the pinned Watchdog
# release files and the site's explicit non-secret service inventory.
set -Eeuo pipefail
umask 077
[[ $(id -u) -eq 0 && $# -eq 2 ]] || { echo 'USAGE: root install-site-watchdog.sh SOURCE_DIR SITE_JSON'; exit 1; }
src=$1
site=$2
R=/opt/mcp-watchdog
C=/etc/mcp-watchdog
S=/etc/systemd/system/mcp-site-watchdog.service
T=/etc/systemd/system/mcp-site-watchdog.timer
for p in "$R" "$C" "$S" "$T"; do
  [[ ! -e "$p" && ! -L "$p" ]] || { echo "EXISTING_PATH:$p"; exit 1; }
done
! getent passwd mcp-watchdog >/dev/null || { echo EXISTING_WATCHDOG_USER; exit 1; }
! getent group mcp-watchdog >/dev/null || { echo EXISTING_WATCHDOG_GROUP; exit 1; }
for u in mcp-site-watchdog.service mcp-site-watchdog.timer; do
  [[ $(systemctl show "$u" -p LoadState --value) == not-found ]] || { echo "EXISTING_UNIT:$u"; exit 1; }
done
# A new default-disabled profile must never stop or reinterpret a live broker.
for u in console-mcp-release-broker.service; do
  [[ $(systemctl show "$u" -p ActiveState --value) == inactive ]] || { echo BROKER_EXISTING_STATE_REVIEW; exit 1; }
  case "$(systemctl show "$u" -p UnitFileState --value)" in enabled|enabled-runtime) echo BROKER_EXISTING_STATE_REVIEW; exit 1;; esac
done
tmp=$(mktemp -d /opt/.mcp-watchdog-install.XXXXXX)
committed=0
created=0
new_user=0
new_group=0
cleanup(){
  local rc=$?
  trap - EXIT
  if (( created && ! committed )); then
    systemctl disable --now mcp-site-watchdog.timer >/dev/null 2>&1 || true
    systemctl stop mcp-site-watchdog.service >/dev/null 2>&1 || true
    rm -f "$S" "$T"
    rm -rf "$R" "$C"
    systemctl daemon-reload
  fi
  if (( ! committed )); then
    if (( new_user )); then userdel mcp-watchdog || true; fi
    if (( new_group )); then getent group mcp-watchdog >/dev/null && groupdel mcp-watchdog || true; fi
  fi
  rm -rf "$tmp"
  exit "$rc"
}
trap cleanup EXIT
for p in site-watchdog.py systemd/mcp-site-watchdog.service systemd/mcp-site-watchdog.timer; do
  [[ -f "$src/$p" && ! -L "$src/$p" && $(stat -c %s "$src/$p") -lt 65536 ]] || exit 1
  install -m 600 "$src/$p" "$tmp/${p##*/}"
done
[[ -f "$site" && ! -L "$site" && $(stat -c %s "$site") -lt 65536 ]] || exit 1
install -m 600 "$site" "$tmp/site.json"
(
  cd "$tmp"
  sha256sum -c --quiet <<'EOF'
8e66bd16cb4375311202b3a1b281876f899eac7aacbbaf93e05e0e87ac13333a  site-watchdog.py
aeece4faebbd0e8d6701298df3c5031ef301995260182d78b58fb43c9ff69636  mcp-site-watchdog.service
e367319e44a9129cbb28c390e0846f3c94edddba64bd7f46b5bf74efcd3be3f4  mcp-site-watchdog.timer
EOF
)
echo WATCHDOG_PINNED_SOURCE_PASS
# Check the root-copied site manifest and live health before installing units.
python3 -I -B - "$tmp" <<'PY'
import sys,importlib.util,pathlib,json,datetime
base=pathlib.Path(sys.argv[1])
spec=importlib.util.spec_from_file_location("w",base/"site-watchdog.py")
w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
rows=w.validate_site(w.protected_json(base/"site.json"))
mode={"version":1,"desired":"disabled","actor":"site-install","changed_at":datetime.datetime.now(datetime.timezone.utc).isoformat()}
status=w.report(rows,mode)
assert status["status"]=="HEALTHY",status
(base/"broker-mode.json").write_text(json.dumps(mode)+"\n")
print("WATCHDOG_SITE_BASELINE_PASS",len(rows))
PY
groupadd --system mcp-watchdog
new_group=1
useradd --system --gid mcp-watchdog --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin mcp-watchdog
new_user=1
[[ $(id -Gn mcp-watchdog) == mcp-watchdog ]]
created=1
install -d -o root -g root -m 755 "$R" "$C"
install -o root -g root -m 644 "$tmp/site-watchdog.py" "$R/site-watchdog.py"
install -o root -g root -m 644 "$tmp/site.json" "$C/site.json"
install -o root -g root -m 644 "$tmp/broker-mode.json" "$C/broker-mode.json"
install -o root -g root -m 644 "$tmp/mcp-site-watchdog.service" "$S"
install -o root -g root -m 644 "$tmp/mcp-site-watchdog.timer" "$T"
systemd-analyze verify "$S" "$T"
systemctl daemon-reload
systemctl reset-failed mcp-site-watchdog.service || true
systemctl start mcp-site-watchdog.service
systemctl enable --now mcp-site-watchdog.timer
systemctl is-enabled --quiet mcp-site-watchdog.timer
systemctl is-active --quiet mcp-site-watchdog.timer
python3 -I -B "$R/site-watchdog.py" broker-status
echo WATCHDOG_ACTIVE_BROKER_DEFAULT_DISABLED
committed=1
