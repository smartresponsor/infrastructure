#!/usr/bin/env python3
"""Read-only comparison for a Composer content-hash-only lock refresh.

Not Composer validation, dependency resolution, installation or publication admission.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import stat

MAX_BYTES=32*1024*1024
HASH=re.compile(r'[a-f0-9]{32}')
NAME=re.compile(r'[a-z0-9_.-]+/[a-z0-9_.-]+')

def require(condition,code):
    if not condition:
        raise ValueError(code)

def unique(pairs):
    result={}
    for k,v in pairs:
        require(k not in result,'DUPLICATE_JSON_KEY')
        result[k]=v
    return result

def read_lock(path):
    with path.open('rb') as f:
        import os
        s=os.fstat(f.fileno())
        require(stat.S_ISREG(s.st_mode) and s.st_size<=MAX_BYTES,'LOCK_INPUT_POLICY')
        raw=f.read(MAX_BYTES+1)
        end=os.fstat(f.fileno())
        require(len(raw)==s.st_size and (s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)==
                (end.st_ino,end.st_size,end.st_mtime_ns,end.st_ctime_ns),'LOCK_INPUT_DRIFT')
    return raw

def parse(raw):
    require(len(raw)<=MAX_BYTES,'LOCK_INPUT_LIMIT')
    def reject_constant(_):
        raise ValueError('INVALID_JSON_CONSTANT')
    obj=json.loads(raw,object_pairs_hook=unique,parse_constant=reject_constant)
    require(type(obj) is dict,'LOCK_SCHEMA')
    content=obj.pop('content-hash',None)
    require(type(content) is str and HASH.fullmatch(content),'LOCK_CONTENT_HASH')
    seen=set();counts={}
    for section in ('packages','packages-dev'):
        packages=obj.get(section)
        require(type(packages) is list,'LOCK_PACKAGE_SECTION')
        for package in packages:
            require(type(package) is dict,'LOCK_PACKAGE_RECORD')
            name=package.get('name');version=package.get('version')
            require(type(name) is str and NAME.fullmatch(name) and type(version) is str and bool(version),'LOCK_PACKAGE_IDENTITY')
            require(name not in seen,'DUPLICATE_PACKAGE')
            seen.add(name)
        counts[section]=len(packages)
        # Only order of package records is irrelevant. All record fields,
        # dependency metadata, references, repository URLs, flags and other
        # top-level lock fields remain in the comparison.
        obj[section]=sorted(packages,key=lambda p:p['name'])
    normalized=json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
    return content,normalized,counts

def compare(before,after):
    a,ag,ac=parse(before);b,bg,bc=parse(after)
    same=ag==bg
    return dict(status='LOCK_REFRESH_METADATA_UNCHANGED' if same else 'LOCK_REFRESH_DRIFT',
        unchangedExceptContentHash=same,contentHashChanged=a!=b,
        beforeSha256=hashlib.sha256(before).hexdigest(),
        afterSha256=hashlib.sha256(after).hexdigest(),
        beforePackageCounts=ac,afterPackageCounts=bc,
        beforeContractSha256=hashlib.sha256(ag).hexdigest(),
        afterContractSha256=hashlib.sha256(bg).hexdigest(),
        composerValidationPerformed=False,dependencyResolutionVerified=False,
        sourceMutationAuthorized=False,publicationAuthorized=False)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--before',type=Path,required=True)
    p.add_argument('--after',type=Path,required=True)
    a=p.parse_args()
    try:
        r=compare(read_lock(a.before),read_lock(a.after))
    except (OSError,ValueError,UnicodeError,RecursionError):
        print(json.dumps(dict(status='LOCK_REFRESH_INPUT_INVALID',publicationAuthorized=False)))
        return 2
    print(json.dumps(r,indent=2))
    return 0 if r['unchangedExceptContentHash'] else 2

if __name__=='__main__':
    raise SystemExit(main())
