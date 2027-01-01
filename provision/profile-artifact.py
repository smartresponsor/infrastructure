#!/usr/bin/python3
"""Fresh-only immutable artifact packaging; no activation or release-controller admission."""
import argparse
import hashlib
import fcntl
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import runpy
import stat
import subprocess
import sys
import tarfile
import tempfile

BASE=Path(__file__).resolve().parents[1]
api=runpy.run_path(str(BASE/"provision/profile-installer.py"))
Refused=api["Refused"]
require=api["require"]
PIN=api["PIN"]
SHA=api["SHA"]
digest=api["digest"]
protected_chain=api["protected_chain"]
path_value=api["path_value"]
write_new=api["write_new"]
read_bounded=api["read_bounded"]
stamp=api["stamp"]
sync=api["sync"]
CAP=1024**3
FILE_CAP=256*1024**2
COUNT_CAP=100000

def member_name(value):
    p=PurePosixPath(value)
    require(value==p.as_posix() and not p.is_absolute() and value!="." and
            all(x not in (".","..") and not any(ord(c)<32 or ord(c)==127 or c=="\\" for c in x) for x in p.parts)
            and not any(x==".git" for x in p.parts), "ARTIFACT_MEMBER_NAME_INVALID")
    return p

def source_members(source,sha):
    require(os.geteuid()!=0,"PACK_AS_UNPRIVILEGED_BUILDER")
    require(source.resolve(strict=True)==source and source.is_dir(),"SOURCE_PATH_INVALID")
    env={"PATH":"/usr/bin:/bin","HOME":str(Path.home()),"GIT_OPTIONAL_LOCKS":"0","LC_ALL":"C"}
    def git(*args):
        p=subprocess.run(["/usr/bin/git","-C",str(source),*args],capture_output=True,env=env,timeout=30)
        require(p.returncode==0,"PACK_GIT_FAILED")
        return p.stdout
    require(git("rev-parse","HEAD").decode().strip()==sha and not git("status","--porcelain","--untracked-files=no"),
            "PACK_SOURCE_PIN_OR_TRACKED_STATE_MISMATCH")
    tracked={}
    for entry in git("ls-tree","-r","-z",sha).decode().split("\0")[:-1]:
        meta,pathname=entry.split("\t",1);mode,kind,oid=meta.split(" ")
        require(kind=="blob" and mode in ("100644","100755","120000") and SHA.fullmatch(oid),"SOURCE_TREE_MEMBER_UNSUPPORTED")
        tracked[member_name(pathname).as_posix()]=(mode,oid)
    paths=set(tracked)
    require(not any(p=="release.json" or p=="var" or p.startswith("var/") or p=="node_modules" or p.startswith("node_modules/")
                    or p=="dist" or p.startswith("dist/") for p in paths),"UNEXPECTED_TRACKED_GENERATED_PATH")
    for root in ("dist","node_modules"):
        here=source/root
        require(here.is_dir() and not here.is_symlink(),"COMPILED_RUNTIME_OR_DEPENDENCIES_MISSING")
        for p in here.rglob("*"):
            st=p.lstat()
            if stat.S_ISDIR(st.st_mode):continue
            paths.add(member_name(p.relative_to(source).as_posix()).as_posix())
    require(0<len(paths)<=COUNT_CAP,"ARTIFACT_FILE_COUNT_LIMIT")
    return sorted(paths),tracked

def read_member(source,name):
    p=source/name
    # Pack is owner-local only; compare stable bytes and forbid symlink parents. Only
    # content admitted by the independently approved resulting archive hash can be sealed.
    for parent in p.parents:
        if parent==source:break
        require(stat.S_ISDIR(parent.lstat().st_mode),"PACK_PARENT_NOT_DIRECTORY")
    st=p.lstat()
    if stat.S_ISLNK(st.st_mode):
        link=os.readlink(p)
        require(not os.path.isabs(link) and (source in p.resolve(strict=True).parents)
                and p.resolve(strict=True).is_file(),"PACK_LINK_ESCAPE_OR_DIRECTORY")
        return link,None
    require(stat.S_ISREG(st.st_mode) and not st.st_mode&0o6000 and st.st_nlink==1,"PACK_MEMBER_TYPE")
    raw=read_bounded(p,FILE_CAP)
    return None,raw

def tar_info(name,mode=0o644):
    t=tarfile.TarInfo(name);t.mode=mode;t.uid=0;t.gid=0;t.mtime=0
    return t

def pack(source,sha,out):
    require(SHA.fullmatch(sha),"SOURCE_SHA_INVALID")
    names,tracked=source_members(source,sha);inventory={};fp=hashlib.sha256();total=0
    require(out.parent.resolve(strict=True)==out.parent and not os.path.lexists(out)
            and source not in out.parents,"OUTPUT_PATH_INVALID")
    with os.fdopen(os.open(out,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),"wb") as f:
        with tarfile.open(fileobj=f,mode="w",format=tarfile.PAX_FORMAT) as archive:
            for name in names:
                link,raw=read_member(source,name)
                executable=False if link is not None else bool((source/name).stat().st_mode&0o111)
                if name in tracked:
                    mode,oid=tracked[name];blob=link.encode() if link is not None else raw
                    actual_mode="120000" if link is not None else "100755" if executable else "100644"
                    actual_oid=hashlib.sha1(b"blob "+str(len(blob)).encode()+b"\0"+blob).hexdigest()
                    require((actual_mode,actual_oid)==(mode,oid),"TRACKED_SOURCE_BYTES_OR_MODE_CHANGED:"+name)
                if link is not None:
                    t=tar_info(name,0o777);t.type=tarfile.SYMTYPE;t.linkname=link
                    inventory[name]="link:"+link
                    archive.addfile(t)
                else:
                    total+=len(raw);require(total<=CAP,"ARTIFACT_SIZE_LIMIT")
                    t=tar_info(name,0o755 if executable else 0o644)
                    t.size=len(raw);archive.addfile(t,io.BytesIO(raw));inventory[name]=digest(raw)
                    if name.startswith("dist/"):
                        fp.update(name[5:].encode());fp.update(b"\0");fp.update(raw);fp.update(b"\0")
            require(all(p in inventory and PIN.fullmatch(inventory[p]) for p in
                        ("dist/index.js","dist/Policy/LinuxSiteConfig.js","package-lock.json","policy/allowed-root.json")),
                    "CURRENT_SITE_CONTRACT_OR_BUILD_REQUIRED")
            receipt={"sourceCommit":sha,"files":inventory,"buildFingerprint":fp.hexdigest()[:16],
                     "lockfileSha256":inventory["package-lock.json"]}
            raw=(json.dumps(receipt,sort_keys=True)+"\n").encode()
            t=tar_info("release.json");t.size=len(raw);archive.addfile(t,io.BytesIO(raw))
        f.flush();os.fsync(f.fileno())
    require(out.stat().st_size<=CAP,"ARTIFACT_SIZE_LIMIT")
    return {"status":"CANDIDATE_ARCHIVE_READY_NOT_ADMITTED","sourceCommit":sha,"fileCount":len(inventory),
            "artifactSha256":file_digest(out),"runtimeManifestSha256":digest(raw),"buildFingerprint":receipt["buildFingerprint"]}

def file_digest(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()

def safe_link(name,link,names,seen=None):
    # Link targets are purely lexical until extraction completes. Only within archive and ultimately regular.
    require(type(link) is str and not link.startswith("/") and "\\" not in link and link and
            not any(ord(c)<32 or ord(c)==127 for c in link),"ARCHIVE_LINK_INVALID")
    parts=list(PurePosixPath(name).parent.parts)
    for part in link.split("/"):
        if part in ("","."):continue
        if part=="..":
            require(parts,"ARCHIVE_LINK_ESCAPE");parts.pop()
        else:parts.append(part)
    target="/".join(parts)
    require(target in names,"ARCHIVE_LINK_TARGET_ABSENT")
    seen={name} if seen is None else seen
    require(target not in seen,"ARCHIVE_LINK_CYCLE")
    if names[target].issym():
        safe_link(target,names[target].linkname,names,seen|{target})
    else:
        require(names[target].isreg(),"ARCHIVE_LINK_NOT_REGULAR")

def normalize_runtime_directories(stage):
    # mkdir's mode is masked by the caller's umask; enforce immutable
    # traversable directory modes while the tree is still inside the
    # root-only temporary parent. Never follow directory symlinks.
    for root, dirs, _ in os.walk(stage, topdown=True, followlinks=False):
        require(all(not (Path(root)/d).is_symlink() for d in dirs), "STAGED_DIRECTORY_LINK")
        fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            st=os.fstat(fd)
            require(st.st_uid==os.geteuid() and not st.st_mode&0o022, "STAGED_DIRECTORY_CUSTODY")
            os.fchmod(fd,0o755);os.fsync(fd)
        finally:os.close(fd)

def seal(source,artifact_pin,manifest_pin,sha,dest):
    require(os.getuid()==os.geteuid()==0 and sys.flags.isolated,"ROOT_ISOLATED_ADMIN_REQUIRED")
    protected_chain(Path(__file__).resolve());protected_chain(BASE/"provision/profile-installer.py")
    require(SHA.fullmatch(sha) and PIN.fullmatch(artifact_pin) and PIN.fullmatch(manifest_pin),"SEAL_PIN_INVALID")
    protected_chain(source,private=True);protected_chain(dest.parent,directory=True)
    require(any(Path(root) in dest.parents for root in ("/opt","/srv")), "DEPLOYMENT_ROOT_MUST_BE_UNDER_OPT_OR_SRV")
    require(not os.path.lexists(dest) and not os.path.lexists("/opt/console-mcp-deploy"),"FRESH_DESTINATION_OR_CONTROLLER_OCCUPIED")
    st=source.lstat()
    require(st.st_size<=CAP,"ARCHIVE_SIZE_LIMIT")
    with os.fdopen(os.open(source,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as f:
        require(stamp(os.fstat(f.fileno()))==stamp(st),"ARCHIVE_DRIFT")
        h=hashlib.sha256()
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
        require(h.hexdigest()==artifact_pin and stamp(os.fstat(f.fileno()))==stamp(source.lstat())==stamp(st),"ARCHIVE_PIN_MISMATCH")
        f.seek(0)
        # Archive is uncompressed and bounded; do not invoke extractall or any archive executable.
        with tarfile.open(fileobj=f,mode="r:") as tar:
            members={};total=0
            for t in tar:
                name=member_name(t.name).as_posix()
                require(name not in members and (t.isreg() or t.issym()) and not t.islnk()
                        and t.mode in (0o644,0o755,0o777) and not t.sparse,"ARCHIVE_MEMBER_TYPE_MODE_OR_DUPLICATE")
                total+=t.size
                require(len(members)<COUNT_CAP and 0<=t.size<=FILE_CAP and total<=CAP,"ARCHIVE_LIMIT")
                members[name]=t
            require("release.json" in members and members["release.json"].isreg(),"ARCHIVE_MANIFEST_MISSING")
            for name,t in members.items():
                require(not any(parent.as_posix() in members for parent in PurePosixPath(name).parents),
                        "ARCHIVE_NON_DIRECTORY_PARENT")
                if t.issym():safe_link(name,t.linkname,members)
            raw=tar.extractfile(members["release.json"]).read(32*1024**2+1)
            require(digest(raw)==manifest_pin and len(raw)<=32*1024**2,"ARCHIVE_MANIFEST_PIN")
            m=api["decode"](raw)
            api["shape"](m,{"sourceCommit","files","buildFingerprint","lockfileSha256"})
            require(m["sourceCommit"]==sha and type(m["files"]) is dict and set(m["files"])==set(members)-{"release.json"}
                    and m["lockfileSha256"]==m["files"].get("package-lock.json"),"ARCHIVE_INVENTORY")
            # Stage all bytes under a protected parent. No untrusted link is traversed.
            with tempfile.TemporaryDirectory(prefix=".profile-artifact-",dir=dest.parent) as temporary:
                stage=Path(temporary)/"runtime";stage.mkdir(mode=0o755)
                for name,t in sorted(members.items()):
                    if t.issym():continue
                    data=tar.extractfile(t).read(FILE_CAP+1)
                    expected=manifest_pin if name=="release.json" else m["files"][name]
                    require(len(data)==t.size and expected==digest(data),"ARCHIVE_MEMBER_HASH_MISMATCH:"+name)
                    target=stage/name;target.parent.mkdir(mode=0o755,parents=True,exist_ok=True)
                    write_new(target,data,0o755 if t.mode==0o755 else 0o644)
                for name,t in sorted(members.items()):
                    if t.issym():
                        require(m["files"][name]=="link:"+t.linkname,"ARCHIVE_LINK_HASH_MISMATCH")
                        target=stage/name;target.parent.mkdir(mode=0o755,parents=True,exist_ok=True)
                        target.symlink_to(t.linkname)
                for child in ("run","log","transcript"):
                    (stage/"var"/child).mkdir(mode=0o755,parents=True,exist_ok=False)
                normalize_runtime_directories(stage)
                c={"site":{"deploymentRoot":str(stage)},"runtimeManifestSha256":manifest_pin,"sourceCommit":sha}
                # Temporary root is protected and root-only; verifier uses same contract as install.
                api["verify_release"](c)
                require(stamp(os.fstat(f.fileno()))==stamp(st) and not os.path.lexists(dest) and not os.path.lexists("/opt/console-mcp-deploy"),"ARCHIVE_OR_DESTINATION_DRIFT")
                stage.rename(dest);sync(dest.parent)
    return {"status":"FRESH_LOCAL_ARTIFACT_SEALED_NOT_ACTIVATED",
            "sourceCommit":sha,"runtimeManifestSha256":manifest_pin,"deploymentRoot":str(dest)}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="action",required=True)
    cmd=sub.add_parser("pack");cmd.add_argument("--source",required=True);cmd.add_argument("--source-sha",required=True);cmd.add_argument("--output",required=True)
    cmd=sub.add_parser("seal");cmd.add_argument("--archive",required=True);cmd.add_argument("--artifact-sha256",required=True)
    cmd.add_argument("--manifest-sha256",required=True);cmd.add_argument("--source-sha",required=True);cmd.add_argument("--destination",required=True)
    a=parser.parse_args()
    if a.action=="pack":r=pack(path_value(a.source),a.source_sha,path_value(a.output))
    else:
        require(os.getuid()==os.geteuid()==0 and sys.flags.isolated,"ROOT_ISOLATED_ADMIN_REQUIRED")
        protected_chain(Path(__file__).resolve());protected_chain(BASE/"provision/profile-installer.py")
        lock=api["LOCK"];protected_chain(lock.parent,directory=True)
        fd=os.open(lock,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
        try:
            api["protected"](lock,private=True);fcntl.flock(fd,fcntl.LOCK_EX)
            r=seal(path_value(a.archive),a.artifact_sha256,a.manifest_sha256,a.source_sha,path_value(a.destination))
        finally:os.close(fd)
    print(json.dumps(r,sort_keys=True,indent=2))

if __name__=="__main__":
    try:main()
    except (Refused,OSError,ValueError,TypeError,KeyError,tarfile.TarError,subprocess.SubprocessError) as exc:
        print("PROFILE_ARTIFACT_REFUSED:"+(str(exc) if isinstance(exc,Refused) else type(exc).__name__),file=sys.stderr)
        raise SystemExit(1)

