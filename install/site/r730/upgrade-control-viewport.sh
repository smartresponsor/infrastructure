#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
[[ $(id -u) == 0 && $(hostname) == control && $# == 1 ]]
A=$1
ROOT=/opt/console-mcp
BR=/opt/browser-mcp/mcp-server/src
DROP=/etc/systemd/system/console-mcp.service.d/30-browser-consumer.conf
REG=/etc/console-mcp/browser-nodes.json
SITE=/etc/browser-mcp/site.json
CS=480a55d52d435bf943dd5a00fed67c2ca100477c
BS=e9a240e2f349e05a3b5dc8aae8694f30f2d67358
OLD=/opt/console-mcp.rollback-viewport-$(date -u +%Y%m%dT%H%M%SZ)
BK=$(mktemp -d /var/backups/mcpp-control-viewport.XXXXXX)
ST=$(mktemp -d /opt/.control-viewport.XXXXXX)
FILES=("$DROP" "$BR/web-domain-tool-definitions.cjs" "$BR/capability-contract.js" "$BR/native-browser-route.test.mjs")
TUNNELS=(native-bootstrap-control-tunnel.service console-control-tunnel.service browser-control-tunnel.service loop-control-tunnel.service network-control-tunnel.service git-control-tunnel.service loop-facade-control-tunnel.service)
PORTS=(18769 18770 18772 18774 18776 18778 18780)
for u in console-mcp.service browser-mcp-consumer.service loop-mcp-prepared.service network-mcp.service network-facade.service git-owner.service git-facade.service "${TUNNELS[@]}"; do systemctl is-active --quiet "$u"; done
for p in "${PORTS[@]}"; do curl -fsS --max-time 3 http://127.0.0.1:$p/readyz >/dev/null; done
for f in "${FILES[@]}"; do [[ -f "$f" && ! -L "$f" && $(stat -c %u "$f") == 0 ]]; cp -a --parents "$f" "$BK"; done
changed=0
restore(){
 systemctl daemon-reload
 systemctl start console-mcp.service browser-mcp-consumer.service
 systemctl start network-mcp.service network-facade.service loop-mcp-prepared.service
 systemctl start "${TUNNELS[@]}"
}
rollback(){
 rc=$?; trap - EXIT
 if (( rc && changed )); then
  set +e
  systemctl stop browser-mcp-consumer.service console-mcp.service
  if [[ -d "$OLD" ]]; then [[ ! -d "$ROOT" ]] || mv "$ROOT" "$ROOT.failed-viewport-$(date -u +%Y%m%dT%H%M%SZ)"; mv "$OLD" "$ROOT"; fi
  for f in "${FILES[@]}";do cp -a "$BK$f" "$f";done
  restore
  echo CONTROL_VIEWPORT_ROLLED_BACK
 fi
 rm -rf "$ST";exit "$rc"
}
trap rollback EXIT
# Verify all enrolled node peers expose the new exact set before touching Control.
python3 -I -B - "$REG" "$SITE" <<'PY'
import json,ssl,http.client,hashlib,pathlib,sys,urllib.parse
reg=json.load(open(sys.argv[1]));site=json.load(open(sys.argv[2]))
assert set(site['nativeNodes'])=={x['nodeId'] for x in reg['nodes']} and all(x.get('native') is True for x in reg['nodes'])
for n in reg['nodes']:
 u=urllib.parse.urlparse(n['endpoint']);d=pathlib.Path('/etc/console-mcp/browser-nodes')/n['nodeId']
 ctx=ssl.create_default_context(cafile=str(d/'ca.crt'));ctx.load_cert_chain(str(d/'client.crt'),str(d/'client.key'))
 def call(method,params):
  c=http.client.HTTPSConnection(u.hostname,u.port,context=ctx,timeout=20);c.connect()
  assert hashlib.sha256(c.sock.getpeercert(binary_form=True)).hexdigest()==n['serverFingerprint']
  c.request('POST','/mcp',json.dumps({'jsonrpc':'2.0','id':1,'method':method,'params':params}),{'Authorization':'Bearer '+(d/'token').read_text().strip(),'Content-Type':'application/json','Accept':'application/json, text/event-stream'})
  r=c.getresponse();assert r.status==200
  raw=r.read();ct=r.headers.get('Content-Type','');c.close()
  if 'text/event-stream' in ct:raw=next(l[5:].strip() for l in raw.splitlines() if l.startswith(b'data:'))
  return json.loads(raw)['result']
 ts=call('tools/list',{})['tools']; names={x['name'] for x in ts};assert len(ts)==len(names)==23 and {'read_.web.page.viewport','read_.web.page.element.inspect','write.web.page.scroll'}<=names
 v=call('tools/call',{'name':'read_.system.console.node.status','arguments':{}})['structuredContent']
 assert v['ok'] and v['node_id']==n['nodeId'] and v['native_console_ready'] is True
 print('PINNED_NODE_VIEWPORT_CATALOG_PASS',n['nodeId'],flush=True)
PY
install -m600 "$A/console.tar.gz" "$ST/console.tar.gz"
install -m600 "$A/browser.tar.gz" "$ST/browser.tar.gz"
(cd "$ST";printf '%s  %s\n' 6b67a1389eff54c90d20a576db00e9a2d3022bfb0e89779f0b126a39bdd72eda console.tar.gz 963480359695437772e6c250ea0dbb63dcec9bdfb701f1f9787384359f5a50f8 browser.tar.gz|sha256sum -c -)
python3 -I -B - "$ST" "$CS" "$BS" <<'PY'
import pathlib,tarfile,json,subprocess,sys,os,hashlib
d=pathlib.Path(sys.argv[1]);current=pathlib.Path('/opt/console-mcp')
assert json.loads((current/'artifact-release.json').read_text())['source_sha']=='cb2574a05e99473eff3cf9aa3448d538b0787fb9'
for name,sha,tree in [('console',sys.argv[2],'092baf87753fae7b9ced135e6db3c180c65b388f'),('browser',sys.argv[3],'c00c824fb09f0c7d8c0ab2743b581a82a56477d6')]:
 r=d/name;r.mkdir()
 with tarfile.open(d/(name+'.tar.gz')) as t:t.extractall(r,filter='data')
 m=json.loads((r/'artifact-release.json').read_text());assert m['source_sha']==sha and m['source_tree']==tree
 subprocess.run(['sha256sum','-c','--quiet','SHA256SUMS'],cwd=r,check=True)
 links={}
 for dp,ds,fs in os.walk(r,followlinks=False):
  os.chmod(dp,0o755)
  for n in ds+fs:
   p=pathlib.Path(dp)/n;s=p.lstat()
   if p.is_symlink():assert p.resolve().is_relative_to(r.resolve());links[str(p.relative_to(r))]=os.readlink(p)
   elif p.is_file():os.chmod(p,0o755 if s.st_mode&0o111 else 0o644)
   else:assert p.is_dir()
 assert links==json.loads((r/'SYMLINKS.json').read_text())
assert (current/'package-lock.json').read_bytes()==(d/'console/package-lock.json').read_bytes()
br=pathlib.Path('/opt/browser-mcp/mcp-server/src')
for f,h in [('web-domain-tool-definitions.cjs','7c28a6b6a540f8aad3adce73ac8c1af2cd6700475c5c8cbf1ffb20a8985c66e4'),('capability-contract.js','71b10e028fbea70aaf595db3e128831de9e8e256b2dc4248e4e7eae2ba9bdd6a')]:
 assert hashlib.sha256((br/f).read_bytes()).hexdigest()==h
assert (br/'console-consumer-service.mjs').read_bytes()==(d/'browser/mcp-server/src/console-consumer-service.mjs').read_bytes()
PY
rm -rf "$ST/console/var";install -d -m755 "$ST/console/var" "$ST/console/var/run" "$ST/console/var/log" "$ST/console/var/transcript"
[[ ! -e "$OLD" ]]
changed=1
systemctl stop browser-mcp-consumer.service console-mcp.service
mv "$ROOT" "$OLD";mv "$ST/console" "$ROOT"
for f in web-domain-tool-definitions.cjs capability-contract.js native-browser-route.test.mjs;do install -o root -g root -m644 "$ST/browser/mcp-server/src/$f" "$BR/$f";done
python3 -I -B - "$DROP" <<'PY'
from pathlib import Path
import sys,os
p=Path(sys.argv[1]);s=p.read_text()
for old,new in [('7c28a6b6a540f8aad3adce73ac8c1af2cd6700475c5c8cbf1ffb20a8985c66e4','532eb3247c60054500d09b539afe7a056d1425d4fbe9e5569ac7f025739313ad'),('71b10e028fbea70aaf595db3e128831de9e8e256b2dc4248e4e7eae2ba9bdd6a','026546f20deeee8e2ba11c0161714213c765d1d3a671648ff5143dec06dea23f')]:
 assert s.count(old)==1,'CONTRACT_HASH_DRIFT';s=s.replace(old,new)
t=p.with_name(p.name+'.viewport-new')
with t.open('x') as f:f.write(s)
os.chmod(t,0o644);os.replace(t,p)
PY
restore
python3 -I -B - "$SITE" <<'PY'
import pathlib,sys,json,time,urllib.request
site=json.load(open(sys.argv[1]));key=pathlib.Path(site['ingressCredentialFile']).read_text().strip()
def rpc(method,params):
 q=urllib.request.Request('http://127.0.0.1:'+str(site['listenPort'])+'/mcp',data=json.dumps({'jsonrpc':'2.0','id':1,'method':method,'params':params}).encode(),headers={'Authorization':'Bearer '+key,'Content-Type':'application/json','Accept':'application/json, text/event-stream'})
 with urllib.request.urlopen(q,timeout=105) as r:
  raw=r.read()
  if 'text/event-stream' in r.headers.get('Content-Type',''):raw=next(l[5:].strip() for l in raw.splitlines() if l.startswith(b'data:'))
  return json.loads(raw)['result']
for i in range(30):
 try:tools=rpc('tools/list',{})['tools'];break
 except OSError:time.sleep(1)
else:raise RuntimeError('BROWSER_NEW_LISTENER_NOT_READY')
names={t['name'] for t in tools}
assert len(tools)==len(names)==22 and {'web.page.viewport','web.page.element.inspect','web.page.scroll'}<=names
print('CONTROL_BROWSER_ATOMICS_PROJECTION_PASS',len(tools),flush=True)
for n in site['nativeNodes']:
 v=rpc('tools/call',{'name':'read_.browser.domain.status','arguments':{'nodeId':n}})['structuredContent']
 assert v['ok'] and v['browser_backend']['ok'] and v['mutation_authorized'] is True
 print('NODE_VIEWPORT_STATUS_PASS',n,flush=True)
PY
for p in "${PORTS[@]}"; do for i in $(seq 1 25);do curl -fsS --max-time 2 http://127.0.0.1:$p/readyz >/dev/null 2>&1&&break;sleep 1;done;curl -fsS --max-time 3 http://127.0.0.1:$p/readyz >/dev/null;done
echo CONTROL_VIEWPORT_ATOMICS_READY
echo "CONSOLE_ROLLBACK=$OLD CONFIG_ROLLBACK=$BK"
