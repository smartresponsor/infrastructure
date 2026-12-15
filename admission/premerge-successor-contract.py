"""Pure v4 input/inventory contract. No signature issuer, root dispatch or receipt.

All observations and the approved raw record digest MUST originate from
independent protected verification in a future caller. Matching caller-made
data is not authorization. This module performs no IO or live admission.
"""
import hashlib
import json
import re

REPOSITORIES = {"console", "infrastructure", "deployment"}
OPERATORS = {"premerge-admission.py", "premerge-bwrap-launcher.py",
             "premerge-provision.py", "assemble-operators.py"}
SCANNERS = {"tool/security-scan.ps1": "scanner/security-scan.ps1",
            "tool/security-scan-fleet.ps1": "scanner/security-scan-fleet.ps1"}
PROVENANCE = "ops/ubuntu/deployment/premerge-successor-provenance.json"
MEMBER_FIELDS = {"blob", "mode", "sha256"}
SOURCE_FIELDS = {"commit", "tree", "bundleSha256", "signerFingerprint", "inventorySha256"}
RECORD_FIELDS = {"schemaVersion", "kind", "runId", "expiresAt", "sources", "operators",
                 "members", "lockfileSha256", "cacheManifestSha256", "toolchainSha256",
                 "buildContractSha256", "activationEligible"}
OBSERVATION_FIELDS = {"sources", "operators", "members", "inventories", "lockfileSha256",
                      "cacheManifestSha256", "toolchainSha256", "buildContractSha256"}


def require(ok, reason):
    if not ok:
        raise ValueError("PREMERGE_SUCCESSOR_" + reason)


def shape(value, keys, reason):
    require(type(value) is dict and set(value) == keys, reason)


def hex_pin(value, size):
    return type(value) is str and re.fullmatch("[0-9a-f]{" + str(size) + "}", value) is not None


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "DUPLICATE_KEY")
        result[key] = value
    return result


def load(raw):
    require(type(raw) is bytes and 0 < len(raw) <= 4 * 1024 * 1024, "RECORD_SIZE")
    def invalid(_):
        raise ValueError("PREMERGE_SUCCESSOR_NONFINITE")
    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def path_ok(value):
    return (type(value) is str and 0 < len(value) <= 512
            and not re.search(r"[\\\x00-\x1f\x7f:]", value)
            and all(part not in ("", ".", "..") for part in value.split("/")))


def member(value):
    shape(value, MEMBER_FIELDS, "MEMBER_SCHEMA")
    require(hex_pin(value["blob"], 40) and hex_pin(value["sha256"], 64)
            and value["mode"] in ("100644", "100755"), "MEMBER_PIN")


def inventory(value):
    require(type(value) is dict and 0 < len(value) <= 150000, "INVENTORY_SIZE")
    for name, item in value.items():
        require(path_ok(name), "MEMBER_PATH")
        member(item)
    # No file may be a parent of another file.
    for name in value:
        parts = name.split("/")
        require(not any("/".join(parts[:i]) in value for i in range(1, len(parts))),
                "INVENTORY_COLLISION")
    return sha256(canonical(value))


def source(value):
    shape(value, SOURCE_FIELDS, "SOURCE_SCHEMA")
    require(hex_pin(value["commit"], 40) and hex_pin(value["tree"], 40)
            and hex_pin(value["bundleSha256"], 64) and hex_pin(value["inventorySha256"], 64)
            and type(value["signerFingerprint"]) is str
            and re.fullmatch(r"SHA256:[A-Za-z0-9+/]{43}", value["signerFingerprint"]),
            "SOURCE_PIN")


def mapping(value, sources):
    shape(value, {"operators", "additionalSources", "runtimeAssets"}, "MAPPING_SCHEMA")
    seen, origins = set(), set()
    for group, count in (("operators", 39), ("additionalSources", 8), ("runtimeAssets", 2)):
        items = value[group]
        require(type(items) is dict and len(items) == count, "MAPPING_COUNT")
        for destination, item in items.items():
            require(path_ok(destination) and destination != PROVENANCE
                    and destination not in seen, "DESTINATION")
            seen.add(destination)
            shape(item, MEMBER_FIELDS | {"repository", "commit", "path"}, "MAPPING_MEMBER_SCHEMA")
            owner = item["repository"]
            require(owner in ("infrastructure", "deployment")
                    and item["commit"] == sources[owner]["commit"]
                    and path_ok(item["path"]), "MAPPING_SOURCE")
            origin = (owner, item["path"])
            require(origin not in origins, "MAPPING_DUPLICATE_SOURCE")
            origins.add(origin)
            member({key: item[key] for key in MEMBER_FIELDS})
            if group == "operators":
                require(re.fullmatch(r"ops/ubuntu/deployment/[a-z0-9-]+\.(py|mjs|ps1)", destination),
                        "OPERATOR_DESTINATION")
            elif group == "runtimeAssets":
                require(destination in SCANNERS and owner == "infrastructure"
                        and item["path"] == SCANNERS[destination], "SCANNER_MAPPING")
            else:
                require(re.fullmatch(r"ops/ubuntu/(?:deployment|script)/[a-z0-9-]+\.py", destination),
                        "ADDITIONAL_DESTINATION")


def validate(raw, *, approved_sha256, expected_run_id, now, observed):
    """Check a proposed independently pinned input and calculate exact inventory.

    observed is NOT candidate input. It must be supplied by a future trusted
    caller after signature/bundle/tree, installed-operator and source mapping
    verification. A successful result is only contract consistency, never a
    receipt, lock/nonce consumption, signature verification or execution grant.
    """
    require(hex_pin(approved_sha256, 64) and type(raw) is bytes
            and len(raw) <= 4 * 1024 * 1024 and sha256(raw) == approved_sha256, "APPROVAL_PIN")
    record = load(raw)
    shape(record, RECORD_FIELDS, "RECORD_SCHEMA")
    require(type(record["schemaVersion"]) is int and record["schemaVersion"] == 4
            and record["kind"] == "premerge-successor-input"
            and record["activationEligible"] is False, "VERSION")
    require(hex_pin(expected_run_id, 32) and record["runId"] == expected_run_id, "RUN_ID")
    require(type(now) is int and type(record["expiresAt"]) is int
            and now < record["expiresAt"] < now + 86400, "EXPIRY")
    shape(record["sources"], REPOSITORIES, "SOURCES")
    for value in record["sources"].values():
        source(value)
    shape(record["operators"], OPERATORS, "OPERATOR_PINS")
    require(all(hex_pin(v, 64) for v in record["operators"].values()), "OPERATOR_PINS")
    for key in ("lockfileSha256", "cacheManifestSha256", "toolchainSha256", "buildContractSha256"):
        require(hex_pin(record[key], 64), "BUILD_PIN")
    mapping(record["members"], record["sources"])
    shape(observed, OBSERVATION_FIELDS, "OBSERVATION_SCHEMA")
    # Compare canonical bytes, not Python's bool/int-coercing equality.
    for key in OBSERVATION_FIELDS - {"inventories"}:
        require(canonical(record[key]) == canonical(observed[key]), "OBSERVATION_DRIFT")
    shape(observed["inventories"], REPOSITORIES, "INVENTORIES")
    for owner, files in observed["inventories"].items():
        require(inventory(files) == record["sources"][owner]["inventorySha256"], "INVENTORY_PIN")
    original = observed["inventories"]["console"]
    require({"package.json", "package-lock.json", "tool/m5-manifest.json"} <= original.keys()
            and original["package-lock.json"]["sha256"] == record["lockfileSha256"], "LOCKFILE")
    require(PROVENANCE not in original and "release.json" not in original
            and not any(name.startswith("dist/") for name in original), "ORIGINAL_COLLISION")
    # Installed operator pins must bind the same approved external source bytes.
    operator_paths = {
        "premerge-admission.py": ("infrastructure", "admission/premerge-admission.py"),
        "premerge-bwrap-launcher.py": ("infrastructure", "provision/premerge-bwrap-launcher.py"),
        "premerge-provision.py": ("infrastructure", "provision/premerge-provision.py"),
        "assemble-operators.py": ("deployment", "release/assemble-operators.py"),
    }
    for name, (owner, path) in operator_paths.items():
        require(observed["inventories"][owner].get(path, {}).get("sha256") == record["operators"][name],
                "INSTALLED_OPERATOR_SOURCE")
    derived = {name: dict(value) for name, value in original.items()}
    retained, supplied = [], []
    for group in record["members"].values():
        for destination, item in group.items():
            selected = {key: item[key] for key in MEMBER_FIELDS}
            require(observed["inventories"][item["repository"]].get(item["path"]) == selected,
                    "EXTERNAL_MEMBER_DRIFT")
            if destination in original:
                require(original[destination] == selected, "RETAINED_MEMBER_DRIFT")
                retained.append(destination)
            else:
                derived[destination] = selected
                supplied.append(destination)
    inventory(derived)
    provenance = {
        "schemaVersion": 4, "kind": "premerge-successor-derived-source",
        "inputSha256": approved_sha256, "runId": expected_run_id,
        "originalInventorySha256": record["sources"]["console"]["inventorySha256"],
        "derivedMembersSha256": inventory(derived),
        "retained": sorted(retained), "supplied": sorted(supplied),
        "activationEligible": False,
    }
    # Provenance itself is a new derived file, not a signed Git source member.
    # Final inventory uses hashes + modes; source inventories retain blob IDs.
    files = {name: {"sha256": value["sha256"], "mode": value["mode"]}
             for name, value in derived.items()}
    files[PROVENANCE] = {"sha256": sha256(canonical(provenance) + b"\n"), "mode": "100644"}
    # A file at any ancestor of the provenance path is inadmissible.
    parts = PROVENANCE.split("/")
    require(not any("/".join(parts[:i]) in files for i in range(1, len(parts)))
            and not any(name.startswith(PROVENANCE + "/") for name in files), "PROVENANCE_COLLISION")
    return {"status": "PREMERGE_SUCCESSOR_INPUT_CONSISTENT", "schemaVersion": 4,
            "inputSha256": approved_sha256, "provenance": provenance, "files": files,
            "derivedInventorySha256": sha256(canonical(files)), "activationEligible": False,
            "executionAuthorized": False, "receiptIssued": False}
