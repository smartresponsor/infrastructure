"""Nonroot observation primitives; no execution or receipt authority.

Caller must independently pin trusted parser/contract code and inputs.
These helpers do not establish the future sandbox or consume approval.
"""
import hashlib
import os
from pathlib import Path
import subprocess

NAMESPACE = 'console-mcp-premerge-successor-v4'
PRINCIPAL = 'premerge-successor-approval'
CONSOLE_PATHS = ('src','tool','policy','config','ops','bin','prompt',
                 'playwright-worker','package.json','package-lock.json','tsconfig.json')


def require(ok, reason):
    if not ok:
        raise ValueError('PREMERGE_SUCCESSOR_'+reason)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def nonroot():
    require(os.getuid()!=0 and os.geteuid()!=0,'OBSERVATION_ROOT_FORBIDDEN')


def verify_approval(raw, *, approved_sha256, signature, signers, signers_sha256, parser):
    nonroot()
    require(type(raw) is bytes and 0<len(raw)<=4*1024*1024
            and digest(raw)==approved_sha256,'APPROVAL_PIN')
    signature,signers=Path(signature),Path(signers)
    check=parser['digest']
    require(check(signers,1024*1024)==signers_sha256,'APPROVAL_SIGNERS_PIN')
    sig_pin=check(signature,65536)
    result=subprocess.run(['/usr/bin/ssh-keygen','-Y','verify','-f',str(signers),
                           '-I',PRINCIPAL,'-n',NAMESPACE,'-s',str(signature)],
                          input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                          env=parser['ENV'],timeout=15)
    require(result.returncode==0,'APPROVAL_SIGNATURE')
    require(check(signers,1024*1024)==signers_sha256
            and check(signature,65536)==sig_pin,'APPROVAL_INPUT_DRIFT')
    return dict(inputSha256=approved_sha256,signersSha256=signers_sha256,
                signatureSha256=sig_pin,executionAuthorized=False)


def source_inventory(repo,sha,parser,contract,*,console):
    nonroot()
    git=parser['git']
    args=('ls-tree','-rz','--full-tree',sha)
    raw=git(repo,*args,'--',*CONSOLE_PATHS) if console else git(repo,*args)
    require(len(raw)<=32*1024*1024,'SOURCE_LIST_LIMIT')
    files,total={},0
    for entry in raw.split(b'\0'):
        if not entry:continue
        meta,name=entry.split(b'\t',1)
        mode,kind,blob=meta.decode('ascii').split()
        name=name.decode('utf8')
        require(contract['path_ok'](name) and name not in files and kind=='blob'
                and mode in ('100644','100755') and contract['hex_pin'](blob,40),'SOURCE_MEMBER')
        size=int(git(repo,'cat-file','-s',blob))
        total+=size
        require(0<=size<=16*1024*1024 and total<=512*1024*1024 and len(files)<150000,'SOURCE_LIMIT')
        data=git(repo,'cat-file','blob',blob)
        require(len(data)==size and hashlib.sha1(b'blob '+str(size).encode()+b'\0'+data).hexdigest()==blob,'SOURCE_BLOB')
        files[name]=dict(blob=blob,mode=mode,sha256=digest(data))
    contract['inventory'](files)
    if console:
        require({'package.json','package-lock.json','tsconfig.json','tool/m5-manifest.json',
                 'policy/allowed-check.json'}<=files.keys(),'SOURCE_INCOMPLETE')
    return files


def verify_source(bundle,repo,expected,*,parser,contract,console,signers_sha256):
    nonroot()
    contract['source'](expected)
    require(not os.path.lexists(repo),'SOURCE_REPO_EXISTS')
    check=parser['digest']
    signers=parser['git'].__globals__['SIGNERS']
    require(check(signers,1024*1024)==signers_sha256,'SOURCE_SIGNERS_PIN')
    require(check(bundle)==expected['bundleSha256'],'BUNDLE_PIN')
    sha=expected['commit']
    parser['verify_source'](bundle,sha,expected['signerFingerprint'],repo)
    tree=parser['git'](repo,'rev-parse',sha+'^{tree}').decode().strip()
    require(tree==expected['tree'],'SOURCE_TREE')
    files=source_inventory(repo,sha,parser,contract,console=console)
    require(contract['inventory'](files)==expected['inventorySha256'],'INVENTORY_PIN')
    require(check(bundle)==expected['bundleSha256']
            and check(signers,1024*1024)==signers_sha256,'SOURCE_INPUT_DRIFT')
    return dict(expected),files
