#!/usr/bin/env python3
"""Local worktree preservation inventory. Never prunes, removes or authorizes cleanup."""
import argparse
import collections
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

spec=importlib.util.spec_from_file_location('git_reconciliation',Path(__file__).with_name('git-reconciliation.py'))
g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
SHA=g.SHA
MAX_REPOS=256
MAX_TREES=1024
MAX_PROCS=8192

def parse(raw):
    rows=[]; row=None
    for field in raw.split(b'\0'):
        if not field:
            if row is not None:rows.append(row);row=None
            continue
        key,_,value=field.partition(b' ')
        k=key.decode('ascii');v=os.fsdecode(value)
        if k=='worktree':
            if row is not None:raise ValueError('INVALID_WORKTREE_RECORD')
            if not Path(v).is_absolute():raise ValueError('RELATIVE_WORKTREE')
            row={'path':v}
        else:
            if row is None or k in row:raise ValueError('INVALID_WORKTREE_RECORD')
            if k in ('HEAD','branch'):row[k]=v
            elif k in ('bare','detached','locked','prunable'):row[k]=True
            else:raise ValueError('UNKNOWN_WORKTREE_FIELD')
    if row is not None:rows.append(row)
    if not rows or len(rows)>MAX_TREES or len({r['path'] for r in rows})!=len(rows):raise ValueError('WORKTREE_INVENTORY_LIMIT_OR_DUPLICATE')
    return rows

def discover(root):
    repos=set();denied=[];markers=[];skipped=0
    # Explicit engineering containers, not recursive scans of dependencies.
    for parent in (root,root/'mcp',root/'mcp/looping',root/'deployments'):
        if not parent.exists():continue
        try:children=[parent,*sorted(parent.iterdir())]
        except OSError:denied.append(str(parent));continue
        for p in children:
            if p.name.startswith('.') or p.is_symlink():continue
            try:
                if not p.is_dir():continue
                marker=p/'.git'
                try:s=marker.lstat()
                except FileNotFoundError:continue
                if stat.S_ISDIR(s.st_mode):repos.add(p)
                elif stat.S_ISREG(s.st_mode):markers.append(str(p))
                else:skipped+=1
            except OSError:denied.append(str(p))
    if len(repos)>MAX_REPOS:raise ValueError('REPO_LIMIT')
    return sorted(repos),sorted(set(denied)),sorted(set(markers)),skipped

def command(*argv):
    try:
        r=subprocess.run(argv,env={'PATH':'/usr/bin:/bin','LANG':'C','LC_ALL':'C'},capture_output=True,timeout=8)
        if r.returncode or r.stderr or len(r.stdout)>2*1024*1024:return None
        return r.stdout.decode('utf-8')
    except (OSError,UnicodeError,subprocess.SubprocessError):return None

def runtime():
    paths=[];counts=collections.Counter()
    listing=command('/usr/bin/systemctl','list-units','--type=service','--state=running','--no-legend','--no-pager','--plain')
    if listing is None:counts['unit_listing_unavailable']+=1
    else:
        for line in listing.splitlines()[:256]:
            fields=line.split()
            if not fields:continue
            unit=fields[0]
            if not re.fullmatch(r'[A-Za-z0-9_.@:\\-]+\.service',unit):
                counts['unit_unparsed']+=1;continue
            counts['units_examined']+=1
            raw=command('/usr/bin/systemctl','show',unit,'--no-pager','-p','ExecStart','-p','WorkingDirectory','-p','RootDirectory')
            if raw is None:counts['unit_unavailable']+=1;continue
            # Restricted token observation, not a systemd parser. Never return raw argv/env.
            for value in re.findall(r'(?:^|[ =;])(/[A-Za-z0-9_./@+:-]+)',raw,re.M):
                paths.append((value,'unit:'+unit))
        if len(listing.splitlines())>256:counts['unit_limit']+=1
    try:
        for entry in Path('/proc').iterdir():
            if not entry.name.isdecimal():continue
            counts['processes_examined']+=1
            if counts['processes_examined']>MAX_PROCS:counts['process_limit']+=1;break
            for name in ('cwd','exe','root'):
                try:paths.append((os.readlink(entry/name),'process:'+entry.name+':'+name))
                except PermissionError:counts['proc_links_inaccessible']+=1
                except OSError:counts['proc_links_unavailable']+=1
    except OSError:counts['proc_inventory_unavailable']+=1
    normalized=[]
    for value,source in paths:
        if not value.startswith('/'):continue
        normalized.append((value,source))
        try:
            resolved=str(Path(value).resolve(strict=True))
            if resolved!=value:normalized.append((resolved,source))
        except (OSError,RuntimeError):pass
    return normalized,dict(counts)

def dependencies(path,observations):
    root=path.rstrip('/')
    return sorted({source for value,source in observations if value==root or value.startswith(root+'/')})

def reachability(repo,head,base):
    result={'cachedOriginMaster':base,'commitsOutsideCachedMaster':None,'refReachability':'UNKNOWN','containingRefCounts':{}}
    if not head or not SHA.fullmatch(head):return result
    try:
        if g.pin(repo,head)!=head:return result
        refs=g.git(repo,'for-each-ref','--contains='+head,'--format=%(refname)','refs/heads','refs/remotes','refs/tags').decode().splitlines()
        counts=collections.Counter('/'.join(x.split('/')[:2]) for x in refs)
        result.update(refReachability='REFERENCED' if refs else 'NO_CONTAINING_HEAD_REMOTE_TAG_REF',containingRefCounts=dict(counts))
        if base:result['commitsOutsideCachedMaster']=int(g.git(repo,'rev-list','--count',base+'..'+head))
    except (g.Incomplete,OSError,ValueError,subprocess.SubprocessError):pass
    return result

def inspect_tree(repo,row,common,root,observations,reach):
    r=dict(row);path=Path(row['path']);head=row.get('HEAD')
    r.update(kind='canonical' if path==repo else 'linked',dirtyState='UNKNOWN',
             ignoredArtifactsInspected=False,dependencies=dependencies(str(path),observations),
             runtimeDependencyAbsenceProven=False,preservationRequired=True,cleanupAuthorized=False,**reach)
    try:
        s=path.lstat()
        if not stat.S_ISDIR(s.st_mode) or path.resolve(strict=True)!=path:r['presence']='UNSAFE_PATH';return r
        r['presence']='PRESENT'
        r['ownerUid']=s.st_uid;r['ownerGid']=s.st_gid;r['mode']=oct(stat.S_IMODE(s.st_mode))
        if not path.is_relative_to(root):r['dirtyState']='OUTSIDE_SCOPE';return r
        if row.get('bare'):r['dirtyState']='BARE';return r
        # Verify registration belongs to the selected common Git directory.
        actual=g.git(path,'rev-parse','--path-format=absolute','--git-common-dir').decode().strip()
        if actual!=common or g.pin(path,'HEAD')!=head or g.git(path,'rev-parse','--show-toplevel').decode().rstrip('\n')!=str(path):
            r['dirtyState']='REGISTRATION_MISMATCH';return r
        raw=g.git(path,'status','--porcelain=v1','-z','--untracked-files=normal','--no-renames','--ignore-submodules=none')
        counts=collections.Counter()
        for record in raw.split(b'\0'):
            if not record:continue
            if len(record)<4 or record[2:3]!=b' ':raise ValueError('INVALID_STATUS')
            counts[record[:2].decode('ascii')]+=1
        if g.pin(path,'HEAD')!=head:r['dirtyState']='HEAD_DRIFT';return r
        r['statusCounts']=dict(counts);r['statusRecords']=sum(counts.values())
        r['dirtyState']='DIRTY' if counts else 'CLEAN_TRACKED_AND_UNTRACKED'
    except FileNotFoundError:r['presence']='MISSING'
    except (g.Incomplete,OSError,ValueError,subprocess.SubprocessError):r.setdefault('presence','UNKNOWN')
    return r

def inspect(repo,root,observations):
    result={'repository':str(repo),'status':'INCOMPLETE','worktrees':[]}
    try:
        if repo.resolve(strict=True)!=repo or g.git(repo,'rev-parse','--show-toplevel').decode().rstrip('\n')!=str(repo):return result
        common=g.git(repo,'rev-parse','--path-format=absolute','--git-common-dir').decode().strip()
        if common!=str(repo/'.git'):return result
        before=g.git(repo,'worktree','list','--porcelain','-z')
        rows=parse(before);base=g.pin(repo,g.BASE)
        cache={}
        for row in rows:
            head=row.get('HEAD')
            if head not in cache:cache[head]=reachability(repo,head,base)
        result['worktrees']=[inspect_tree(repo,row,common,root,observations,cache[row.get('HEAD')]) for row in rows]
        result['status']='OBSERVED' if before==g.git(repo,'worktree','list','--porcelain','-z') and base==g.pin(repo,g.BASE) else 'DRIFT'
    except (g.Incomplete,OSError,ValueError,subprocess.SubprocessError):pass
    return result

def scan(root):
    repos,denied,markers,skipped=discover(root)
    observations,runtime_counts=runtime()
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(lambda p:inspect(p,root,observations),repos))
    rows=[w for r in results for w in r['worktrees']]
    linked=[w for w in rows if w['kind']=='linked']
    counts=lambda data,key:dict(collections.Counter(x.get(key,'UNKNOWN') for x in data))
    summary=dict(repositories=len(repos),repositoryStates=counts(results,'status'),
        registrations=len(rows),linked=len(linked),linkedPresence=counts(linked,'presence'),
        linkedDirty=counts(linked,'dirtyState'),linkedReachability=counts(linked,'refReachability'),
        linkedOutsideCachedMaster=sum((x['commitsOutsideCachedMaster'] or 0)>0 for x in linked),
        linkedOutsideCachedMasterUnknown=sum(x['commitsOutsideCachedMaster'] is None for x in linked),
        linkedRuntimeReferences=sum(bool(x['dependencies']) for x in linked),
        linkedPrunable=sum(bool(x.get('prunable')) for x in linked),linkedLocked=sum(bool(x.get('locked')) for x in linked))
    return dict(scope='explicit-engineering-containers-local-observation',summary=summary,
        discoveryDenied=denied,linkedMarkers=markers,otherMarkerTypes=skipped,runtimeCoverage=runtime_counts,
        remoteFreshnessVerified=False,ignoredArtifactsInspected=False,writerExclusionProven=False,
        runtimeDependencyAbsenceProven=False,cleanupAuthorized=False,repositories=results)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);a=p.parse_args()
    root=a.root
    if not root.is_absolute() or root.resolve(strict=True)!=root or not root.is_dir():p.error('explicit real directory required')
    print(json.dumps(scan(root),indent=2,ensure_ascii=True))
if __name__=='__main__':main()
