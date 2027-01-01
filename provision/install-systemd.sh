#!/usr/bin/env bash
set -euo pipefail

# An inherited CDPATH can select a different checkout and pollute stdout.
infrastructure_root="$(CDPATH= cd -- "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# The unit templates are Infrastructure-owned. Configuration remains in the
# explicitly selected Console source tree, independent of the target runtime.
if [[ -z "${CONSOLE_MCP_SOURCE_ROOT:-}" || "${CONSOLE_MCP_SOURCE_ROOT}" != /* ]]; then
  echo 'Set CONSOLE_MCP_SOURCE_ROOT to the absolute reviewed Console source root.' >&2
  exit 1
fi
repository_root="$(CDPATH= cd -- "${CONSOLE_MCP_SOURCE_ROOT}" && pwd -P)"
unit_source="${infrastructure_root}/service/console-mcp.service"
browser_unit_source="${infrastructure_root}/service/console-mcp-browser.service"
watchdog_unit_source="${infrastructure_root}/service/console-mcp-watchdog.service"
watchdog_timer_source="${infrastructure_root}/service/console-mcp-watchdog.timer"
env_example="${repository_root}/ops/ubuntu/config/console-mcp.env.example"
browser_env_example="${repository_root}/ops/ubuntu/config/console-mcp-browser.env.example"
config_dir="/etc/console-mcp"
env_target="${config_dir}/console-mcp.env"
browser_env_target="${config_dir}/browser.env"

deployment_root="${CONSOLE_MCP_ROOT:-${repository_root}}"
workspace_root="${CONSOLE_MCP_WORKSPACE_ROOT:-}"
if [[ -z "${workspace_root}" ]] &&
   ! workspace_root="$(CDPATH= cd -- "${deployment_root}/../.." 2>/dev/null && pwd)"; then
  printf 'Cannot derive CONSOLE_MCP_WORKSPACE_ROOT from deployment checkout %s; set CONSOLE_MCP_WORKSPACE_ROOT explicitly.\n' "${deployment_root}" >&2
  exit 1
fi

render_bootstrap_env() {
  python3 - "${env_example}" "${deployment_root}" "${workspace_root}" <<'BOOTSTRAP_ENV_PY'
import re
import sys
from pathlib import Path

source, deployment, workspace = sys.argv[1:]
values = {"CONSOLE_MCP_ROOT": deployment, "CONSOLE_MCP_WORKSPACE_ROOT": workspace}
# The legacy unit templates use these paths in unquoted systemd directives.
# Until those templates are migrated, refuse syntax that changes parsing.
for name, value in values.items():
    if not re.fullmatch(r"/[A-Za-z0-9_./-]+", value):
        sys.exit(f"{name} must be an absolute path without spaces or systemd metacharacters")

original = Path(source).read_text(encoding="utf-8")
for name, value in values.items():
    original, count = re.subn(rf"^{name}=.*$", lambda _: f"{name}={value}", original, flags=re.M)
    if count != 1:
        sys.exit(f"Expected exactly one {name} in the bootstrap environment template")
sys.stdout.write(original)
BOOTSTRAP_ENV_PY
}

check_only=false
case "$#:${1:-}" in
  0:) printf "%s\n" "Legacy coupled native installation is retired. Use provision/profile-installer.py plan/check with an explicit reviewed manifest (MCPP-39)." >&2; exit 64 ;;
  1:--print-env) render_bootstrap_env; exit ;;
  1:--check) check_only=true ;;
  *) echo "Usage: $0 [--print-env | --check]" >&2; exit 64 ;;
esac


render_unit() {
  python3 - "$1" "$2" "${deployment_root}" "${workspace_root}" "${check_only}" <<'UNIT_PY'
import sys
from pathlib import Path
source, target, root, workspace, preview = sys.argv[1:]
import re
parent = Path(root).parent
def child(directory, name):
 try:
  return next((p for p in directory.iterdir() if p.name.lower() == name and p.is_dir()), None)
 except FileNotFoundError:
  if preview != 'true':
   raise
  # The preview can render a checkout that has not been staged yet.
  return None
looping = child(parent, 'looping')
browsing = child(parent, 'browsing') or (child(looping, 'browsing') if looping else None) or parent / 'browsing'
def systemd_fragment(value):
 if any(ord(char) < 32 or ord(char) == 127 for char in value):
  raise ValueError('Systemd paths must not contain control characters')
 return value.replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%')
replacements = {
 '@@BROWSING_ROOT@@': systemd_fragment(str(browsing)),
 '@@DEPLOYMENT_ROOT@@': systemd_fragment(root),
 '@@WORKSPACE_ROOT@@': systemd_fragment(workspace),
 '@@UNIT_DEPLOYMENT_PATH@@': root,
 '@@UNIT_WORKSPACE_PATH@@': workspace,
}
pattern = '|'.join(re.escape(k) for k in replacements)
template = Path(source).read_text()
markers = set(re.findall(r"@@[A-Za-z_][A-Za-z0-9_]*@@", template))
unknown = markers - replacements.keys()
if unknown:
 raise ValueError(f"Unknown systemd template markers: {', '.join(sorted(unknown))}")
# WorkingDirectory, ExecStart and BindPaths in the core/watchdog units use
# bare path syntax. Do not render an ambiguous path into these directives.
for marker in markers & {'@@UNIT_DEPLOYMENT_PATH@@', '@@UNIT_WORKSPACE_PATH@@'}:
 if not re.fullmatch(r"/[A-Za-z0-9_./-]+", replacements[marker]):
  raise ValueError(f"Invalid unquoted systemd path for {marker}")
text = re.sub(pattern, lambda match: replacements[match.group()], template)
Path(target).write_text(text)
Path(target).chmod(0o644)
UNIT_PY
}
# Render all selected units into private scratch space before changing any
# accounts, ACLs, installed units or service state. Check also covers the
# optional Browsing worker, regardless of this machine's installed config.
bootstrap_env="$(render_bootstrap_env)"
staging_parent=/tmp
if "$check_only"; then
  staging_parent="${TMPDIR:-/tmp}"
fi
staging_dir="$(mktemp -d -- "${staging_parent}/console-mcp-systemd.XXXXXXXX")"
trap 'rm -rf -- "${staging_dir}"' EXIT
unit_sources=("${unit_source}" "${browser_unit_source}" "${watchdog_unit_source}" "${watchdog_timer_source}")
# Compatibility preview always validates all canonical templates. It never installs /var/lib/console-mcp/run or any other state.
unit_sources+=("${infrastructure_root}/service/browser-mcp-worker.service")
for source in "${unit_sources[@]}"; do
  render_unit "${source}" "${staging_dir}/${source##*/}"
done
if "$check_only"; then
  printf 'Console MCP systemd templates and bootstrap environment: OK (not installed).\n'
  exit 0
fi
