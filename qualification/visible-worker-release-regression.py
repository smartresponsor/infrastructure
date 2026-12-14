#!/usr/bin/python3
"""Offline checks only; never execute the privileged installation branch."""
import ast
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
INSTALLER=ROOT/'provision/install-visible-runtime.sh'
UNIT=ROOT/'service/console-mcp-visible-worker.service'

class ReleaseProvision(unittest.TestCase):
    def test_installer_boundary(self):
        source=INSTALLER.read_text()
        subprocess.run(['bash','-n',str(INSTALLER)],check=True)
        for value in ('root="$base/releases/$1"',
                      'worker_entry="$base/browsing-releases/$1/$2/playwright-worker/src/worker.js"',
                      'wrapper="$root/ops/ubuntu/script/visible-worker.py"',
                      'BROWSER_MCP_VISIBLE_WRAPPER=%s',
                      'BROWSER_MCP_CONSOLE_ROOT=%s',
                      'BROWSER_MCP_VISIBLE_WORKER_ENTRY=%s',
                      '--check-release','VISIBLE_WORKER_RELEASE_PAIR_PASS',
                      '99-release-worker.conf'):
            self.assertIn(value,source)
        for legacy in ('/smartresponse/mcp/', 'setfacl -R', 'renameat2',
                       'visible-runtime-dist-before', 'systemctl restart console-mcp.service'):
            self.assertNotIn(legacy,source)
        self.assertLess(source.index('[[ $check == VISIBLE_WORKER_RELEASE_PAIR_PASS ]]'),
                        source.index('mv -T -- "$binding_tmp"'))

    def test_canonical_user_unit_sources(self):
        source=INSTALLER.read_text()
        self.assertNotIn('ops/ubuntu/systemd/user',source)
        for variable, name in (('edge_unit','console-mcp-visible-edge.service'),
                               ('agent_unit','console-mcp-desktop-agent.service')):
            self.assertIn(f'{variable}="$package/service/user/{name}"',source)
            self.assertIn(f'"${variable}"',source)
            unit=ROOT/'service/user'/name
            self.assertTrue(unit.is_file())
            self.assertFalse((ROOT/'service'/name).exists())
            self.assertIn('PartOf=graphical-session.target',unit.read_text())
        # Both units must pass the existing root custody check before install.
        check=source.split("<<'CHECK'\n",1)[1].split('\nCHECK\n',1)[0]
        tree=ast.parse(check)
        loop=next(n for n in tree.body if isinstance(n,ast.For))
        self.assertIn('edge_unit',ast.unparse(loop.iter))
        self.assertIn('agent_unit',ast.unparse(loop.iter))
        self.assertEqual(ast.unparse(loop.body[0]),'protected(member)')
        self.assertIn('install -o alex -g alex -m 0644 "$edge_unit" "$agent_unit"',source)

    def test_unit_isolated(self):
        source=UNIT.read_text()
        self.assertIn('ExecStart=/usr/bin/python3 -I -B ${BROWSER_MCP_VISIBLE_WRAPPER}',source)
        self.assertIn('User=console-mcp-visible',source)
        self.assertIn('SupplementaryGroups=console-mcp-desktop\n',source)
        self.assertNotIn('smartresponse',source)
        for setting in ('ProtectHome=read-only','ProtectSystem=strict',
                        'IPAddressDeny=any','IPAddressAllow=localhost',
                        'NoNewPrivileges=true','UMask=0077'):
            self.assertIn(setting,source)

    def test_nonroot_denied_before_install(self):
        if os.geteuid()==0:
            self.skipTest('nonroot fixture only')
        result=subprocess.run(['bash',str(INSTALLER)],capture_output=True,text=True)
        self.assertEqual(result.returncode,77)

    def test_custody_rejects_unsafe_entries(self):
        source=INSTALLER.read_text().split("<<'CHECK'\n",1)[1].split('\nCHECK\n',1)[0]
        tree=ast.parse(source)
        function=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='protected')
        namespace={'stat':stat}
        exec(compile(ast.Module(body=[function],type_ignores=[]),'<fixture>','exec'),namespace)
        protected=namespace['protected']
        # Real filesystem modes and symlinks; model only root ownership and
        # trusted ancestors for a disposable nonroot fixture.
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp); target=base/'file'; target.write_text('fixture')
            original=Path.lstat
            def metadata(path):
                s=original(path)
                mode=s.st_mode if path==base or base in path.parents else (s.st_mode & ~0o022)
                return SimpleNamespace(st_uid=0,st_mode=mode,st_nlink=s.st_nlink)
            with patch.object(Path,'lstat',metadata):
                protected(target)
                target.chmod(0o666)
                with self.assertRaisesRegex(SystemExit,'UNPROTECTED'): protected(target)
                target.chmod(0o600)
                alias=base/'alias';alias.symlink_to(target)
                with self.assertRaisesRegex(SystemExit,'UNPROTECTED'): protected(alias)
                linked=base/'linked';os.link(target,linked)
                with self.assertRaisesRegex(SystemExit,'FILE_REQUIRED'): protected(target)

if __name__=='__main__':
    unittest.main(verbosity=2)
