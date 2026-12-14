#!/usr/bin/env python3
"""Offline source-selection checks; never install or call a live systemd/CDP."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BROWSER = 'console-mcp-grants-browser.service'
WORKER = 'console-mcp-grants-web-worker.service'


class GrantsInstallerSourceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='grants-installer-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.infra = self.root / 'infrastructure'
        self.console = self.root / 'console'
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        (self.root / 'etc/systemd/system').mkdir(parents=True)
        (self.root / 'etc/console-mcp').mkdir()
        (self.root / 'etc/console-mcp/browsing.env').touch()
        self.worker = self.root / 'browser/playwright-worker/src/worker.js'
        self.worker.parent.mkdir(parents=True)
        self.worker.touch()
        edge = self.root / 'edge'
        edge.touch()
        edge.chmod(0o700)
        (self.console / 'dist/service').mkdir(parents=True)
        (self.console / 'dist/service/grants-browser-session.js').touch()
        (self.console / 'tool').mkdir()
        (self.console / 'tool/grants-routing-preflight.mjs').touch()
        (self.console / 'ops/ubuntu/systemd').mkdir(parents=True)
        shutil.copytree(ROOT / 'provision', self.infra / 'provision')
        shutil.copytree(ROOT / 'service', self.infra / 'service')
        # Rewrite site-absolute paths only inside the disposable fixture.
        for name in ('install-grants-browser.sh', 'install-grants-web-worker.sh'):
            p = self.infra / 'provision' / name
            s = p.read_text().replace('/etc/systemd/system/', str(self.root / 'etc/systemd/system') + '/')
            s = s.replace('/etc/console-mcp/browsing.env', str(self.root / 'etc/console-mcp/browsing.env'))
            s = s.replace('/usr/bin/microsoft-edge-stable', str(edge))
            s = s.replace('/home/alex/smartresponse/mcp/browser-mcp/playwright-worker/src/worker.js', str(self.worker))
            p.write_text(s)
        p = self.infra / 'service' / WORKER
        p.write_text(p.read_text().replace('/home/alex/smartresponse/mcp/browser-mcp/playwright-worker/src/worker.js', str(self.worker)))
        self.log = self.root / 'calls'
        self.env = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ['PATH'],
                        CONSOLE_MCP_SOURCE_ROOT=str(self.console), FIXTURE_LOG=str(self.log),
                        FIXTURE_PYTHON=sys.executable, CDPATH=str(self.root))
        self.mock('curl', '''case "$*" in
  *8797/healthz*) exit 1 ;;
  *9223/json/version*) printf '%s' '{"webSocketDebuggerUrl":"ws://127.0.0.1:9223/devtools/browser/a"}' ;;
  *9224/json/version*) printf '%s' '{"webSocketDebuggerUrl":"ws://127.0.0.1:9224/devtools/browser/b"}' ;;
  *9230/json/version*) printf '%s' '{"webSocketDebuggerUrl":"ws://127.0.0.1:9230/devtools/browser/c"}' ;;
  *) exit 97 ;;
esac''')
        self.mock('python3', '''if [ "$1" = "-" ]; then cat >/dev/null; exit 1; fi
exec "$FIXTURE_PYTHON" "$@"''')
        self.mock('systemd-analyze', '''[ "$1" = verify ] && [ -f "$2" ] || exit 97
printf 'verify %s\n' "$2" >> "$FIXTURE_LOG"''')
        self.mock('systemctl', '''case "$1" in show|is-active) printf 'active\n';; *) exit 97;; esac''')
        self.mock('node', '''printf 'node %s\n' "$*" >> "$FIXTURE_LOG"
case "$1" in --check|--experimental-strip-types) [ -f "$2" ];; *) exit 97;; esac''')
        for name in ('install', 'useradd', 'setfacl', 'runuser', 'sudo', 'chmod'):
            self.mock(name, 'printf "FORBIDDEN %s\\n" "$0" >> "$FIXTURE_LOG"; exit 97')

    def mock(self, name, body):
        p = self.bin / name
        p.write_text('#!/bin/sh\n' + body + '\n')
        p.chmod(0o700)

    def run_installer(self, name, *args, source=None):
        env = dict(self.env)
        if source is not None:
            env['CONSOLE_MCP_SOURCE_ROOT'] = source
        return subprocess.run(['bash', str(self.infra / 'provision' / name), *args],
                              env=env, capture_output=True, text=True, timeout=10)

    def test_canonical_browser_preview(self):
        r = self.run_installer('install-grants-browser.sh', '--check')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('GRANTS_INSTALL_PREFLIGHT_OK', r.stdout)
        self.assertIn(str(self.infra / 'service' / BROWSER), self.log.read_text())

    def test_canonical_worker_preview(self):
        r = self.run_installer('install-grants-web-worker.sh', '--check')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('GRANTS_WEB_WORKER_PREFLIGHT_OK', r.stdout)
        evidence = self.log.read_text()
        self.assertIn('verify ' + str(self.infra / 'service' / WORKER), evidence)
        self.assertIn('node --check ' + str(self.worker), evidence)
        self.assertIn(str(self.console / 'tool/grants-routing-preflight.mjs'), evidence)
        self.assertNotIn('FORBIDDEN', evidence)

    def test_missing_source_and_extra_args(self):
        for value in ('', 'relative'):
            r = self.run_installer('install-grants-web-worker.sh', '--check', source=value)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn('Set CONSOLE_MCP_SOURCE_ROOT', r.stderr)
        r = self.run_installer('install-grants-web-worker.sh', '--check', 'extra')
        self.assertEqual(r.returncode, 2)
        self.assertFalse(self.log.exists())

    def test_missing_canonical_unit_no_console_fallback(self):
        for name, unit in (('install-grants-browser.sh', BROWSER), ('install-grants-web-worker.sh', WORKER)):
            path = self.infra / 'service' / unit
            shutil.copy2(path, self.console / 'ops/ubuntu/systemd' / unit)
            path.unlink()
            r = self.run_installer(name, '--check')
            self.assertNotEqual(r.returncode, 0)
        self.assertFalse(self.log.exists())

    def test_worker_entrypoint_mismatch(self):
        p = self.infra / 'service' / WORKER
        p.write_text(p.read_text().replace(str(self.worker), str(self.worker) + '.other'))
        r = self.run_installer('install-grants-web-worker.sh', '--check')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('Worker entrypoint differs', r.stderr)
        self.assertFalse(self.log.exists())

    def test_status_does_not_require_source(self):
        r = self.run_installer('install-grants-web-worker.sh', '--status', source='')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('GRANTS_SEMANTIC_WORKER_NOT_READY', r.stdout)
        self.assertFalse(self.log.exists())


if __name__ == '__main__':
    unittest.main()
