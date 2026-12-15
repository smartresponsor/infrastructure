import assert from 'node:assert/strict';
import test from 'node:test';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, mkdirSync, copyFileSync, writeFileSync, symlinkSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

test('fleet requires exact structured scanner evidence, explicit scope and nonempty coverage', {skip:process.platform!=='linux',timeout:60000}, () => {
  const root=mkdtempSync(join(tmpdir(),'scanner-fleet-fixture-'));
  try {
    const scripts=join(root,'scanner'),fleet=join(root,'fleet'),repo=join(fleet,'repo'),empty=join(root,'empty'),outside=join(root,'outside');
    for (const p of [scripts,fleet,repo,empty,outside]) mkdirSync(p);
    const script=join(scripts,'security-scan-fleet.ps1');
    copyFileSync(fileURLToPath(new URL('./security-scan-fleet.ps1',import.meta.url)),script);
    for (const p of [repo,outside]) {
      for (const args of [['init','-q'],['remote','add','origin','https://github.com/smartresponsor/'+(p===repo?'fixture':'outside')+'.git']]) {
        const g=spawnSync('git',args,{cwd:p,encoding:'utf8'});assert.equal(g.status,0,g.stderr);
      }
    }
    symlinkSync(outside,join(fleet,'outside-link'),'dir');
    writeFileSync(join(scripts,'security-scan.ps1'),`param([string]$Repository,[switch]$NoHistory)
$mode=$env:FIXTURE_RECEIPT
if ($mode -eq 'invalid') { Write-Output 'not json'; exit 0 }
$r=[ordered]@{repository=$Repository;ok=$true;gitleaks=@{ok=$true;status='GITLEAKS_PASS';git_preflight=$true;history_observed=(-not $NoHistory)};semgrep=@{ok=$true;observed=$true;scanned_count=1;error_count=0;finding_count=0}}
switch ($mode) {
  'wrong-repo' {$r.repository='wrong'}
  'no-history' {$r.gitleaks.history_observed=$false}
  'no-scan' {$r.semgrep.scanned_count=0}
  'finding' {$r.semgrep.finding_count=1}
  'child-denial' {$r.ok=$false}
  'wrong-type' {$r.ok='true'}
}
$r | ConvertTo-Json -Depth 6 -Compress
if ($mode -eq 'nonzero') { exit 1 }
exit 0
`);
    const run=(mode,scope=fleet,args=[])=>spawnSync('pwsh',['-NoProfile','-NonInteractive','-File',script,'-Root',scope,...args],{
      encoding:'utf8',timeout:12000,env:{...process.env,FIXTURE_RECEIPT:mode}});
    for(const [mode,expected] of [['valid',0],['invalid',1],['wrong-repo',1],['no-history',1],['no-scan',1],['finding',1],['child-denial',1],['wrong-type',1],['nonzero',1]]) {
      const r=run(mode);assert.equal(r.status,expected,r.error?.message||r.stderr||r.stdout);
      const v=JSON.parse(r.stdout);assert.equal(v.repository_count,1);assert.equal(v.ok,expected===0);
      assert.equal(v.results[0].repository,repo);
      assert.equal(v.results[0].ok,expected===0);
    }
    const noHistory=run('valid',fleet,['-NoHistory']);assert.equal(noHistory.status,0,noHistory.stderr);
    for(const [scope,reason] of [[empty,/SECURITY_FLEET_NO_REPOSITORIES/],['relative',/explicit absolute fleet directory/]]) {
      const r=run('valid',scope);assert.notEqual(r.status,0);assert.match(r.stderr,reason);assert.equal(r.stdout,'');
    }
  } finally { rmSync(root,{recursive:true,force:true}); }
});
