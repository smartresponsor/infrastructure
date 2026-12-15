"""Nonexecuting composition of verified successor observations.
A trusted nonroot caller supplies verified source identities/inventories,
protected operator/build observations and independently approved code pins.
"""
import hashlib
import os
from pathlib import Path

REPOS = {"console", "infrastructure", "deployment"}


def require(ok, reason):
    if not ok:
        raise ValueError("PREMERGE_SUCCESSOR_" + reason)


def compose(raw, *, approved_sha256, expected_run_id, now, sources, repos,
            operator_pins, build_pins, assembler_path, assembler_sha256,
            parser, contract):
    """No signature/nonce authority. Reuse only pinned protected assembler code.

    Imported bare repo custody and verified identities must be established
    independently by the caller. No candidate code is imported or built.
    """
    require(os.getuid() != 0 and os.geteuid() != 0, "COMPOSITION_ROOT")
    require(set(sources) == REPOS and set(repos) == REPOS, "COMPOSITION_SOURCES")
    require(len({str(Path(p).resolve()) for p in repos.values()}) == 3, "COMPOSITION_REPO_ALIAS")
    identities, inventories = {}, {}
    git = parser["git"]
    for owner, (identity, files) in sources.items():
        contract["source"](identity)
        require(contract["inventory"](files) == identity["inventorySha256"], "COMPOSITION_INVENTORY")
        require(git(repos[owner], "rev-parse", identity["commit"]+"^{tree}").decode().strip()
                == identity["tree"], "COMPOSITION_TREE")
        identities[owner], inventories[owner] = identity, files

    def read(owner, path):
        entry = inventories[owner].get(path)
        require(entry is not None, "COMPOSITION_MEMBER")
        data = git(repos[owner], "cat-file", "blob", entry["blob"])
        require(hashlib.sha256(data).hexdigest() == entry["sha256"]
                and hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
                == entry["blob"], "COMPOSITION_BLOB")
        return data

    assembler = Path(assembler_path)
    require(contract["hex_pin"](assembler_sha256, 64)
            and operator_pins.get("assemble-operators.py") == assembler_sha256
            and inventories["deployment"].get("release/assemble-operators.py", {}).get("sha256")
            == assembler_sha256, "COMPOSITION_ASSEMBLER_PIN")
    # Historical digest enforces protected root-owned paths and stable bytes.
    # Compile the independently pinned protected bytes, never candidate code.
    check = parser["digest"]
    require(check(assembler, 1024*1024) == assembler_sha256, "COMPOSITION_ASSEMBLER_CUSTODY")
    code = assembler.read_bytes()
    require(hashlib.sha256(code).hexdigest() == assembler_sha256, "COMPOSITION_ASSEMBLER_DRIFT")
    ns = {"__name__":"_trusted_successor_assembler", "__file__":str(assembler)}
    exec(compile(code, str(assembler), "exec"), ns)
    manifest, _, _ = ns["collect_sources"](
        repos["deployment"], identities["deployment"]["commit"],
        repos["infrastructure"], identities["infrastructure"]["commit"], reader=git)
    require(check(assembler, 1024*1024) == assembler_sha256, "COMPOSITION_ASSEMBLER_DRIFT")
    require(manifest["status"] == "CANONICAL_OPERATOR_SOURCES_VERIFIED"
            and manifest["deploymentAuthorized"] is False, "COMPOSITION_ASSEMBLER_RESULT")

    groups = {"operators":{}, "additionalSources":{}, "runtimeAssets":{}}
    for group, items in (("operators", manifest["files"]), ("additionalSources", manifest["additionalSources"])):
        for name, item in items.items():
            dest = "ops/ubuntu/deployment/"+name if group == "operators" else name
            owner, path = item["repository"], item["path"]
            selected = inventories[owner].get(path)
            require(selected == {k:item[k] for k in contract["MEMBER_FIELDS"]}, "COMPOSITION_MAPPING_DRIFT")
            groups[group][dest] = dict(item, commit=identities[owner]["commit"])
    for dest, path in contract["SCANNERS"].items():
        read("infrastructure", path)
        groups["runtimeAssets"][dest] = dict(inventories["infrastructure"][path],
            repository="infrastructure", commit=identities["infrastructure"]["commit"], path=path)

    policy = contract["load"](read("console", "policy/allowed-check.json"))
    for name, script, timeout, paths in (
        ("security_static_scan", "tool/security-scan.ps1", 600000, ("tool/security-scan.ps1",)),
        ("security_fleet_scan", "tool/security-scan-fleet.ps1", 1800000, tuple(contract["SCANNERS"])),
    ):
        expected = {"command":"pwsh",
            "args":["-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass","-File",script],
            "cwdMode":"workspaceRoot","timeoutMs":timeout,
            "runtimeAssetSha256":{p:groups["runtimeAssets"][p]["sha256"] for p in paths}}
        require(contract["canonical"](policy.get("checks",{}).get(name))
                == contract["canonical"](expected), "COMPOSITION_SCANNER_POLICY")
    require(set(build_pins) == {"cacheManifestSha256","toolchainSha256","buildContractSha256"},
            "COMPOSITION_BUILD_OBSERVATIONS")
    observed = dict(sources=identities, inventories=inventories, members=groups,
                    operators=operator_pins, lockfileSha256=hashlib.sha256(read("console","package-lock.json")).hexdigest(),
                    **build_pins)
    return contract["validate"](raw, approved_sha256=approved_sha256,
        expected_run_id=expected_run_id, now=now, observed=observed)
