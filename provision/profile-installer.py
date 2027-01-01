#!/usr/bin/python3
"""Fresh host profile installer. Never adopt an existing Console release/controller."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pwd
import grp
import re
import secrets
import signal
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = Path(__file__).resolve().parents[1]
CONFIG = Path("/etc/console-mcp")
SYSTEM = Path("/etc/systemd/system")
JOURNAL = CONFIG / "profile-install.json"
LOCK = Path("/run/console-mcp-fresh-install.lock")
LEGACY_CONTROLLER = Path("/opt/console-mcp-deploy")
CORE = "console-core"
PROFILES = {
    CORE: {"units": ["console-mcp.service"], "requires": [], "gate": None},
    "browser-worker": {"units": ["console-mcp-browser.service", "browser-mcp-worker.service"], "requires": [CORE],
                       "gate": "DESKTOP_BROWSER_PAIR_AND_PROFILE_QUALIFICATION_REQUIRED"},
    "watchdog": {"units": ["console-mcp-watchdog.service", "console-mcp-watchdog.timer"], "requires": [CORE],
                 "gate": "CANONICAL_DEPLOYMENT_AUTHORITY_AND_WATCHDOG_QUALIFICATION_REQUIRED"},
    "bootstrap-executor": {"units": ["native-bootstrap.service", "native-bootstrap-executor.socket", "native-bootstrap-executor.service"],
                           "requires": [], "gate": "BOOTSTRAP_ISOLATION_AND_OWNER_NATIVE_QUALIFICATION_REQUIRED_MCPP_38"},
    "facade-ingress": {"units": [], "requires": [CORE], "gate": "SEPARATE_AUTHENTICATED_INGRESS_AND_FACADE_ADMISSION_REQUIRED"},
}
LEGACY_PORTS = (3333, 3334, 3335)
PRIVATE_PORT = 3336
PORTS = (*LEGACY_PORTS, PRIVATE_PORT)  # Reserve both mutually exclusive core listener sets.
PATH_RE = re.compile(r"/[A-Za-z0-9_./-]+")
NAME_RE = re.compile(r"[a-z_][a-z0-9_-]{0,30}")
SHA = re.compile(r"[a-f0-9]{40}")
PIN = re.compile(r"[a-f0-9]{64}")
DANGEROUS = {"root", "sudo", "wheel", "adm", "disk", "shadow", "docker", "lxd", "incus",
             "libvirt", "systemd-journal", "kvm", "kmem", "tty", "staff", "daemon", "bin", "sys"}

class Refused(ValueError):
    pass

def require(ok, message):
    if not ok:
        raise Refused(message)

def unique(pairs):
    out = {}
    for k, v in pairs:
        require(k not in out, "DUPLICATE_JSON_KEY")
        out[k] = v
    return out

def decode(raw):
    return json.loads(raw, object_pairs_hook=unique)

def encode(obj):
    return (json.dumps(obj, sort_keys=True, indent=2) + "\n").encode()

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def shape(obj, fields, optional=()):
    require(type(obj) is dict and set(fields) <= set(obj) <= set(fields) | set(optional),
            "CONFIG_FIELDS_INVALID")

def path_value(value):
    require(type(value) is str and PATH_RE.fullmatch(value) and value == str(Path(value))
            and "//" not in value and all(x not in (".", "..") for x in value.split("/"))
            and value != "/", "PATH_NOT_CANONICAL")
    return Path(value)

def positive(value):
    require(type(value) is int and 0 < value < 2**31, "IDENTITY_INVALID")
    return value

def name(value):
    require(type(value) is str and NAME_RE.fullmatch(value) and value not in DANGEROUS, "IDENTITY_NAME_INVALID")
    return value

def origin(value, path_allowed=False):
    require(type(value) is str and len(value) <= 2048 and not any(ord(c) <= 32 or ord(c) >= 127 for c in value)
            and not any(c in value for c in "'\"\\#"), "OAUTH_URL_INVALID")
    u = urllib.parse.urlsplit(value)
    require(u.scheme in ("https", "http") and u.hostname and u.username is None and u.password is None
            and not u.fragment and (path_allowed or (u.path in ("", "/") and not u.query)), "OAUTH_URL_INVALID")
    require(u.scheme == "https" or u.hostname in ("localhost","127.0.0.1","::1"), "OAUTH_URL_REQUIRES_TLS")
    # Invalid ports must fail now, rather than later during startup.
    require(u.port is None or 1 <= u.port <= 65535, "OAUTH_URL_PORT_INVALID")
    return value if path_allowed else (u.scheme + "://" + u.netloc)

def overlap(a, b):
    return a == b or a in b.parents or b in a.parents

def private_profile(m):
    return "privateTunnel" in m["console"]

def loop_consumer_port(m):
    return m["console"].get("privateTunnel",{}).get("loopConsumerPort")

def profile_ports(m):
    if not private_profile(m):return LEGACY_PORTS
    return (PRIVATE_PORT,loop_consumer_port(m)) if loop_consumer_port(m) else (PRIVATE_PORT,)

def credential_name(m):
    return "credentials.token" if private_profile(m) else "credentials.env"

def credential_names(m):
    return (credential_name(m),"credentials.loop-token") if loop_consumer_port(m) else (credential_name(m),)

def selected_members(m):
    return {"console-mcp.service","console-mcp.env","site.json",*credential_names(m)}

def validate(m):
    shape(m, {"schemaVersion","profiles"}, {"console"})
    require(type(m["schemaVersion"]) is int and m["schemaVersion"] == 1, "MANIFEST_VERSION_INVALID")
    profiles = m["profiles"]
    require(type(profiles) is list and profiles and all(type(x) is str and x in PROFILES for x in profiles)
            and len(set(profiles)) == len(profiles), "PROFILE_SELECTION_INVALID")
    for profile in profiles:
        require(set(PROFILES[profile]["requires"]) <= set(profiles), "PROFILE_DEPENDENCY_NOT_SELECTED:" + profile)
    require((CORE in profiles) == ("console" in m), "CONSOLE_CONFIG_SELECTION_MISMATCH")
    if CORE not in profiles:
        return m
    c = m["console"]
    shape(c, {"sourceRoot","sourceCommit","runtimeManifestSha256","nodePath","serviceUser","serviceGroup","site"}, {"oauth","privateTunnel"})
    require(("oauth" in c) != ("privateTunnel" in c), "EXACTLY_ONE_CORE_INGRESS_PROFILE_REQUIRED")
    source, node = map(path_value, (c["sourceRoot"], c["nodePath"]))
    require(type(c["sourceCommit"]) is str and SHA.fullmatch(c["sourceCommit"])
            and type(c["runtimeManifestSha256"]) is str and PIN.fullmatch(c["runtimeManifestSha256"]), "RELEASE_PIN_INVALID")
    name(c["serviceUser"]); name(c["serviceGroup"])
    s = c["site"]
    shape(s, {"schemaVersion","platform","profile","workspaceRoot","deploymentRoot","stateRoot","ownerUid","sharedGid","serviceUid"},
          {"desktop","uploadRoot","messagingRoot","linkedinInboxRoot"})
    require(type(s["schemaVersion"]) is int and s["schemaVersion"] == 1 and s["platform"] == "linux"
            and s["profile"] in ("headless","desktop"), "SITE_SCHEMA_INVALID")
    require(("desktop" in s) == (s["profile"] == "desktop"), "SITE_DESKTOP_CONFIG_INVALID")
    require(s["profile"] == ("desktop" if "browser-worker" in profiles else "headless"), "SITE_PROFILE_MISMATCH")
    require(positive(s["ownerUid"]) != positive(s["serviceUid"]), "OWNER_AND_SERVICE_MUST_DIFFER")
    positive(s["sharedGid"])
    workspace, deploy, state = map(path_value, (s["workspaceRoot"],s["deploymentRoot"],s["stateRoot"]))
    require(not overlap(deploy, workspace) and not overlap(deploy, state) and not overlap(workspace, state)
            and not overlap(source, deploy) and not overlap(source, state), "ROOTS_OVERLAP")
    require(not any(overlap(p, CONFIG) or overlap(p, SYSTEM) for p in [workspace, deploy, state]), "SYSTEM_ROOT_OVERLAP")
    for key in ("uploadRoot","messagingRoot","linkedinInboxRoot"):
        if key in s:
            p = path_value(s[key])
            require(workspace in p.parents and (key != "messagingRoot" or p == workspace / "messaging")
                    and (key != "linkedinInboxRoot" or p == workspace / "mcp/linkedin-mcp/inbox"),
                    "SITE_CHILD_ROOT_INVALID")
    if "desktop" in s:
        shape(s["desktop"], {"username","profileRoot","nodeExecutable"}, {"visibleServiceUid"})
        name(s["desktop"]["username"]); path_value(s["desktop"]["profileRoot"]); path_value(s["desktop"]["nodeExecutable"])
        if "visibleServiceUid" in s["desktop"]:positive(s["desktop"]["visibleServiceUid"])
    if private_profile(m):
        shape(c["privateTunnel"], {"scope"}, {"loopConsumerPort"})
        require(s["profile"] == "headless" and profiles == [CORE] and
                c["privateTunnel"]["scope"] in ("read", "read-write"), "PRIVATE_TUNNEL_PROFILE_INVALID")
        if "loopConsumerPort" in c["privateTunnel"]:
            p=loop_consumer_port(m)
            require(c["privateTunnel"]["scope"]=="read-write" and type(p) is int and 1024<=p<=65535 and p not in PORTS,
                    "LOOP_CONSUMER_PROFILE_INVALID")
    else:
        oauth = c["oauth"]
        shape(oauth, {"publicOrigin","issuer","audience"}, {"jwksUri"})
        for key in ("publicOrigin","issuer","audience"):
            require(origin(oauth[key]) == oauth[key], "OAUTH_ORIGIN_MUST_BE_NORMALIZED")
        if "jwksUri" in oauth:
            origin(oauth["jwksUri"], True)
        require(oauth["publicOrigin"] == oauth["audience"], "OAUTH_AUDIENCE_ORIGIN_MISMATCH")
    return m

def protected(path, directory=False, private=False):
    path = Path(path)
    st = path.lstat()
    require(st.st_uid == 0 and (st.st_mode & 0o022) == 0
            and (stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode) and st.st_nlink == 1),
            "UNTRUSTED_PATH:" + str(path))
    if private:
        require((st.st_mode & 0o777) == (0o700 if directory else 0o600), "PRIVATE_MODE_REQUIRED:" + str(path))
    return st

def protected_chain(path, directory=False, private=False):
    path = Path(path)
    require(path.is_absolute() and all(part not in (".","..") for part in path.parts), "PROTECTED_PATH_INVALID")
    for p in reversed(path.parents):
        protected(p, directory=True)
    return protected(path, directory=directory, private=private)

def stamp(s):
    return (s.st_dev,s.st_ino,s.st_mode,s.st_uid,s.st_gid,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)

def read_bounded(path, limit=4*1024**2, trusted=False, private=False):
    s = protected_chain(path, private=private) if trusted else Path(path).lstat()
    require(stat.S_ISREG(s.st_mode) and s.st_size <= limit, "FILE_TYPE_OR_SIZE_INVALID:" + str(path))
    with os.fdopen(os.open(path, os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK), "rb") as f:
        require(stamp(s) == stamp(os.fstat(f.fileno())), "FILE_CHANGED")
        raw = f.read(limit+1)
        require(len(raw) == s.st_size and stamp(s) == stamp(os.fstat(f.fileno())) == stamp(Path(path).lstat()), "FILE_CHANGED")
    return raw

def render_core(m):
    c, s = m["console"], m["console"]["site"]
    template = (BASE / "service/console-mcp.service").read_text(encoding="utf-8")
    pairs = {
        "User=console-mcp\n": "User=" + c["serviceUser"] + "\n",
        "Group=console-mcp\n": "Group=" + c["serviceGroup"] + "\n",
        "EnvironmentFile=/etc/console-mcp/console-mcp.env\n": "EnvironmentFile=/etc/console-mcp/console-mcp.env\n" + (
            "LoadCredential=console-private-token:/etc/console-mcp/credentials.token\n" if private_profile(m)
            else "EnvironmentFile=/etc/console-mcp/credentials.env\n"),
        "ExecStart=/usr/bin/node ": "ExecStart=" + c["nodePath"] + " ",
        "StateDirectory=console-mcp\n": "",  # installer creates only explicitly owned state dirs, no recursive chown
        "/var/lib/console-mcp": s["stateRoot"],
        "@@UNIT_DEPLOYMENT_PATH@@": s["deploymentRoot"],
        "@@UNIT_WORKSPACE_PATH@@": s["workspaceRoot"],
    }
    # One-pass substitution; an alternate state/deployment path can never become a new marker.
    require(all(old in template for old in pairs) and "ProtectSystem=strict\n" in template
            and "NoNewPrivileges=true\n" in template and "CapabilityBoundingSet=\n" in template,
            "CANONICAL_CORE_TEMPLATE_DRIFT")
    unit = re.sub("|".join(re.escape(k) for k in pairs), lambda match: pairs[match.group()], template)
    require("@@" not in unit, "UNKNOWN_UNIT_MARKER")
    if loop_consumer_port(m):
        unit=unit.replace("LoadCredential=console-private-token:/etc/console-mcp/credentials.token\n",
                          "LoadCredential=console-private-token:/etc/console-mcp/credentials.token\n"
                          "LoadCredential=console-loop-token:/etc/console-mcp/credentials.loop-token\n")
    env = {
        "CONSOLE_MCP_MANAGED_RUNTIME":"systemd",
        "CONSOLE_MCP_ROOT":s["deploymentRoot"],
        "CONSOLE_MCP_WORKSPACE_ROOT":s["workspaceRoot"],
        "CONSOLE_MCP_TRANSCRIPT_DIR":s["stateRoot"]+"/transcript",
        "CONSOLE_MCP_HOST":"127.0.0.1",
        "CONSOLE_MCP_PORT":str(profile_ports(m)[0]),
        # Legacy workspace-loaded in-process extensions are not selected.
        # This does not disable the independent systemd watchdog/release authority.
        "CONSOLE_MCP_EXTERNAL_WATCHDOG_HOST":"disabled",
    }
    if private_profile(m):
        env.update({"CONSOLE_MCP_AUTH_MODE":"bearer","CONSOLE_MCP_PRIVATE_TUNNEL":"1",
                    "CONSOLE_MCP_PRIVATE_TUNNEL_SCOPE":c["privateTunnel"]["scope"]})
        if loop_consumer_port(m):
            env.update({"CONSOLE_MCP_LOOP_CONSUMER":"1","CONSOLE_MCP_LOOP_CONSUMER_PORT":str(loop_consumer_port(m))})
    else:
        env.update({"CONSOLE_MCP_PUBLIC_ORIGIN":c["oauth"]["publicOrigin"],
                    "CONSOLE_MCP_OAUTH_AUDIENCE":c["oauth"]["audience"],"CONSOLE_MCP_OAUTH_ISSUER":c["oauth"]["issuer"],
                    "CONSOLE_MCP_OAUTH_REQUIRED_SCOPE":"console:read","CONSOLE_MCP_OAUTH_READ_SCOPE":"console:read",
                    "CONSOLE_MCP_OAUTH_WRITE_SCOPE":"console:write"})
        if "jwksUri" in c["oauth"]:
            env["CONSOLE_MCP_OAUTH_JWKS_URI"] = c["oauth"]["jwksUri"]
    if "uploadRoot" in s:
        env["BROWSER_MCP_UPLOAD_ROOT"] = s["uploadRoot"]
    # Systemd env syntax is not shell. All values are validated single-line; quote consistently.
    environment = "".join(key+"='"+env[key]+"'\n" for key in sorted(env))
    return {"console-mcp.service": unit.encode(), "console-mcp.env":environment.encode(), "site.json":encode(s)}

def plan(m):
    selected=set(m["profiles"])
    result = {"schemaVersion":1,"profiles":{
        key: {"status": "NOT_SELECTED" if key not in selected else ("BLOCKED" if p["gate"] else "PLANNED"),
              "requires":p["requires"],"units":p["units"],"gate":p["gate"] if key in selected else None}
        for key,p in PROFILES.items()},
        "writesHost":False, "startsServices":False, "enablesServices":False,
        "publicIngress":False}
    if CORE in selected:
        result["coreFiles"] = {name:raw.decode() for name,raw in render_core(m).items()}
        result["credentials"] = "FRESH_ROOT_ONLY_TOKEN_AT_INSTALL; NOT_INCLUDED_IN_PLAN"
        result["sourceCommit"] = m["console"]["sourceCommit"]
        result["runtimeManifestSha256"] = m["console"]["runtimeManifestSha256"]
        result["ports"] = [{"port":p,"bind":"127.0.0.1"} for p in profile_ports(m)]
        result["ingress"] = "PRIVATE_OPENAI_TUNNEL" if private_profile(m) else "LOCAL_OAUTH_AND_CODEX"
    return result

def gate(m):
    require(m["profiles"] == [CORE], "SELECTED_PROFILES_NOT_NATIVE_QUALIFIED")
    require(m["console"]["site"]["stateRoot"] == "/var/lib/console-mcp",
            "ALTERNATE_STATE_ROOT_PENDING_RUNTIME_QUALIFICATION")
    require("desktop" not in m["console"]["site"] and "uploadRoot" not in m["console"]["site"],
            "DESKTOP_OR_UPLOAD_PROFILE_NOT_SELECTED")

def run(args, timeout=20, accepted=(0,)):
    # A root mutation cannot take executable identities from caller PATH or ENV.
    env = {"PATH":"/usr/bin:/bin:/usr/sbin:/sbin","LANG":"C","LC_ALL":"C","HOME":"/root"}
    p = subprocess.run(args,capture_output=True,text=True,timeout=timeout,env=env)
    require(p.returncode in accepted, "COMMAND_FAILED:" + str(args[0]) + ":" + str(p.returncode))
    return p.stdout.strip(), p.returncode

def node_check(node, trusted=False):
    node = path_value(str(node))
    require(node.resolve(strict=True) == node and node.is_file() and os.access(node,os.X_OK), "NODE_NOT_CANONICAL_EXECUTABLE")
    if trusted:
        protected_chain(node)
    version, _ = run([str(node),"--version"])
    require(re.fullmatch(r"v22\.\d+\.\d+",version), "NODE22_REQUIRED")
    return version

def source_check(c):
    source=Path(c["sourceRoot"])
    require(source.resolve(strict=True)==source and source.is_dir(), "SOURCE_CHECKOUT_INVALID")
    # Never invoke git against the operator's mutable checkout from root.
    require(os.geteuid()!=0, "SOURCE_CHECK_AS_UNPRIVILEGED_OWNER")
    env = {"PATH":"/usr/bin:/bin","HOME":str(Path.home()),"GIT_OPTIONAL_LOCKS":"0","LANG":"C"}
    def git(*args):
        p=subprocess.run(["/usr/bin/git","-C",str(source),*args],capture_output=True,text=True,env=env,timeout=10)
        require(p.returncode==0,"SOURCE_GIT_CHECK_FAILED")
        return p.stdout.strip()
    require(git("rev-parse","HEAD")==c["sourceCommit"] and not git("status","--porcelain","--untracked-files=no"),
            "SOURCE_PIN_OR_TRACKED_STATE_MISMATCH")

def verify_release(c):
    root=Path(c["site"]["deploymentRoot"])
    protected_chain(root,directory=True)
    release=root/"release.json"
    raw=read_bounded(release,32*1024**2,trusted=True)
    require(digest(raw)==c["runtimeManifestSha256"], "RELEASE_MANIFEST_PIN_MISMATCH")
    m=decode(raw)
    shape(m,{"sourceCommit","files","buildFingerprint","lockfileSha256"})
    require(m["sourceCommit"]==c["sourceCommit"] and type(m["files"]) is dict and 0<len(m["files"])<=100000,
            "RELEASE_SOURCE_OR_INVENTORY_MISMATCH")
    require(type(m["buildFingerprint"]) is str and re.fullmatch(r"[a-f0-9]{16,64}",m["buildFingerprint"])
            and m["lockfileSha256"]==m["files"].get("package-lock.json"), "RELEASE_BUILD_EVIDENCE_INVALID")
    expected=m["files"]; actual={}; fingerprint=hashlib.sha256()
    for p in sorted(root.rglob("*"), key=lambda p:p.relative_to(root).as_posix()):
        rel=p.relative_to(root).as_posix()
        if rel=="release.json":
            continue
        st=p.lstat()
        require(st.st_uid==0 and (stat.S_ISLNK(st.st_mode) or not st.st_mode&0o022),
                "UNTRUSTED_RELEASE_MEMBER:" + rel)
        if stat.S_ISLNK(st.st_mode):
            target=p.resolve(strict=True)
            require(root in target.parents and not target.is_dir(), "OUTSIDE_OR_DIRECTORY_RELEASE_LINK:" + rel)
            actual[rel]="link:"+os.readlink(p)
        elif stat.S_ISREG(st.st_mode):
            require(st.st_nlink==1 and st.st_size<=256*1024**2 and not st.st_mode&0o6000,
                    "UNTRUSTED_RELEASE_FILE:" + rel)
            raw_member=read_bounded(p,256*1024**2,trusted=True)
            actual[rel]=digest(raw_member)
            if rel.startswith("dist/"):
                fingerprint.update(rel[5:].encode());fingerprint.update(b"\0");fingerprint.update(raw_member);fingerprint.update(b"\0")
        else:
            require(stat.S_ISDIR(st.st_mode),"RELEASE_MEMBER_TYPE_INVALID")
    require(actual==expected and fingerprint.hexdigest()[:16]==m["buildFingerprint"], "RELEASE_INVENTORY_OR_FINGERPRINT_MISMATCH")
    require(all(name in expected and PIN.fullmatch(expected[name]) for name in
                ("dist/index.js","package-lock.json","policy/allowed-root.json")),
            "RELEASE_REQUIRED_MEMBERS_MISSING")
    # Fresh product deployment requires MCPP-40 runtime site reader. Do not adapt legacy source at installation.
    require(any(name in expected for name in ("dist/Policy/LinuxSiteConfig.js",)),
            "PROTECTED_SITE_CONFIG_RUNTIME_REQUIRED_MCPP_40")
    for child in ("run","log","transcript"):
        protected_chain(root/"var"/child,directory=True)
    return m

def identity(c):
    s=c["site"]
    try:
        u=pwd.getpwnam(c["serviceUser"]); g=grp.getgrnam(c["serviceGroup"]); owner=pwd.getpwuid(s["ownerUid"])
        shared=grp.getgrgid(s["sharedGid"])
    except KeyError:
        raise Refused("PREPROVISION_EXPLICIT_DEDICATED_IDENTITY") from None
    gids=os.getgrouplist(u.pw_name,u.pw_gid)
    require(u.pw_uid==s["serviceUid"] and u.pw_gid==g.gr_gid and u.pw_uid!=owner.pw_uid
            and u.pw_shell in ("/usr/sbin/nologin","/sbin/nologin","/bin/false")
            and shared.gr_gid in gids and u.pw_dir==s["stateRoot"]
            and g.gr_gid>0 and shared.gr_name not in DANGEROUS and set(gids)<={g.gr_gid,shared.gr_gid}
            and all(grp.getgrgid(v).gr_name not in DANGEROUS for v in gids), "SERVICE_IDENTITY_OR_GROUPS_INVALID")
    # Refuse misleading shared workspace if service cannot traverse/write with exact privileges.
    w=Path(s["workspaceRoot"])
    require(w.resolve(strict=True)==w and w.is_dir() and w.stat().st_uid==owner.pw_uid,
            "WORKSPACE_OWNER_OR_PATH_INVALID")
    for flag in ("-r","-w","-x"):
        run(["/usr/sbin/runuser","-u",u.pw_name,"--","/usr/bin/test",flag,str(w)])
    run(["/usr/sbin/runuser","-u",u.pw_name,"--","/usr/bin/test","-r",s["deploymentRoot"]+"/dist/index.js"])
    run(["/usr/sbin/runuser","-u",u.pw_name,"--","/usr/bin/test","-x",c["nodePath"]])
    return u.pw_uid,g.gr_gid

def listeners(ports=PORTS):
    output,_=run(["/usr/bin/ss","-H","-ltnp"])
    found={}
    for line in output.splitlines():
        items=line.split()
        if len(items)<5:continue
        addr=items[3];p=addr.rsplit(":",1)[-1]
        if p.isdecimal() and int(p) in ports:
            found.setdefault(int(p),[]).append((addr,line))
    return found

def listeners_for(m):
    return listeners((*PORTS,loop_consumer_port(m))) if loop_consumer_port(m) else listeners()

def fresh_authority():
    # This CLI only installs onto an unoccupied singleton. Existing protected runtime migration
    # belongs to its canonical owner release controller. Never adopt or alter it here.
    require(not os.path.lexists(LEGACY_CONTROLLER) and not os.path.lexists("/etc/systemd/system/console-mcp.service.d"),
            "EXISTING_RELEASE_OR_DROPIN_AUTHORITY")
    for profile in PROFILES.values():
        for unit in profile["units"]:
            if unit.startswith("native-bootstrap"):
                continue  # independent already-provisioned bootstrap is not ours to stop or alter
            output,_=run(["/usr/bin/systemctl","show","-p","LoadState","--value",unit],accepted=(0,1,4))
            require(output=="not-found","EXISTING_CONSOLE_UNIT:"+unit)
    require(not listeners(),"CONSOLE_PORT_CONFLICT")

def write_new(path, raw, mode=0o644):
    # Root-only parent; O_EXCL and O_NOFOLLOW prevent adoption/replacement.
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,mode),"wb") as f:
        os.fchmod(f.fileno(),mode);f.write(raw);f.flush();os.fsync(f.fileno())
    sync(path.parent)

def sync(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)

def save_journal(j):
    # replace only our protected journal, never a caller-supplied path
    protected_chain(JOURNAL,private=True)
    tmp=JOURNAL.with_name(".profile-install-"+secrets.token_hex(10))
    write_new(tmp,encode(j),0o600)
    os.replace(tmp,JOURNAL);sync(CONFIG)

def owned_path(key):
    require(key in ("console-mcp.service","console-mcp.env","credentials.env","credentials.token","credentials.loop-token","site.json"), "JOURNAL_MEMBER_INVALID")
    return (SYSTEM if key.endswith(".service") else CONFIG)/key

def check_installed(j, partial=False):
    require(type(j) is dict and set(j)=={"schemaVersion","manifestPin","phase","files","started"}
            and j["schemaVersion"]==1 and j["phase"] in ("installing","installed","activating","active","rolling-back")
            and type(j["started"]) is bool and type(j["files"]) is dict
            and set(j["files"]) in ({"console-mcp.service","console-mcp.env","site.json","credentials.env"},
                                    {"console-mcp.service","console-mcp.env","site.json","credentials.token"},
                                    {"console-mcp.service","console-mcp.env","site.json","credentials.token","credentials.loop-token"}),
            "JOURNAL_SCHEMA_INVALID")
    for key, expected in j["files"].items():
        require(type(expected) is str and PIN.fullmatch(expected),"JOURNAL_PIN_INVALID")
        p=owned_path(key)
        if partial and not os.path.lexists(p):continue
        require(digest(read_bounded(p,trusted=True,private=key.startswith("credentials.")))==expected,
                "INSTALLED_PROFILE_DRIFT:"+key)
    require(not os.path.lexists(SYSTEM/"console-mcp.service.d"),"UNEXPECTED_CORE_DROPIN")

def read_journal(pin):
    j=decode(read_bounded(JOURNAL, trusted=True,private=True))
    check_installed(j,j.get("phase") in ("installing","rolling-back"))
    require(j["manifestPin"]==pin,"INSTALL_MANIFEST_CHANGED")
    return j

def state_dirs(s, uid, gid):
    root=Path(s["stateRoot"])
    protected_chain(root.parent,directory=True)
    require(not os.path.lexists(root), "STATE_ROOT_ALREADY_EXISTS_OPERATOR_REVIEW_REQUIRED")
    # Create the hierarchy while its parent remains root-only; transfer root last.
    root.mkdir(mode=0o700)
    for child in ("run","log","transcript"):
        p=root/child
        p.mkdir(mode=0o750)
        fd=os.open(p,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try: os.fchown(fd,uid,gid);os.fchmod(fd,0o750)
        finally: os.close(fd)
    fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try: os.fchown(fd,uid,gid);os.fchmod(fd,0o750)
    finally: os.close(fd)
    sync(root.parent)

def verify_unit_syntax(raw):
    # A temporary directory holds only nonsecret unit content before root installation.
    import tempfile
    with tempfile.TemporaryDirectory(prefix="console-profile-verify-",dir="/run") as tmp:
        unit=Path(tmp)/"console-mcp.service"
        write_new(unit,raw)
        run(["/usr/bin/systemd-analyze","verify",str(unit)])

def install(m,pin):
    gate(m); c=m["console"]
    if os.path.lexists(JOURNAL):
        j=read_journal(pin)
        require(j["phase"] in ("installed","active"),"RECOVER_INTERRUPTED_PROFILE_WITH_ROLLBACK")
        verify_release(c)
        return {"status":"ALREADY_INSTALLED", "phase": j["phase"]}
    require(not os.path.lexists(CONFIG),"CONFIG_ROOT_OCCUPIED")
    fresh_authority()
    if loop_consumer_port(m):require(not listeners_for(m),"CONSOLE_PORT_CONFLICT")
    protected_chain(SYSTEM,directory=True)
    verify_release(c);node_check(c["nodePath"],trusted=True)
    uid,gid=identity(c)
    require(not os.path.lexists(c["site"]["stateRoot"]), "STATE_ROOT_ALREADY_EXISTS_OPERATOR_REVIEW_REQUIRED")
    content=render_core(m)
    content[credential_name(m)]=(("" if private_profile(m) else "CONSOLE_MCP_BEARER_TOKEN=")+secrets.token_hex(32)+"\n").encode()
    if loop_consumer_port(m):content["credentials.loop-token"]=(secrets.token_hex(32)+"\n").encode()
    verify_unit_syntax(content["console-mcp.service"])
    protected_chain(CONFIG.parent,directory=True)
    CONFIG.mkdir(mode=0o755);CONFIG.chmod(0o755)
    journal={"schemaVersion":1,"manifestPin":pin,"phase":"installing","started":False,
             "files":{key:digest(raw) for key,raw in content.items()}}
    write_new(JOURNAL,encode(journal),0o600)
    state_dirs(c["site"],uid,gid)
    for key in ("site.json","console-mcp.env",*credential_names(m),"console-mcp.service"):
        write_new(owned_path(key),content[key],0o600 if key.startswith("credentials.") else 0o644)
    run(["/usr/bin/systemctl","daemon-reload"])
    journal["phase"]="installed";save_journal(journal)
    return {"status":"INSTALLED_NOT_STARTED_NOT_ENABLED"}

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None

def request(port,path,body=None,token=None,protocol=None):
    headers={"Accept":"application/json, text/event-stream"}
    if body is not None:headers["Content-Type"]="application/json"
    if token:headers["Authorization"]="Bearer "+token
    if protocol:headers["MCP-Protocol-Version"]=protocol
    req=urllib.request.Request("http://127.0.0.1:"+str(port)+path,
                               data=None if body is None else encode(body),headers=headers)
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def expired(_signum,_frame):raise TimeoutError("LOCAL_MCP_DEADLINE")
    require(signal.getitimer(signal.ITIMER_REAL)==(0.0,0.0),"DEADLINE_TIMER_BUSY")
    previous=signal.signal(signal.SIGALRM,expired)
    try:
        signal.setitimer(signal.ITIMER_REAL,6)
        with opener.open(req,timeout=4) as r:
            if body is not None and body.get("method")=="notifications/initialized":
                require(r.status==202,"MCP_INITIALIZED_NOTIFICATION_NOT_ACCEPTED")
                return r.status,None
            require(r.status==200,"HTTP_RESPONSE_UNEXPECTED")
            if "text/event-stream" in r.headers.get("Content-Type",""):
                size=0;lines=[]
                while size<2*1024**2:
                    line=r.readline(2*1024**2-size+1);size+=len(line)
                    require(line and size<=2*1024**2,"RPC_RESPONSE_BUDGET")
                    if not line.strip() and lines:
                        event=decode(b"\n".join(lines));lines=[]
                        if type(event) is dict and event.get("id")==body.get("id"):
                            return r.status,event
                    if line.startswith(b"data:"):lines.append(line[5:].strip())
                raise Refused("RPC_RESPONSE_BUDGET")
            raw=r.read(2*1024**2+1)
            require(len(raw)<=2*1024**2,"RPC_RESPONSE_BUDGET")
            return r.status,decode(raw)
    except urllib.error.HTTPError as e:
        return e.code,None
    finally:
        signal.setitimer(signal.ITIMER_REAL,0);signal.signal(signal.SIGALRM,previous)

def rpc_list(port,token):
    q={"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05",
        "capabilities":{},"clientInfo":{"name":"fresh-profile-doctor","version":"1"}}}
    status,hello=request(port,"/mcp",q,token)
    require(status==200 and type(hello) is dict and hello.get("id")==1
            and type(hello.get("result")) is dict,"MCP_INITIALIZE_FAILED")
    protocol=hello["result"].get("protocolVersion")
    require(type(protocol) is str and re.fullmatch(r"20\d\d-\d\d-\d\d",protocol),"MCP_PROTOCOL_INVALID")
    require(request(port,"/mcp",{"jsonrpc":"2.0","method":"notifications/initialized"},token,protocol)[0]==202,
            "MCP_NOTIFICATION_FAILED")
    status,response=request(port,"/mcp",{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}},token,protocol)
    require(status==200 and type(response) is dict and response.get("id")==2 and
            isinstance(response.get("result"),dict) and isinstance(response["result"].get("tools"),list)
            and response["result"]["tools"],"AUTHENTICATED_MCP_TOOL_LIST_FAILED")
    return protocol,response["result"]["tools"]


def loaded_core():
    output,_=run(["/usr/bin/systemctl","show","console-mcp.service","-p","MainPID","-p","ActiveState",
                  "-p","FragmentPath","-p","DropInPaths","-p","NeedDaemonReload"])
    fields=dict(line.split("=",1) for line in output.splitlines() if "=" in line)
    require(fields.get("FragmentPath")==str(SYSTEM/"console-mcp.service")
            and fields.get("DropInPaths")=="" and fields.get("NeedDaemonReload")=="no", "LOADED_CORE_UNIT_MISMATCH")
    return fields

def process_identity(pid,c):
    root=Path("/proc")/pid
    def sample():
        # Only identity metadata; never read environment, argv or credentials.
        stat_line=(root/"stat").read_text()
        start=stat_line[stat_line.rindex(")")+2:].split()[19]
        fields=dict(line.split(":",1) for line in (root/"status").read_text().splitlines() if ":" in line)
        return start,fields,os.readlink(root/"exe"),os.readlink(root/"cwd")
    start,fields,exe,cwd=sample();last=sample()[0]
    uid=c["site"]["serviceUid"];gid=grp.getgrnam(c["serviceGroup"]).gr_gid
    require(start==last and exe==c["nodePath"] and cwd==c["site"]["deploymentRoot"]
            and [int(x) for x in fields["Uid"].split()]==[uid]*4
            and [int(x) for x in fields["Gid"].split()]==[gid]*4
            and set(map(int,fields["Groups"].split()))<={gid,c["site"]["sharedGid"]}
            and int(fields["CapEff"].strip(),16)==0 and fields["NoNewPrivs"].strip()=="1",
            "LIVE_CORE_PROCESS_IDENTITY_OR_CONFINEMENT_MISMATCH")

def doctor(m,pin):
    j=read_journal(pin)
    require(j["phase"] in ("activating","active"), "PROFILE_NOT_ACTIVATED")
    fields=loaded_core()
    pid=fields.get("MainPID","")
    require(fields.get("ActiveState")=="active" and pid.isdecimal() and int(pid)>0
            and fields.get("FragmentPath")==str(SYSTEM/"console-mcp.service"),"LOADED_CORE_UNIT_MISMATCH")
    process_identity(pid,m["console"])
    current=listeners_for(m)
    require(set(current)==set(profile_ports(m)) and all(addr=="127.0.0.1:"+str(p)
            and re.search(r"\bpid="+pid+r",",row) for p, rows in current.items() for addr,row in rows),
            "LISTENER_SCOPE_OR_PID_MISMATCH")
    token_raw=read_bounded(CONFIG/credential_name(m),trusted=True,private=True)
    # Actual request through each endpoint. Never reveal tokens or RPC bodies.
    q={"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}
    require(all(request(port,"/mcp",q)[0]==401 for port in profile_ports(m)),"UNAUTHENTICATED_REQUEST_NOT_DENIED")
    if private_profile(m):
        require(re.fullmatch(rb"[a-f0-9]{64}\n",token_raw),"CREDENTIAL_FORMAT_INVALID")
        token=token_raw.decode().strip()
        require(request(PRIVATE_PORT,"/mcp",q,secrets.token_hex(32))[0]==401,"WRONG_PRIVATE_TOKEN_NOT_DENIED")
        protocol,tools=rpc_list(PRIVATE_PORT,token)
        require(0<len(tools)<=256 and all(type(t) is dict and type(t.get("name")) is str for t in tools),
                "PRIVATE_CATALOG_INVALID")
        require(len({t["name"] for t in tools})==len(tools),"PRIVATE_CATALOG_DUPLICATE")
        if m["console"]["privateTunnel"]["scope"]=="read":
            require(all(t.get("annotations",{}).get("readOnlyHint") is True for t in tools),
                    "PRIVATE_READ_CATALOG_MUTATION")
        status,health=request(PRIVATE_PORT,"/mcp",{"jsonrpc":"2.0","id":3,"method":"tools/call",
            "params":{"name":"read_.system.console.health","arguments":{}}},token,protocol)
        require(status==200 and type(health) is dict and health.get("id")==3 and
                health.get("result",{}).get("structuredContent",{}).get("ok") is True,
                "PRIVATE_AUTHENTICATED_HEALTH_FAILED")
        result={"oauthAuthenticated":"NOT_SELECTED","bearerAuthenticated":[PRIVATE_PORT],
                "privateCatalogCount":len(tools),"outboundTunnel":"OPERATOR_ENROLLMENT_PENDING"}
        if loop_consumer_port(m):
            port=loop_consumer_port(m)
            raw=read_bounded(CONFIG/"credentials.loop-token",trusted=True,private=True)
            require(re.fullmatch(rb"[a-f0-9]{64}\n",raw),"LOOP_TOKEN_FORMAT_INVALID")
            internal=raw.decode().strip()
            require(internal!=token and request(port,"/mcp",q,token)[0]==401 and request(PRIVATE_PORT,"/mcp",q,internal)[0]==401,
                    "LOOP_CREDENTIAL_CROSS_PROFILE_DENIAL_FAILED")
            iprotocol,itools=rpc_list(port,internal)
            names={"read_.system.console.health","read_.browser.chatgpt.composer.preflight","write.browser.session.input.draft",
                   "write.browser.session.submit","read_.browser.chatgpt.answer.settle","read_.browser.session.control.inventory",
                   "write.browser.session.control.copy","write.browser.session.control.activate"}
            require(len(itools)==len(names) and {t["name"] for t in itools}==names,"LOOP_ATOMIC_CATALOG_INVALID")
            status,ih=request(port,"/mcp",{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"read_.system.console.health","arguments":{}}},internal,iprotocol)
            info=ih.get("result",{}).get("structuredContent",{}) if type(ih) is dict else {}
            require(status==200 and info.get("ok") is True and info.get("pid")==int(pid),"LOOP_ATOMIC_SAME_PROCESS_REQUIRED")
            result["loopConsumer"]={"port":port,"catalogCount":len(itools),"authenticated":True,"samePid":True}
    else:
        require(re.fullmatch(rb"CONSOLE_MCP_BEARER_TOKEN=[a-f0-9]{64}\n",token_raw),"CREDENTIAL_FORMAT_INVALID")
        token=token_raw.decode().split("=",1)[1].strip()
        for port in (3334,3335):rpc_list(port,token)
        status,meta=request(3333,"/.well-known/oauth-protected-resource")
        require(status==200 and type(meta) is dict and meta.get("resource")==m["console"]["oauth"]["publicOrigin"]
                and meta.get("authorization_servers")==[m["console"]["oauth"]["issuer"]+"/"],
                "OAUTH_RESOURCE_METADATA_MISMATCH")
        result={"oauthAuthenticated":"OPERATOR_TOKEN_QUALIFICATION_PENDING","bearerAuthenticated":[3334,3335]}
    require(loaded_core().get("MainPID")==pid, "CORE_PID_CHANGED_DURING_QUALIFICATION")
    process_identity(pid,m["console"])
    return {"status":"LOCAL_CORE_READY", **result,"unauthenticatedDenied":list(profile_ports(m)),
            "optional":{key:"NOT_SELECTED" for key in PROFILES if key!=CORE},
            "publicIngress":False}

def activate(m,pin):
    gate(m);j=read_journal(pin)
    if j["phase"]=="active":
        return doctor(m,pin)
    require(j["phase"]=="installed","ROLLBACK_INTERRUPTED_PROFILE_FIRST")
    verify_release(m["console"]);node_check(m["console"]["nodePath"], trusted=True)
    identity(m["console"])
    require(not os.path.lexists(LEGACY_CONTROLLER), "EXISTING_RELEASE_AUTHORITY")
    require(not listeners_for(m),"CONSOLE_PORT_CONFLICT")
    # Fresh install starts only its own unit, not enable-on-boot. Startup journal is recorded first.
    state=loaded_core().get("ActiveState")
    require(state=="inactive","UNEXPECTED_CORE_EXISTING_RUNTIME")
    j["phase"]="activating";j["started"]=True;save_journal(j)
    try:
        run(["/usr/bin/systemctl","start","console-mcp.service"],timeout=45)
        for _ in range(10):
            try: result=doctor(m,pin);break
            except (Refused,OSError,TimeoutError,urllib.error.URLError):
                time.sleep(1)
        else:
            raise Refused("LOCAL_CORE_QUALIFICATION_FAILED")
    except Exception:
        # Exact own unit only, leave staged state and journal for checked rollback.
        run(["/usr/bin/systemctl","stop","console-mcp.service"],timeout=45)
        j["phase"]="installed";j["started"]=False;save_journal(j)
        raise
    j["phase"]="active";save_journal(j)
    result["bootEnabled"]=False
    return result

def rollback(m,pin):
    gate(m)
    if not os.path.lexists(CONFIG):return {"status":"NO_PROFILE_INSTALLED_NO_MUTATION"}
    j=read_journal(pin)
    require(not os.path.lexists(LEGACY_CONTROLLER), "EXISTING_RELEASE_AUTHORITY")
    require(set(p.name for p in CONFIG.iterdir())<={"profile-install.json","site.json","console-mcp.env",*credential_names(m)},
            "UNEXPECTED_CONFIG_MEMBER")
    if os.path.lexists(owned_path("console-mcp.service")):
        state,_=run(["/usr/bin/systemctl","is-enabled","console-mcp.service"],accepted=(0,1,3,4))
        require(state in ("disabled","not-found",""),"OPERATOR_ENABLEMENT_DO_NOT_REMOVE")
        if j["started"]:
            loaded_core()
            run(["/usr/bin/systemctl","stop","console-mcp.service"],timeout=45)
        else:
            active,_=run(["/usr/bin/systemctl","is-active","console-mcp.service"],accepted=(0,3,4))
            require(active in ("inactive","unknown","failed"),"UNEXPECTED_CORE_EXISTING_RUNTIME")
    j["phase"]="rolling-back";j["started"]=False;save_journal(j)
    for key in ("console-mcp.service","site.json","console-mcp.env",*credential_names(m)):
        target=owned_path(key)
        if os.path.lexists(target):
            require(digest(read_bounded(target,trusted=True,private=key.startswith("credentials.")))==j["files"][key],
                    "ROLLBACK_DRIFT")
            target.unlink();sync(target.parent)
    JOURNAL.unlink();sync(CONFIG)
    CONFIG.rmdir();sync(CONFIG.parent)
    run(["/usr/bin/systemctl","daemon-reload"])
    return {"status":"ROLLED_BACK_OWN_PROFILE", "stateAndReleasedArtifactRetained":True}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase",choices=("plan","check","install","activate","doctor","rollback"))
    parser.add_argument("--manifest",required=True)
    args=parser.parse_args()
    mutate=args.phase in ("install","activate","rollback")
    privileged=mutate or args.phase=="doctor"
    require(sys.platform=="linux","LINUX_ONLY")
    require(not privileged or (os.getuid()==os.geteuid()==0 and sys.flags.isolated),
            "ROOT_ISOLATED_PYTHON_ADMIN_REQUIRED")
    path=Path(args.manifest)
    if privileged:
        # A mutable source checkout is never executed with root. Operator installs reviewed infrastructure script
        # plus canonical service template under a protected root first.
        protected_chain(Path(__file__).resolve())
        protected_chain(BASE/"service/console-mcp.service")
    raw=read_bounded(path,trusted=privileged)
    m=validate(decode(raw));pin=digest(raw)
    if args.phase=="plan":
        result=plan(m)
    elif args.phase=="check":
        result=plan(m)
        if CORE in m["profiles"]:
            c=m["console"];source_check(c);result["nodeVersion"]=node_check(c["nodePath"])
        result["sourceCheck"]="PASSED" if CORE in m["profiles"] else "NOT_SELECTED"
        result["nativeReadiness"]="NOT_CHECKED"
    else:
        # Fixed root-owned lock path, not caller-configurable. No lock for a read-only check/plan.
        protected_chain(LOCK.parent,directory=True)
        fd=os.open(LOCK,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
        try:
            protected(LOCK,private=True);fcntl.flock(fd,fcntl.LOCK_EX)
            if args.phase=="doctor":gate(m);verify_release(m["console"])
            result={"install":install,"activate":activate,"doctor":doctor,"rollback":rollback}[args.phase](m,pin)
        finally:os.close(fd)
    print(json.dumps(result,sort_keys=True,indent=2))

if __name__=="__main__":
    try:main()
    except (Refused,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as e:
        # Don't echo JSON values, request headers, response payloads, or subprocess output.
        reason=str(e) if isinstance(e,Refused) else type(e).__name__
        print("PROFILE_INSTALL_REFUSED:"+reason,file=sys.stderr)
        raise SystemExit(1)

