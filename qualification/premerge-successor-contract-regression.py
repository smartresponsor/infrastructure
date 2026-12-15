"""Offline v4 input contract; synthetic approval and observations."""
import copy
from pathlib import Path
import runpy
import unittest

C = runpy.run_path(str(Path(__file__).resolve().parents[1]/"admission/premerge-successor-contract.py"))
RUN = "a"*32
NOW = 1800000000


def item(label):
    digest = C["sha256"](label.encode())
    return {"blob": digest[:40], "sha256": digest, "mode": "100644"}


def fixture():
    inventories = {name: {} for name in ("console", "infrastructure", "deployment")}
    original = inventories["console"]
    for name in ("package.json", "package-lock.json", "tool/m5-manifest.json", "src/index.ts"):
        original[name] = item(name)
    sources = {name: {"commit": str(i)*40, "tree": str(i+3)*40,
                     "bundleSha256": str(i)*64, "signerFingerprint": "SHA256:"+chr(64+i)*43}
               for i, name in enumerate(sorted(inventories), 1)}
    groups = {"operators": {}, "additionalSources": {}, "runtimeAssets": {}}
    def add(group, dest, owner, source):
        selected = item(owner+"/"+source)
        inventories[owner][source] = selected
        groups[group][dest] = dict(selected, repository=owner, commit=sources[owner]["commit"], path=source)
    for i in range(39):
        add("operators", f"ops/ubuntu/deployment/op-{i}.py", "deployment", f"controller/op-{i}.py")
    for i in range(8):
        add("additionalSources", f"ops/ubuntu/deployment/extra-{i}.py", "infrastructure", f"admission/extra-{i}.py")
    for dest, source in C["SCANNERS"].items():
        add("runtimeAssets", dest, "infrastructure", source)
    operators = {}
    for name, owner, path in (
        ("premerge-admission.py", "infrastructure", "admission/premerge-admission.py"),
        ("premerge-bwrap-launcher.py", "infrastructure", "provision/premerge-bwrap-launcher.py"),
        ("premerge-provision.py", "infrastructure", "provision/premerge-provision.py"),
        ("assemble-operators.py", "deployment", "release/assemble-operators.py"),
    ):
        inventories[owner][path] = item(owner+"/"+path)
        operators[name] = inventories[owner][path]["sha256"]
    original["ops/ubuntu/deployment/op-0.py"] = dict(inventories["deployment"]["controller/op-0.py"])
    for owner, source in sources.items():
        source["inventorySha256"] = C["inventory"](inventories[owner])
    record = dict(schemaVersion=4, kind="premerge-successor-input", runId=RUN, expiresAt=NOW+300,
                  sources=sources, operators=operators, members=groups,
                  lockfileSha256=original["package-lock.json"]["sha256"], cacheManifestSha256="a"*64,
                  toolchainSha256="b"*64, buildContractSha256="c"*64, activationEligible=False)
    observed = {key: copy.deepcopy(record[key]) for key in C["OBSERVATION_FIELDS"]-{"inventories"}}
    observed["inventories"] = inventories
    return record, observed


class Contract(unittest.TestCase):
    def setUp(self):
        self.record, self.observed = fixture()

    def validate(self, raw=None, pin=None, run=RUN, now=NOW):
        raw = C["canonical"](self.record) if raw is None else raw
        return C["validate"](raw, approved_sha256=pin or C["sha256"](raw),
                             expected_run_id=run, now=now, observed=self.observed)

    def deny(self, reason):
        with self.assertRaisesRegex(ValueError, reason):
            self.validate()

    def sync_inventory(self, owner):
        pin = C["inventory"](self.observed["inventories"][owner])
        self.record["sources"][owner]["inventorySha256"] = pin
        self.observed["sources"][owner]["inventorySha256"] = pin

    def test_complete_derived_inventory_and_no_authority(self):
        before = copy.deepcopy((self.record, self.observed))
        result = self.validate()
        self.assertEqual(result, self.validate())
        self.assertEqual((self.record, self.observed), before)
        for flag in ("activationEligible", "executionAuthorized", "receiptIssued"):
            self.assertIs(result[flag], False)
        p = result["provenance"]
        self.assertEqual(len(p["retained"]), 1)
        self.assertEqual(len(p["supplied"]), 48)
        self.assertEqual(len(result["files"]), 54)
        self.assertEqual(result["files"][C["PROVENANCE"]]["sha256"], C["sha256"](C["canonical"](p)+b"\n"))
        self.assertEqual(result["derivedInventorySha256"], C["sha256"](C["canonical"](result["files"])))

    def test_wrong_approval_pin(self):
        with self.assertRaisesRegex(ValueError, "APPROVAL_PIN"):
            self.validate(pin="0"*64)

    def test_duplicate_key(self):
        raw = C["canonical"](self.record).replace(b'"mode":"100644"', b'"mode":"100644","mode":"100644"', 1)
        with self.assertRaisesRegex(ValueError, "DUPLICATE_KEY"):
            self.validate(raw=raw)

    def test_version_and_activation(self):
        for key, value in (("schemaVersion",3), ("schemaVersion",True), ("activationEligible",0), ("activationEligible",True)):
            self.record[key] = value
            self.deny("VERSION")
            self.record, self.observed = fixture()

    def test_expiry_run(self):
        with self.assertRaisesRegex(ValueError, "RUN_ID"):
            self.validate(run="b"*32)
        for expiry in (NOW, NOW-1, NOW+86400, float(NOW+1)):
            self.record["expiresAt"] = expiry
            self.deny("EXPIRY")

    def test_record_shape(self):
        self.record["unexpected"] = 1
        self.deny("RECORD_SCHEMA")
        del self.record["unexpected"]
        del self.record["operators"]
        self.deny("RECORD_SCHEMA")

    def test_nonfinite_json(self):
        raw = C["canonical"](self.record).replace(str(NOW+300).encode(), b"NaN", 1)
        with self.assertRaisesRegex(ValueError, "NONFINITE"):
            self.validate(raw=raw)

    def test_source_observation_drift(self):
        for field, value in (("commit","f"*40), ("tree","f"*40), ("bundleSha256","f"*64),
                             ("signerFingerprint","SHA256:"+"Z"*43)):
            self.observed["sources"]["deployment"][field] = value
            self.deny("OBSERVATION_DRIFT")
            self.record, self.observed = fixture()

    def test_inventory_drift(self):
        self.observed["inventories"]["console"]["src/index.ts"]["sha256"] = "f"*64
        self.deny("INVENTORY_PIN")

    def test_mapping_count(self):
        del self.record["members"]["operators"]["ops/ubuntu/deployment/op-0.py"]
        self.deny("MAPPING_COUNT")

    def test_mapping_origin_and_mode(self):
        member = self.record["members"]["operators"]["ops/ubuntu/deployment/op-0.py"]
        member["commit"] = "f"*40
        self.deny("MAPPING_SOURCE")
        member["commit"] = self.record["sources"]["deployment"]["commit"]
        member["mode"] = "120000"
        self.deny("MEMBER_PIN")

    def test_unapproved_mapping_change(self):
        self.record["members"]["operators"]["ops/ubuntu/deployment/op-0.py"]["sha256"] = "f"*64
        self.deny("OBSERVATION_DRIFT")

    def test_scanner_mapping(self):
        self.record["members"]["runtimeAssets"]["tool/security-scan.ps1"]["path"] = "scanner/other.ps1"
        self.deny("SCANNER_MAPPING")

    def test_retained_drift(self):
        self.observed["inventories"]["console"]["ops/ubuntu/deployment/op-0.py"] = item("changed")
        self.sync_inventory("console")
        self.deny("RETAINED_MEMBER_DRIFT")

    def test_external_drift(self):
        self.observed["inventories"]["deployment"]["controller/op-0.py"] = item("changed")
        self.sync_inventory("deployment")
        self.deny("EXTERNAL_MEMBER_DRIFT")

    def test_installed_operator_pin(self):
        self.record["operators"]["premerge-admission.py"] = "f"*64
        self.observed["operators"]["premerge-admission.py"] = "f"*64
        self.deny("INSTALLED_OPERATOR_SOURCE")

    def test_lockfile(self):
        self.record["lockfileSha256"] = self.observed["lockfileSha256"] = "f"*64
        self.deny("LOCKFILE")

    def test_original_provenance(self):
        self.observed["inventories"]["console"][C["PROVENANCE"]] = item("forged")
        self.sync_inventory("console")
        self.deny("ORIGINAL_COLLISION")

    def test_path_traversal_and_prefix_collision(self):
        for path in ("../bad", "/bad", "tool/../bad", "C:/bad", "tool\\bad", "src/index.ts/child"):
            self.observed["inventories"]["console"][path] = item(path)
            with self.assertRaisesRegex(ValueError, "MEMBER_PATH|INVENTORY_COLLISION"):
                self.validate()
            del self.observed["inventories"]["console"][path]

    def test_derived_collision(self):
        self.observed["inventories"]["console"]["ops/ubuntu/deployment"] = item("file")
        del self.observed["inventories"]["console"]["ops/ubuntu/deployment/op-0.py"]
        self.sync_inventory("console")
        self.deny("INVENTORY_COLLISION")

    def test_missing_observation(self):
        del self.observed["operators"]
        self.deny("OBSERVATION_SCHEMA")


if __name__ == "__main__":
    unittest.main(verbosity=2)
