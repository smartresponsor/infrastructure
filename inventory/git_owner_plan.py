#!/usr/bin/env python3
"""Read-only Git ownership migration planner. Never applies changes."""
import argparse
import collections
import json
import os
from pathlib import Path
import stat
import subprocess


def inspect(repo, uid=1000, gid=1001):
    repo = Path(os.path.abspath(repo))
    blockers = []
    changes = []
    anomalies = []
    counts = collections.Counter()
    def block(reason):
        if reason not in blockers:
            blockers.append(reason)
    def git(*args):
        env = dict(os.environ, GIT_OPTIONAL_LOCKS='0', GIT_NO_REPLACE_OBJECTS='1')
        for key in list(env):
            if key in ('GIT_DIR','GIT_WORK_TREE','GIT_COMMON_DIR','GIT_INDEX_FILE','GIT_CONFIG_COUNT','GIT_CONFIG_PARAMETERS') or key.startswith(('GIT_CONFIG_KEY_', 'GIT_CONFIG_VALUE_')):
                env.pop(key)
        return subprocess.check_output(['git','--no-optional-locks','-c','core.fsmonitor=false','-C',str(repo),*args], env=env, timeout=30)
    def names(raw):
        return [os.fsdecode(n) for n in raw.split(b'\0') if n]
    def check(path, category, private=False, directory=False):
        s = path.lstat()
        rel = str(path.relative_to(repo))
        counts[category] += 1
        if s.st_dev != dev or (directory and not stat.S_ISDIR(s.st_mode)) or (not directory and not stat.S_ISREG(s.st_mode)) or (not directory and s.st_nlink != 1):
            anomalies.append({'path':rel,'reason':'unsafe_type_device_or_link_count'})
            block('UNSAFE_ENTRY'); return
        reasons = []
        if (s.st_uid,s.st_gid) != (uid,gid): reasons.append('owner')
        if s.st_mode & 0o022: reasons.append('shared_write')
        if private and s.st_mode & 0o077: reasons.append('metadata_not_private')
        try:
            acl = os.listxattr(path, follow_symlinks=False)
            if 'system.posix_acl_default' in acl: reasons.append('default_acl')
            if 'system.posix_acl_access' in acl: reasons.append('extended_acl')
        except OSError:
            block('ACL_INSPECTION_FAILED')
        if reasons:
            changes.append({'path':rel,'category':category,'owner':[s.st_uid,s.st_gid],'mode':oct(stat.S_IMODE(s.st_mode)),'reasons':reasons})
    result = {'repository':str(repo),'targetOwner':[uid,gid],'mode':'AUDIT_DRY_RUN','writesPerformed':False,'blockers':blockers,'plannedMetadataReview':changes,'anomalies':anomalies}
    try:
        if repo.resolve(strict=True) != repo or not repo.is_dir(): raise ValueError('canonical physical path required')
        dev = repo.lstat().st_dev
        for p in (repo,*repo.parents):
            s=p.lstat()
            if not stat.S_ISDIR(s.st_mode) or s.st_uid not in (0,uid) or (p != repo and s.st_mode & 0o022 and not s.st_mode & 0o1000): block('UNSAFE_ANCESTOR')
        meta=repo/'.git'
        if not stat.S_ISDIR(meta.lstat().st_mode):
            block('LINKED_OR_NONSTANDARD_GIT_MARKER'); return result
        if Path(os.fsdecode(git('rev-parse','--show-toplevel').rstrip(b'\n'))) != repo: raise ValueError('not canonical Git root')
        if Path(os.fsdecode(git('rev-parse','--absolute-git-dir').rstrip(b'\n'))) != meta: raise ValueError('external Git metadata')
        head=git('rev-parse','--verify','HEAD').decode().strip(); result['head']=head
        worktrees=[x[9:] for x in names(git('worktree','list','--porcelain','-z')) if x.startswith('worktree ')]
        result['worktrees']=worktrees
        if worktrees != [str(repo)]: block('SHARED_GIT_METADATA_REVIEW')
        dirty=names(git('status','--porcelain=v1','-z','--untracked-files=all'));result['statusRecords']=len(dirty)
        if dirty: block('DIRTY_WORKTREE_PRESERVATION_REQUIRED')
        check(repo,'repository_root',directory=True)
        check(meta,'git_directory',private=True,directory=True)
        def walk_error(error):
            block('METADATA_INVENTORY_INCOMPLETE')
        for base, dirs, files in os.walk(meta,followlinks=False,onerror=walk_error):
            for n in dirs[:]:
                p=Path(base)/n;check(p,'git_directory',private=True,directory=True)
                if not stat.S_ISDIR(p.lstat().st_mode) or p.lstat().st_dev!=dev:dirs.remove(n)
            for n in files:
                p=Path(base)/n;check(p,'git_file',private=True)
                if n.endswith('.lock'):block('ACTIVE_GIT_LOCK')
        files=set(names(git('ls-files','-z'))); parents=set()
        for f in files:
            if any(x in ('','.','..') or x.lower()=='.git' for x in f.split('/')):raise ValueError('unsafe tracked path')
            p=repo/f
            for d in p.parents:
                if d==repo:break
                parents.add(d)
        unsafe=set()
        for d in sorted(parents,key=lambda p:len(p.parts)):
            if any(a in unsafe for a in d.parents):unsafe.add(d);continue
            s=d.lstat();check(d,'tracked_directory',directory=True)
            if not stat.S_ISDIR(s.st_mode) or s.st_dev!=dev:unsafe.add(d)
        for f in sorted(files):
            p=repo/f
            if any(a in unsafe for a in p.parents):continue
            check(p,'tracked_file')
        ignored=names(git('ls-files','--others','--ignored','--exclude-standard','--directory','-z'))
        result['ignoredPaths']=ignored
        if ignored:block('IGNORED_ARTIFACT_PLACEMENT_REVIEW')
        if git('rev-parse','--verify','HEAD').decode().strip()!=head:block('HEAD_DRIFT')
        if names(git('status','--porcelain=v1','-z','--untracked-files=all'))!=dirty:block('STATUS_DRIFT')
    except (OSError,ValueError,subprocess.SubprocessError) as e:
        block('INVENTORY_INCOMPLETE');result['error']=str(e)
    finally:
        result['counts']=dict(counts);result['candidateChanges']=len(changes);result['classification']='REVIEW_REQUIRED' if blockers else 'DRY_RUN_ONLY';result['applyAuthorized']=False
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo',required=True)
    parser.add_argument('--uid',type=int,default=1000)
    parser.add_argument('--gid',type=int,default=1001)
    a=parser.parse_args(); print(json.dumps(inspect(a.repo,a.uid,a.gid),indent=2))

if __name__=='__main__':main()
