#!/usr/bin/env python3
"""Read-only local Git reconciliation inventory; not a merge or release gate."""
import argparse
import collections
import json
import os
from pathlib import Path
import re
import subprocess

BASE = 'refs/remotes/origin/master'
SHA = re.compile(r'[0-9a-f]{40}(?:[0-9a-f]{24})?')


class Incomplete(Exception):
    pass


def git(repo, *args, optional=False):
    env = dict(PATH='/usr/bin:/bin', HOME='/nonexistent', LANG='C', LC_ALL='C',
               GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_SYSTEM='/dev/null',
               GIT_CONFIG_NOSYSTEM='1', GIT_OPTIONAL_LOCKS='0',
               GIT_NO_REPLACE_OBJECTS='1', GIT_TERMINAL_PROMPT='0',
               GIT_NO_LAZY_FETCH='1')
    result = subprocess.run(['/usr/bin/git', '--no-optional-locks',
        '-c', 'safe.directory=', '-c', 'core.fsmonitor=false',
        '-c', 'core.hooksPath=/dev/null', '-c', 'diff.autoRefreshIndex=false',
        '-C', str(repo), *args], env=env, capture_output=True, timeout=30)
    if optional and result.returncode == 1 and not result.stderr:
        return None
    if result.returncode or result.stderr or len(result.stdout) > 4*1024*1024:
        raise Incomplete('GIT_QUERY_INCOMPLETE')
    return result.stdout


def pin(repo, ref):
    raw = git(repo, 'rev-parse', '--verify', '--quiet', ref+'^{commit}', optional=True)
    if raw is None:
        return None
    value = raw.decode('ascii').strip()
    if not SHA.fullmatch(value):
        raise Incomplete('INVALID_COMMIT_ID')
    return value


def state(repo):
    head = pin(repo, 'HEAD')
    if head is None:
        raise Incomplete('HEAD_UNAVAILABLE')
    branch = git(repo, 'symbolic-ref', '--quiet', '--short', 'HEAD', optional=True)
    status = git(repo, 'status', '--porcelain=v1', '-z',
                 '--untracked-files=normal', '--no-renames')
    worktrees = git(repo, 'worktree', 'list', '--porcelain', '-z')
    return head, pin(repo, BASE), branch, status, worktrees


def inspect(repo):
    result = dict(repository=str(repo), scope='local-git-reconciliation',
                  writesPerformed=False, remoteFreshnessVerified=False,
                  patchEquivalenceVerified=False, writerExclusionProven=False,
                  executionAuthorized=False, mergeAuthorized=False,
                  fullWorktreeEvidence=False)
    try:
        repo = Path(os.path.abspath(repo))
        if repo.resolve(strict=True) != repo:
            raise Incomplete('NONCANONICAL_PATH')
        root = git(repo, 'rev-parse', '--show-toplevel').decode().rstrip('\n')
        if root != str(repo):
            raise Incomplete('NOT_REPOSITORY_ROOT')
        a = state(repo)
        head, base, branch, status, worktrees = a
        counts = collections.Counter()
        for record in status.split(b'\0'):
            if not record:
                continue
            if len(record) < 4 or record[2:3] != b' ':
                raise Incomplete('INVALID_STATUS_RECORD')
            counts[record[:2].decode('ascii')] += 1
        wt_count = sum(x.startswith(b'worktree ') for x in worktrees.split(b'\0'))
        if not wt_count:
            raise Incomplete('WORKTREE_LIST_EMPTY')
        result.update(head=head, localOriginMaster=base,
                      branch=branch.decode().strip() if branch else None,
                      statusCounts=dict(sorted(counts.items())),
                      statusRecords=sum(counts.values()), worktreeCount=wt_count)
        if base is None:
            result.update(status='LOCAL_BASE_MISSING')
        else:
            behind, ahead = map(int, git(repo, 'rev-list', '--left-right', '--count',
                                         base+'...'+head).split())
            relationship = ('DIVERGED' if ahead and behind else 'AHEAD' if ahead else
                            'BEHIND' if behind else 'ALIGNED')
            result.update(status='OBSERVED', behind=behind, ahead=ahead,
                          relationship=relationship)
        if state(repo) != a:
            raise Incomplete('OBSERVATION_DRIFT')
    except Incomplete as exc:
        result.update(status='INCOMPLETE', reasonCode=str(exc))
    except (OSError, ValueError, subprocess.SubprocessError):
        result.update(status='INCOMPLETE', reasonCode='INSPECTION_FAILED')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', action='append', required=True)
    args = parser.parse_args()
    if len(args.repo) > 32:
        parser.error('at most 32 explicit repositories')
    reports = [inspect(p) for p in args.repo]
    print(json.dumps(reports, indent=2))
    return 0 if all(r['status'] == 'OBSERVED' for r in reports) else 2


if __name__ == '__main__':
    raise SystemExit(main())
