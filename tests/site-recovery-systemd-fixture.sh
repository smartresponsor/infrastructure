#!/usr/bin/env bash
set -Eeuo pipefail
kind=${1:-Requisite}
[[ "$kind" == Requisite || "$kind" == BindsTo ]]
base=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/systemd/user
mkdir -p "$base"
tag=mcpp-recovery-fixture-$(date +%s)-$$
a=$tag-core.service
b=$tag-relay.service
c=$tag-tunnel.service
cleanup(){ systemctl --user stop "$a" "$b" "$c" >/dev/null 2>&1 || true; rm -f "$base/$a" "$base/$b" "$base/$c"; systemctl --user daemon-reload >/dev/null; }
trap cleanup EXIT
cat > "$base/$a" <<EOF
[Unit]
Wants=$b
StartLimitIntervalSec=60s
StartLimitBurst=6
[Service]
Type=simple
ExecStart=/usr/bin/sleep infinity
Restart=on-failure
RestartSec=1s
EOF
cat > "$base/$b" <<EOF
[Unit]
$kind=$a
After=$a
PartOf=$a
Wants=$c
StartLimitIntervalSec=60s
StartLimitBurst=6
[Service]
Type=simple
ExecStart=/usr/bin/sleep infinity
Restart=on-failure
RestartSec=1s
EOF
cat > "$base/$c" <<EOF
[Unit]
$kind=$b
After=$b
PartOf=$b
StartLimitIntervalSec=60s
StartLimitBurst=6
[Service]
Type=simple
ExecStart=/usr/bin/sleep infinity
Restart=on-failure
RestartSec=1s
EOF
systemctl --user daemon-reload
pid(){ systemctl --user show -p MainPID --value "$1"; }
allup(){ for u in "$a" "$b" "$c"; do systemctl --user is-active --quiet "$u" || return 1; done; }
waitup(){ for i in $(seq 1 30); do allup && return 0; sleep .3; done; systemctl --user show "$a" "$b" "$c" -p ActiveState -p Result -p MainPID; return 1; }
systemctl --user start "$a"; waitup
ap=$(pid "$a"); bp=$(pid "$b"); cp=$(pid "$c")
echo FIXTURE_START_CHAIN_PASS
systemctl --user kill --signal=KILL --kill-whom=main "$a"
sleep 2
waitup
[[ $(pid "$a") != "$ap" && $(pid "$b") != "$bp" && $(pid "$c") != "$cp" ]]
echo FIXTURE_CORE_CRASH_RECOVERY_PASS
ap=$(pid "$a"); bp=$(pid "$b"); cp=$(pid "$c")
systemctl --user kill --signal=KILL --kill-whom=main "$b"
sleep 2; waitup
[[ $(pid "$a") == "$ap" && $(pid "$b") != "$bp" && $(pid "$c") != "$cp" ]]
echo FIXTURE_RELAY_CRASH_RECOVERY_PASS
cp=$(pid "$c"); systemctl --user kill --signal=KILL --kill-whom=main "$c"; sleep 2; waitup; [[ $(pid "$c") != "$cp" ]]
echo FIXTURE_TUNNEL_CRASH_RECOVERY_PASS
systemctl --user stop "$c"; sleep 2; ! systemctl --user is-active --quiet "$c"; systemctl --user is-active --quiet "$b"; echo FIXTURE_INTENTIONAL_CHILD_STOP_PASS
systemctl --user stop "$a"; sleep 2; for u in "$a" "$b" "$c"; do ! systemctl --user is-active --quiet "$u"; done; echo FIXTURE_INTENTIONAL_PARENT_STOP_PASS
if [[ "$kind" == Requisite ]]; then
  if systemctl --user start "$c"; then echo UNEXPECTED_CHILD_START; exit 1; fi
  ! systemctl --user is-active --quiet "$a"; echo FIXTURE_REQUISITE_DOES_NOT_START_PARENT_PASS
fi
systemctl --user start "$a"; waitup; echo FIXTURE_EXPLICIT_START_RESTORES_CHAIN_PASS
ap=$(pid "$a"); bp=$(pid "$b"); cp=$(pid "$c"); systemctl --user restart "$a"; waitup; [[ $(pid "$a") != "$ap" && $(pid "$b") != "$bp" && $(pid "$c") != "$cp" ]]; echo FIXTURE_EXPLICIT_RESTART_CHAIN_PASS
