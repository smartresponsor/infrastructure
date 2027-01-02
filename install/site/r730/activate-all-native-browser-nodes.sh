#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
[[ $(id -u) == 0 && $(hostname) == control ]]
CS=cb2574a05e99473eff3cf9aa3448d538b0787fb9
ROOT=/opt/console-mcp
REG=/etc/console-mcp/browser-nodes.json
SITE=/etc/browser-mcp/site.json
LOOP=/etc/loop-mcp/site.json
DROP=/etc/systemd/system/console-mcp.service.d/37-native-all-nodes.conf
BK=$(mktemp -d /var/backups/mcpp-all-native-routing.XXXXXX)
units=(console-mcp.service browser-mcp-consumer.service network-mcp.service network-facade.service git-owner.service git-facade.service loop-mcp-prepared.service)
tunnels=(native-bootstrap-control-tunnel.service console-control-tunnel.service browser-control-tunnel.service loop-control-tunnel.service network-control-tunnel.service git-control-tunnel.service loop-facade-control-tunnel.service)
ports=(18769 18770 18772 18774 18776 18778 18780)
for u in "${units[@]}" "${tunnels[@]}"; do systemctl is-active --quiet "$u"; done
for p in "${ports[@]}"; do curl -fsS --max-time 3 "http://127.0.0.1:$p/readyz" >/dev/null; done
[[ ! -e "$DROP" ]]
python3 -I -B - "$REG" "$SITE" "$LOOP" "$ROOT" <<'PY'
import json,ssl,http.client,hashlib,pathlib,sys,urllib.parse,urllib.request
r,b,l,root=map(pathlib.Path,sys.argv[1:])
assert json.loads((root/'artifact-release.json').read_text())['source_sha']=='cb2574a05e99473eff3cf9aa3448d538b0787fb9'
x=json.loads(r.read_text());assert set(n['nodeId'] for n in x['nodes'])=={'career','desktop','outreach','fundraising'}
bs=json.loads(b.read_text());ls=json.loads(l.read_text())
assert bs['nativeNodes']==['career'] and bs.get('fixtureTestNode')=='desktop'
assert ls['fixtureBrowserConsumer']['nodeId']=='desktop' and ls['mode']=='prepared'
j=pathlib.Path(ls['fixtureBrowserConsumer']['journalDirectory'])
for f in j.glob('*.jsonl'):
 rows=[json.loads(line) for line in f.read_text().splitlines() if line];assert rows and rows[-1].get('phase') in ('completed','stopped') and rows[-1].get('active') is False,'LOOP_FIXTURE_JOURNAL_NOT_TERMINAL'
key=pathlib.Path(ls['credentialFile']).read_text().strip()
q=urllib.request.Request('http://127.0.0.1:'+str(ls['listenPort'])+'/mcp',data=json.dumps({'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'read_.loop.system.status','arguments':{}}}).encode(),headers={'Authorization':'Bearer '+key,'Content-Type':'application/json','Accept':'application/json, text/event-stream'})
with urllib.request.urlopen(q,timeout=15) as response:
 raw=response.read()
 if 'text/event-stream' in response.headers.get('Content-Type',''):raw=next(a[5:].strip() for a in raw.splitlines() if a.startswith(b'data:'))
 v=json.loads(raw)['result']['structuredContent']
assert v['ok'] is True and v['dispatch_authorized'] is False and v['scheduler_enabled'] is False and v['initial_task_count']==0
print('LOOP_PREPARED_NO_LIVE_DISPATCH_PASS')
for n in x['nodes']:
 name=n['nodeId'];assert name==n['hostname']
 if name=='career':assert n.get('native') is True
 else:assert 'native' not in n
 u=urllib.parse.urlparse(n['endpoint']);d=pathlib.Path('/etc/console-mcp/browser-nodes')/name
 ctx=ssl.create_default_context(cafile=str(d/'ca.crt'));ctx.load_cert_chain(str(d/'client.crt'),str(d/'client.key'))
 c=http.client.HTTPSConnection(u.hostname,u.port,context=ctx,timeout=20);c.connect()
 assert hashlib.sha256(c.sock.getpeercert(binary_form=True)).hexdigest()==n['serverFingerprint']
 c.request('POST','/mcp',json.dumps({'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'read_.system.console.node.status','arguments':{}}}),{'Authorization':'Bearer '+(d/'token').read_text().strip(),'Content-Type':'application/json','Accept':'application/json, text/event-stream'})
 response=c.getresponse();assert response.status==200;raw=response.read()
 if 'text/event-stream' in response.headers.get('Content-Type',''):raw=next(a[5:].strip() for a in raw.splitlines() if a.startswith(b'data:'))
 v=json.loads(raw)['result']['structuredContent'];c.close()
 assert v['node_id']==name and v['hostname']==name and v['scope']=='native-console' and v['native_console_ready'] is True and v['ok'] is True,name
 print('PINNED_NATIVE_PEER_PASS',name)
PY
for f in "$REG" "$SITE" "$LOOP"; do cp -a --parents "$f" "$BK"; done
changed=0
restore_services(){
 systemctl daemon-reload
 systemctl start console-mcp.service browser-mcp-consumer.service loop-mcp-prepared.service
 systemctl start network-mcp.service network-facade.service
 systemctl start "${tunnels[@]}"
}
rollback(){ rc=$?; trap - EXIT; if (( rc && changed )); then
 set +e
 systemctl stop browser-mcp-consumer.service loop-mcp-prepared.service console-mcp.service
 for f in "$REG" "$SITE" "$LOOP"; do cp -a "$BK$f" "$f"; done
 rm -f "$DROP"; restore_services
 for p in "${ports[@]}"; do curl -fsS --max-time 3 "http://127.0.0.1:$p/readyz" >/dev/null || echo "ROLLBACK_TUNNEL_CHECK:$p"; done
 echo CONTROL_ROLLBACK_CAREER_RETAINED
fi
exit "$rc"; }
trap rollback EXIT
changed=1
systemctl stop loop-mcp-prepared.service browser-mcp-consumer.service console-mcp.service
python3 -I -B - "$REG" "$SITE" "$LOOP" <<'PY'
import pathlib,json,sys
r,b,l=map(pathlib.Path,sys.argv[1:])
x=json.loads(r.read_text())
for n in x['nodes']:
 if n['nodeId']=='desktop':assert n.pop('fixtureTest',None) is True
 else:assert 'fixtureTest' not in n
 n['native']=True
r.write_text(json.dumps(x,sort_keys=True)+'\n')
x=json.loads(b.read_text());assert x.pop('fixtureTestNode')=='desktop';x.pop('loopFixtureCredentialFile',None)
x['nativeNodes']=['career','desktop','outreach','fundraising'];b.write_text(json.dumps(x,sort_keys=True)+'\n')
x=json.loads(l.read_text());assert x.pop('fixtureBrowserConsumer')['nodeId']=='desktop';l.write_text(json.dumps(x,sort_keys=True)+'\n')
PY
printf '[Service]\nEnvironment=CONSOLE_MCP_BROWSER_FIXTURE_TEST=0\n' > "$DROP"; chmod 644 "$DROP"
restore_services
python3 -I -B - "$SITE" "$LOOP" <<'PY'
import pathlib,sys,json,time,urllib.request
def rpc(site,keyfile,method,params):
 key=pathlib.Path(site[keyfile]).read_text().strip();q=urllib.request.Request('http://127.0.0.1:'+str(site['listenPort'])+'/mcp',data=json.dumps({'jsonrpc':'2.0','id':1,'method':method,'params':params}).encode(),headers={'Authorization':'Bearer '+key,'Content-Type':'application/json','Accept':'application/json, text/event-stream'})
 with urllib.request.urlopen(q,timeout=105) as r:
  raw=r.read()
  if 'text/event-stream' in r.headers.get('Content-Type',''):raw=next(a[5:].strip() for a in raw.splitlines() if a.startswith(b'data:'))
  return json.loads(raw)['result']
b,l=[json.load(open(p)) for p in sys.argv[1:]]
for i in range(30):
 try:ts=rpc(b,'ingressCredentialFile','tools/list',{})['tools'];break
 except OSError:time.sleep(1)
else:raise RuntimeError('BROWSER_NEW_LISTENER_NOT_READY')
names={t['name'] for t in ts};assert len(ts)==len(names)==19 and {'web.browser.targets','web.page.click','web.form.fill','web.form.submit'}<=names
print('BROWSER_NATIVE_19_TOOL_PROJECTION_PASS')
for n in ['career','desktop','outreach','fundraising']:
 v=rpc(b,'ingressCredentialFile','tools/call',{'name':'read_.browser.domain.status','arguments':{'nodeId':n}})['structuredContent']
 assert v['ok'] is True and v['browser_backend']['ok'] is True and v['mutation_authorized'] is True and not v.get('fixture_test_authorized'),(n,v.get('status'),v.get('browser_backend'))
 t=rpc(b,'ingressCredentialFile','tools/call',{'name':'web.browser.targets','arguments':{'nodeId':n,'browserSession':'visible'}})['structuredContent']
 assert t['ok'] is True and t['node_id']==n and t['native_console'] is True,n
 print('NATIVE_NODE_PASS',n,'targets',len(t.get('targets',[])))
for i in range(20):
 try:v=rpc(l,'credentialFile','tools/call',{'name':'read_.loop.system.status','arguments':{}})['structuredContent'];break
 except OSError:time.sleep(1)
else:raise RuntimeError('LOOP_NOT_READY')
assert v['ok'] is True and v['console_consumer']['status']=='READY' and v['console_consumer']['tool_count']==8 and v['dispatch_authorized'] is False and not v['fixture_cycle_configured']
print('LOOP_CANONICAL_CONSUMER_READY_RETIRED_FIXTURE_ONLY')
PY
for p in "${ports[@]}"; do
 for i in $(seq 1 20); do curl -fsS --max-time 2 "http://127.0.0.1:$p/readyz" >/dev/null 2>&1 && break; sleep 1; done
 curl -fsS --max-time 3 "http://127.0.0.1:$p/readyz" >/dev/null
done
echo ALL_FOUR_NATIVE_BROWSER_NODES_READY
echo "CONTROL_CONFIG_ROLLBACK=$BK"

