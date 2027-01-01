#!/bin/sh
# Wait for a local MCP HTTP listener; authentication and catalog remain tunnel checks.
set -eu
[ "$#" -eq 1 ] || exit 64
case "$1" in ''|*[!0-9]*) exit 64;; esac
[ "${#1}" -le 5 ] && [ "$1" -ge 1024 ] && [ "$1" -le 65535 ] || exit 64
n=0
while [ "$n" -lt 30 ]; do
  code=$(/usr/bin/curl --noproxy '*' --connect-timeout 1 --max-time 2 --silent --output /dev/null --write-out '%{http_code}' "http://127.0.0.1:$1/mcp" 2>/dev/null) || code=
  case "$code" in 404|405) exit 0;; esac
  n=$((n+1))
  sleep 1
done
echo "MCP loopback listener not ready on port $1" >&2
exit 1
