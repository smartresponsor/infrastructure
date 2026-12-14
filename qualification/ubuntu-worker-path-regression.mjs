import assert from 'node:assert/strict';
import { cpSync, mkdtempSync, existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { delimiter, join } from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath, pathToFileURL } from 'node:url';

// Execute the renderer and rootless checks, never install or call systemctl.
const script = readFileSync(new URL('../provision/install-systemd.sh', import.meta.url), 'utf8');
assert.match(script, /\/var\/lib\/console-mcp\/run/);
const renderer = script.match(/<<'UNIT_PY'\n([\s\S]*?)\nUNIT_PY/)[1];
const consoleSource = process.env.CONSOLE_MCP_SOURCE_ROOT;
assert.ok(consoleSource?.startsWith('/'), 'Set CONSOLE_MCP_SOURCE_ROOT to reviewed Console source');
const fixture = mkdtempSync(join(tmpdir(), 'worker-render-'));
const systemdFragment = value => value.replaceAll('\\', '\\\\').replaceAll('"', '\\"').replaceAll('%', '%%');
try {
  const workspace = join(fixture, 'workspace with spaces % "quoted" \\ path');
  const parent = join(workspace, 'mcp');
  const root = join(parent, 'console-mcp');
  const nested = join(parent, 'Looping', 'Browsing');
  mkdirSync(root, { recursive: true });
  mkdirSync(nested, { recursive: true });
  const output = join(fixture, 'worker.service');
  const templatePath = join(root, 'worker template #1.service');
  cpSync(fileURLToPath(new URL('../service/browser-mcp-worker.service', import.meta.url)), templatePath);
  const template = pathToFileURL(templatePath);
  for (const standalone of [false, true]) {
    if (standalone) mkdirSync(join(parent, 'browsing'));
    const result = spawnSync('python3', ['-c', renderer, fileURLToPath(template), output, root, workspace, 'false'], { encoding: 'utf8' });
    assert.equal(result.status, 0, result.stderr);
    const rendered = readFileSync(output, 'utf8');
    const browsing = standalone ? join(parent, 'browsing') : nested;
    assert.ok(rendered.includes(`ExecStart=/usr/bin/node "${systemdFragment(browsing)}/playwright-worker/src/worker.js"`));
    assert.ok(rendered.includes(`BindReadOnlyPaths="${systemdFragment(workspace)}/var/artifacts/uploads"`));
    assert.ok(rendered.includes(`NoExecPaths="${systemdFragment(workspace)}/var/artifacts/uploads"`));
    assert.match(rendered, /NoNewPrivileges=true/);
    assert.match(rendered, /ProtectSystem=strict/);
    // The guarded executor may place this fixture under the host's home.
    assert.doesNotMatch(rendered.replaceAll(systemdFragment(fixture), '<fixture>'), /\/home\/alex/);
    assert.doesNotMatch(rendered, /@@[A-Z_]+@@/);
  }
  const browserTemplate = fileURLToPath(new URL('../service/console-mcp-browser.service', import.meta.url));
  const renderBrowser = (source, target) => spawnSync('python3', ['-c', renderer, source, target, root, workspace, 'false'],
    { encoding: 'utf8' });
  const browserUnit = join(fixture, 'console-mcp-browser.service');
  const browser = renderBrowser(browserTemplate, browserUnit);
  assert.equal(browser.status, 0, browser.stderr);
  const installedBrowserUnit = readFileSync(browserUnit, 'utf8');
  assert.ok(installedBrowserUnit.includes(`ExecStart="${systemdFragment(root)}/ops/ubuntu/script/run-browser.sh"`));
  for (const directive of ['ReadWritePaths', 'NoExecPaths']) {
    assert.ok(installedBrowserUnit.includes(`${directive}="${systemdFragment(workspace)}/var/artifacts/uploads"`));
  }
  assert.match(installedBrowserUnit, /^User=console-mcp$/m);
  assert.match(installedBrowserUnit, /^Group=console-mcp$/m);
  assert.match(installedBrowserUnit, /^AppArmorProfile=msedge$/m);
  assert.match(installedBrowserUnit, /^ProtectSystem=strict$/m);
  assert.match(installedBrowserUnit, /^NoNewPrivileges=yes$/m);
  assert.doesNotMatch(installedBrowserUnit.replaceAll(systemdFragment(fixture), '<fixture>'), /\/home\/alex/);
  assert.doesNotMatch(installedBrowserUnit, /@@[A-Z_]+@@/);

  const badTemplate = join(fixture, 'unknown-marker.service');
  const refusedUnit = join(fixture, 'refused.service');
  writeFileSync(badTemplate, readFileSync(browserTemplate, 'utf8').replace('@@DEPLOYMENT_ROOT@@', '@@UNKNOWN_ROOT@@'));
  const refused = renderBrowser(badTemplate, refusedUnit);
  assert.notEqual(refused.status, 0);
  assert.match(refused.stderr, /Unknown systemd template markers: @@UNKNOWN_ROOT@@/);
  assert.equal(existsSync(refusedUnit), false);
  console.log('Ubuntu browser unit: PASS (portable paths, unchanged confinement, unknown-marker refusal)');

  const strictRoot = join(fixture, 'unit-deployment');
  const strictWorkspace = join(fixture, 'unit-workspace');
  mkdirSync(strictRoot);
  mkdirSync(strictWorkspace);
  const renderStrictUnit = (source, target, deployment = strictRoot) =>
    spawnSync('python3', ['-c', renderer, source, target, deployment, strictWorkspace, 'false'], { encoding: 'utf8' });
  for (const name of ['console-mcp.service', 'console-mcp-watchdog.service']) {
    const source = fileURLToPath(new URL(`../service/${name}`, import.meta.url));
    assert.match(readFileSync(source, 'utf8'), /BindPaths=\/var\/lib\/console-mcp\/run:@@UNIT_DEPLOYMENT_PATH@@\/var\/run/);
    const output = join(fixture, name);
    const result = renderStrictUnit(source, output);
    assert.equal(result.status, 0, result.stderr);
    const rendered = readFileSync(output, 'utf8');
    assert.ok(rendered.includes(`WorkingDirectory=${strictRoot}\n`));
    for (const state of ['run', 'log', 'transcript']) {
      assert.ok(rendered.includes(`/var/lib/console-mcp/${state}:${strictRoot}/var/${state}`));
    }
    if (name === 'console-mcp.service') {
      assert.ok(rendered.includes(`ExecStart=/usr/bin/node --enable-source-maps ${strictRoot}/dist/index.js`));
      assert.ok(rendered.includes(`ReadWritePaths=${strictWorkspace} /var/lib/console-mcp`));
      assert.match(rendered, /^User=console-mcp$/m);
    } else {
      assert.ok(rendered.includes(`ExecStart=${strictRoot}/ops/ubuntu/script/watchdog.sh`));
      assert.match(rendered, /^User=root$/m);
      assert.match(rendered, /^CapabilityBoundingSet=CAP_SYS_ADMIN CAP_SETUID CAP_SETGID CAP_SYS_RESOURCE$/m);
    }
    assert.match(rendered, /^ProtectSystem=strict$/m);
    assert.match(rendered, /^NoNewPrivileges=true$/m);
    assert.doesNotMatch(rendered, /@@[A-Z_]+@@/);

    const invalidTarget = join(fixture, `invalid-${name}`);
    const denied = renderStrictUnit(source, invalidTarget, strictRoot + ' invalid');
    assert.notEqual(denied.status, 0);
    assert.match(denied.stderr, /Invalid unquoted systemd path/);
    assert.equal(existsSync(invalidTarget), false);
  }
  console.log('Ubuntu core and watchdog units: PASS (configured paths, hardening, invalid-path refusal)');

  // The public preview must select both roots without touching /etc or systemd.
  const installer = fileURLToPath(new URL('../provision/install-systemd.sh', import.meta.url));
  const envTemplate = readFileSync(join(consoleSource, 'ops/ubuntu/config/console-mcp.env.example'), 'utf8');
  const alternate = { CONSOLE_MCP_ROOT: '/opt/fixture-checkout', CONSOLE_MCP_WORKSPACE_ROOT: '/srv/fixture-workspace' };
  const missingSource = spawnSync('bash', [installer, '--print-env'], { encoding: 'utf8', env: { ...process.env, ...alternate, CONSOLE_MCP_SOURCE_ROOT: '' } });
  assert.notEqual(missingSource.status, 0);
  assert.match(missingSource.stderr, /Set CONSOLE_MCP_SOURCE_ROOT/);
  assert.equal(missingSource.stdout, '');
  const renderEnv = (selected) => spawnSync('bash', [installer, '--print-env'], {
    encoding: 'utf8', env: { ...process.env, ...selected },
  });
  const preview = renderEnv(alternate);
  assert.equal(preview.status, 0, preview.stderr);
  assert.equal(preview.stdout, envTemplate
    .replace(/^CONSOLE_MCP_ROOT=.*$/m, `CONSOLE_MCP_ROOT=${alternate.CONSOLE_MCP_ROOT}`)
    .replace(/^CONSOLE_MCP_WORKSPACE_ROOT=.*$/m, `CONSOLE_MCP_WORKSPACE_ROOT=${alternate.CONSOLE_MCP_WORKSPACE_ROOT}`));
  for (const value of ['relative/path', '/opt/unsupported path', '/opt/bad%name', '/opt/bad\nname']) {
    const denied = renderEnv({ ...alternate, CONSOLE_MCP_ROOT: value });
    assert.notEqual(denied.status, 0);
    assert.equal(denied.stdout, '');
  }
  console.log('Ubuntu bootstrap environment: PASS (selected roots only; no install)');
  const copiedInfra = join(fixture, 'check-infrastructure');
  const copiedConsole = join(fixture, 'check-console');
  const copiedOps = join(copiedConsole, 'ops', 'ubuntu');
  const scratch = join(fixture, 'check-scratch');
  const sentinels = join(fixture, 'host-command-sentinels');
  mkdirSync(copiedOps, { recursive: true });
  mkdirSync(scratch);
  mkdirSync(sentinels);
  mkdirSync(copiedInfra);
  for (const dir of ['provision', 'service']) {
    cpSync(fileURLToPath(new URL(`../${dir}`, import.meta.url)), join(copiedInfra, dir), { recursive: true });
  }
  cpSync(join(consoleSource, 'ops/ubuntu/config'), join(copiedOps, 'config'), { recursive: true });
  assert.equal(existsSync(join(copiedOps, 'systemd')), false);
  const hostCall = join(fixture, 'unexpected-host-command');
  for (const command of ['id', 'useradd', 'setfacl', 'systemctl', 'install', 'runuser', 'chmod']) {
    writeFileSync(join(sentinels, command), '#!/bin/sh\nprintf bad >"$HOST_CALL"\nexit 97\n', { mode: 0o755 });
  }
  // Honor the caller's relative script path, not Bash's inherited CDPATH.
  const decoy = join(fixture, 'cdpath-decoy');
  mkdirSync(join(decoy, 'provision'), { recursive: true });
  const check = (root = strictRoot) => spawnSync('bash', ['provision/install-systemd.sh', '--check'], {
    cwd: copiedInfra, encoding: 'utf8',
    env: { ...process.env, CONSOLE_MCP_SOURCE_ROOT: copiedConsole, CONSOLE_MCP_ROOT: root, CONSOLE_MCP_WORKSPACE_ROOT: strictWorkspace,
      CDPATH: decoy, PATH: sentinels + delimiter + process.env.PATH, TMPDIR: scratch, HOST_CALL: hostCall },
  });
  const validCheck = check();
  assert.equal(validCheck.status, 0, validCheck.stderr);
  assert.match(validCheck.stdout, /OK \(not installed\)/);
  const future = join(fixture, 'future-deployment');
  const unstaged = check(join(future, 'console-mcp'));
  assert.equal(unstaged.status, 0, unstaged.stderr);
  assert.match(unstaged.stdout, /OK \(not installed\)/);
  assert.equal(existsSync(future), false);
  const missingWorkspace = renderEnv({
    CONSOLE_MCP_ROOT: join(future, 'console-mcp'),
    CONSOLE_MCP_WORKSPACE_ROOT: '',
  });
  assert.equal(missingWorkspace.status, 1);
  assert.match(missingWorkspace.stderr, /Cannot derive CONSOLE_MCP_WORKSPACE_ROOT.*set CONSOLE_MCP_WORKSPACE_ROOT explicitly/);
  assert.equal(missingWorkspace.stdout, '');
  const notInstalling = renderStrictUnit(join(copiedInfra, 'service', 'console-mcp.service'),
    join(fixture, 'no-install.service'), join(future, 'console-mcp'));
  assert.equal(notInstalling.status, 1);
  assert.match(notInstalling.stderr, /FileNotFoundError/);

  const lastTemplate = join(copiedInfra, 'service', 'browser-mcp-worker.service');
  writeFileSync(lastTemplate, readFileSync(lastTemplate, 'utf8') + '\n@@BROKEN_OPTIONAL_MARKER@@\n');
  const badCheck = check();
  assert.notEqual(badCheck.status, 0);
  assert.match(badCheck.stderr, /Unknown systemd template markers: @@BROKEN_OPTIONAL_MARKER@@/);
  // No implicit fallback to a stale Console unit copy.
  mkdirSync(join(copiedOps, 'systemd'));
  cpSync(fileURLToPath(new URL('../service/browser-mcp-worker.service', import.meta.url)), join(copiedOps, 'systemd', 'browser-mcp-worker.service'));
  rmSync(lastTemplate);
  const absent = check();
  assert.notEqual(absent.status, 0);
  assert.match(absent.stderr, /FileNotFoundError/);
  assert.equal(existsSync(hostCall), false);
  assert.deepEqual(readdirSync(scratch), []);
  console.log('Ubuntu installer preflight: PASS (no privileged commands, late template refused, scratch removed)');
  console.log('Ubuntu worker renderer: PASS (escaped special paths, nested and standalone precedence, portable roots, hardening)');
} finally { rmSync(fixture, { recursive: true, force: true }); }
