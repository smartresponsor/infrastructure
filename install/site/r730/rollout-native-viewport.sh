#!/usr/bin/env bash
# Run as the existing Ubuntu SSH operator on Control, between browser workflows.
set -Eeuo pipefail
[[ $(hostname) == control && $(id -u) != 0 ]]
D=/home/ubuntu/mcpp-native-viewport-480a55d5
U=4e9cefd6a7c02d5f863517876e92ce248bd4f0f1d96a1fe2c22a9efb5c880099
R=5ad3b39c5fe8aaa5084844120ff0386a965c681c9c69006177185bb1cd2fae36
C=ffed076e65c82debbb8f731a7e26d5f0b0594e277665002192543fc5ec54ed21
NODES=(100.88.196.74 100.73.250.107 100.67.67.64 100.82.250.126)
OLD=/opt/console-mcp-deploy/releases/b73d54a47c50c2c36ef81b5ef152325def92d717
UPDATED=()
sshnode(){ ssh -o BatchMode=yes -o ConnectTimeout=8 -o StrictHostKeyChecking=yes "ubuntu@$1" "$2" </dev/null; }
sudo -n true
# Preflight all owner SSH and sudo routes and pin scripts before any service change.
for h in "${NODES[@]}";do
 sshnode "$h" "set -e; test \"\$(systemctl show console-mcp.service -p WorkingDirectory --value)\" = '$OLD'; sudo -n true; sudo -n install -o root -g root -m700 '$D/upgrade-native-viewport-node.sh' /usr/local/sbin/mcpp-native-viewport-node; sudo -n install -o root -g root -m700 '$D/rollback-native-viewport-node.sh' /usr/local/sbin/mcpp-native-viewport-rollback; printf '%s  %s\\n' '$U' /usr/local/sbin/mcpp-native-viewport-node '$R' /usr/local/sbin/mcpp-native-viewport-rollback | sudo -n sha256sum -c -"
done
sudo -n install -o root -g root -m700 "$D/upgrade-control-viewport.sh" /usr/local/sbin/mcpp-control-viewport
printf '%s  %s\n' "$C" /usr/local/sbin/mcpp-control-viewport | sudo -n sha256sum -c -
rollback(){
 rc=$?; trap - EXIT; if ((rc)); then
  echo COORDINATED_VIEWPORT_ROLLBACK_BEGIN
  for ((i=${#UPDATED[@]}-1;i>=0;i--));do
   h=${UPDATED[i]}
   sshnode "$h" "printf '%s  %s\\n' '$R' /usr/local/sbin/mcpp-native-viewport-rollback | sudo -n sha256sum -c - && sudo -n /usr/local/sbin/mcpp-native-viewport-rollback" || echo "NODE_ROLLBACK_NEEDS_ATTENTION=$h"
  done
  echo COORDINATED_VIEWPORT_ROLLBACK_END
 fi;exit "$rc"
}
trap rollback EXIT
for h in "${NODES[@]}";do
 printf 'UPGRADE_NODE=%s\n' "$h"
 sshnode "$h" "sudo -n /usr/local/sbin/mcpp-native-viewport-node '$D'"
 UPDATED+=("$h")
done
sudo -n /usr/local/sbin/mcpp-control-viewport "$D"
echo ALL_NATIVE_VIEWPORT_ATOMICS_READY
