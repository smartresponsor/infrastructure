import assert from 'node:assert/strict';
import test from 'node:test';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {mkdtempSync,mkdirSync,writeFileSync,rmSync} from 'node:fs';
import {join} from 'node:path';

test('security scanner refuses false-green history receipts', {skip:process.platform!=='linux',timeout:30000}, () => {
  const root=mkdtempSync('/tmp/security-scan-fixture-');
  const bin=join(root,'bin'),repo=join(root,'repo');mkdirSync(bin);mkdirSync(repo);
  try {
    const git=(args)=>spawnSync('git',args,{cwd:repo,encoding:'utf8'});
    assert.equal(git(['init','-q']).status,0);
    assert.equal(git(['-c','user.name=Fixture','-c','user.email=fixture@example.invalid','-c','commit.gpgsign=false','-c','core.hooksPath=/dev/null','commit','--allow-empty','-qm','fixture']).status,0);
    // Fake scanner process outputs, real disposable Git preflight; no secrets.
    writeFileSync(join(bin,'gitleaks'),'#!/bin/sh\nprintf "%s\\n" "$FIXTURE_SCAN_OUTPUT"\nexit "$FIXTURE_SCAN_EXIT"\n',{mode:0o700});
    writeFileSync(join(bin,'semgrep'),'#!/bin/sh\nprintf "%s\\n" "$FIXTURE_SEMGREP_OUTPUT"\nexit "$FIXTURE_SEMGREP_EXIT"\n',{mode:0o700});
    const script=fileURLToPath(new URL('./security-scan.ps1',import.meta.url));
    for(const [output,exit,status,expected] of [
      ['INF 1 commits scanned',0,'GITLEAKS_PASS',0],
      ['INF 0 commits scanned',0,'GITLEAKS_SCAN_UNPROVEN',1],
      ['ERR [git] failure\nINF 1 commits scanned',0,'GITLEAKS_SCAN_UNPROVEN',1],
      ['INF 1 commits scanned',1,'GITLEAKS_FAILED',1],
    ]){
      const run=spawnSync('pwsh',['-NoProfile','-File',script,'-Repository',repo],{encoding:'utf8',timeout:6000,
        env:{...process.env,PATH:bin+':'+process.env.PATH,FIXTURE_SCAN_OUTPUT:output,FIXTURE_SCAN_EXIT:String(exit),FIXTURE_SEMGREP_OUTPUT:JSON.stringify({results:[],errors:[],paths:{scanned:['fixture']}}),FIXTURE_SEMGREP_EXIT:'0'}});
      assert.equal(run.status,expected,run.error?.message||run.stderr||run.stdout);
      const result=JSON.parse(run.stdout);
      assert.equal(result.gitleaks.status,status);assert.equal(result.ok,expected===0);
    }
    const finding={check_id:'fixture.rule',path:'fixture.py',start:{line:7},extra:{severity:'ERROR'}};
    for(const [report,observed,count,errors,expected] of [
      ['not json',false,0,0,1],
      [JSON.stringify({results:[],errors:[],paths:{scanned:[]}}),false,0,0,1],
      [JSON.stringify({results:[finding],errors:[],paths:{scanned:['fixture.py']}}),true,1,0,1],
      [JSON.stringify({results:[],errors:[{type:'ParseError'}],paths:{scanned:['fixture.py']}}),true,0,1,1],
    ]){
      const run=spawnSync('pwsh',['-NoProfile','-File',script,'-Repository',repo],{encoding:'utf8',timeout:6000,
        env:{...process.env,PATH:bin+':'+process.env.PATH,FIXTURE_SCAN_OUTPUT:'INF 1 commits scanned',FIXTURE_SCAN_EXIT:'0',FIXTURE_SEMGREP_OUTPUT:report,FIXTURE_SEMGREP_EXIT:'0'}});
      assert.equal(run.status,expected,run.error?.message||run.stderr||run.stdout);
      const result=JSON.parse(run.stdout);
      assert.equal(result.semgrep.observed,observed);
      assert.equal(result.semgrep.finding_count,count);
      assert.equal(result.semgrep.error_count,errors);
      assert.equal(result.ok,false);
      if(count)assert.equal(result.semgrep.findings[0].rule,'fixture.rule');
    }
    console.log('SECURITY_SCAN_HISTORY_WITNESS_PASS');
    console.log('SECURITY_SCAN_STRUCTURED_EVIDENCE_PASS');
  } finally {rmSync(root,{recursive:true,force:true});}
});

