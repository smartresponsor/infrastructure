#!/usr/bin/env node
// NET282 low-level qualification only. No live listener, credentials, or service activation.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdtempSync,mkdirSync,chmodSync,statSync,lstatSync,writeFileSync,
  readFileSync,symlinkSync,unlinkSync,rmSync,realpathSync} from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import {pathToFileURL} from 'node:url';

const modules = process.argv[2];
if (process.platform !== 'linux' || process.getuid() === 0 ||
    process.argv.length !== 3 || !modules || !path.isAbsolute(modules) ||
    realpathSync(modules) !== modules) throw Error('NONROOT_LINUX_EXPLICIT_MODULE_DIRECTORY_REQUIRED');
const files = ['repo-socket-security.js','repo-socket-listener.js'].map(n=>path.join(modules,n));
const hashes = () => files.map(f=>createHash('sha256').update(readFileSync(f)).digest('hex'));
const before = hashes();
const {assertRepoSocketPreflight:preflight} = await import(pathToFileURL(files[0]));
const {startRepoSocketListener:start} = await import(pathToFileURL(files[1]));
const root = mkdtempSync('/tmp/net282-');
const parent = path.join(root,'private'), socket = path.join(parent,'repo.sock');
let server, checks=0, calls=0;
const pass=(label,fn)=>{fn();checks++;console.log('PASS '+label);};
const reject=(label,fn,pattern)=>pass(label,()=>assert.throws(fn,pattern));
const request=(method,url)=>new Promise((resolve,reject)=>{
  const req=http.request({socketPath:socket,path:url,method,agent:false},res=>{
    let size=0;
    res.on('data',chunk=>{size+=chunk.length;if(size>4096)req.destroy(Error('FIXTURE_RESPONSE_LIMIT'));});
    res.on('end',()=>resolve(res.statusCode));
    res.on('error',reject);
  });
  req.setTimeout(3000,()=>req.destroy(Error('FIXTURE_TIMEOUT')));
  req.on('error',reject);req.end();
});

try {
  mkdirSync(parent,{mode:0o710});chmodSync(parent,0o710);
  const uid=process.getuid(),gid=statSync(parent).gid;
  const check=()=>preflight(socket,uid,gid);
  pass('canonical private parent',check);
  reject('wrong uid',()=>preflight(socket,uid+1,gid),/ownership or mode/);
  reject('wrong gid',()=>preflight(socket,uid,gid+1),/ownership or mode/);
  reject('invalid identity',()=>preflight(socket,-1,gid),/Invalid Repo socket UID/);
  chmodSync(parent,0o770);
  reject('group-writable parent',check,/ownership or mode/);
  chmodSync(parent,0o710);
  writeFileSync(socket,'preserve fixture',{mode:0o600});
  reject('existing regular file',check,/already exists/);
  pass('existing file preserved',()=>assert.equal(readFileSync(socket,'utf8'),'preserve fixture'));
  unlinkSync(socket);
  symlinkSync(path.join(root,'absent'),socket);
  reject('dangling symlink',check,/already exists/);
  pass('existing symlink preserved',()=>assert(lstatSync(socket).isSymbolicLink()));
  unlinkSync(socket);
  reject('missing parent',()=>preflight(path.join(root,'missing','repo.sock'),uid,gid),/ENOENT/);
  reject('relative path',()=>preflight('relative/repo.sock',uid,gid),/absolute and normalized/);
  const alias=path.join(root,'alias');symlinkSync(parent,alias);
  reject('symlink ancestor',()=>preflight(path.join(alias,'repo.sock'),uid,gid),/ancestor/);
  reject('nonnormalized path',()=>preflight(parent+'/../private/repo.sock',uid,gid),/absolute and normalized/);
  server=await start({socketPath:socket,expectedUid:uid,expectedGid:gid,
    handler:(_req,res)=>{calls++;res.end('fixture');}});
  pass('bound socket identity and mode',()=>{
    const st=lstatSync(socket);assert(st.isSocket());assert.equal(st.uid,uid);
    assert.equal(st.gid,gid);assert.equal(st.mode&0o777,0o600);
  });
  const socketBefore=lstatSync(socket);
  await assert.rejects(()=>start({socketPath:socket,expectedUid:uid,expectedGid:gid,
    handler:()=>{throw Error('UNEXPECTED_HANDLER');}}),/already exists/);
  pass('second bind preserves socket',()=>{
    const st=lstatSync(socket);assert.equal(st.ino,socketBefore.ino);assert.equal(st.dev,socketBefore.dev);
  });
  for(const [method,url,expected] of [['GET','/mcp/repo',404],['POST','/mcp',404],
    ['POST','/mcp/repo/',404],['POST','/mcp/network',404],['POST','/mcp/repo',200]]){
    const status=await request(method,url);
    pass(method+' '+url,()=>assert.equal(status,expected));
  }
  pass('handler reached only by admitted route',()=>assert.equal(calls,1));
  pass('module bytes unchanged',()=>assert.deepEqual(hashes(),before));
  console.log(JSON.stringify({status:'NET282_ISOLATED_SOCKET_QUALIFICATION_PASS',checks,
    moduleSha256:before,scope:'experimental-uds-listener-only',
    authenticationVerified:false,productionRuntimeVerified:false,
    sameUidWriterExclusionProven:false,deploymentAuthorized:false}));
} finally {
  if(server?.listening)await new Promise((resolve,reject)=>server.close(e=>e?reject(e):resolve()));
  rmSync(root,{recursive:true,force:true});
}
