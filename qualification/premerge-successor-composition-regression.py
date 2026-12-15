"""Synthetic composition witnesses; real canonical assembler qualified separately."""
import copy
import hashlib
from pathlib import Path
import runpy
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
C = runpy.run_path(str(ROOT/"admission/premerge-successor-contract.py"))
M = runpy.run_path(str(ROOT/"admission/premerge-successor-composition.py"))
F = runpy.run_path(str(ROOT/"qualification/premerge-successor-contract-regression.py"))


class Composition(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.record, observed = F["fixture"]()
        self.inventories = observed["inventories"]
        self.blobs = {}
        self.repos = {owner:self.root/owner for owner in self.inventories}
        for dest, member in self.record["members"]["runtimeAssets"].items():
            member.update(self.add("infrastructure", member["path"], dest.encode()))
        pins = self.record["members"]["runtimeAssets"]
        self.policy = {"checks":{}}
        for name, script, ms, paths in (
            ("security_static_scan","tool/security-scan.ps1",600000,("tool/security-scan.ps1",)),
            ("security_fleet_scan","tool/security-scan-fleet.ps1",1800000,tuple(pins)),
        ):
            self.policy["checks"][name] = dict(command="pwsh",
                args=["-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass","-File",script],
                cwdMode="workspaceRoot",timeoutMs=ms,runtimeAssetSha256={p:pins[p]["sha256"] for p in paths})
        self.set_policy()
        self.record["lockfileSha256"] = self.add("console","package-lock.json",b"{}")["sha256"]
        manifest = dict(status="CANONICAL_OPERATOR_SOURCES_VERIFIED",deploymentAuthorized=False,
            files={p.rsplit("/",1)[1]:{k:v for k,v in i.items() if k!="commit"}
                   for p,i in self.record["members"]["operators"].items()},
            additionalSources={p:{k:v for k,v in i.items() if k!="commit"}
                   for p,i in self.record["members"]["additionalSources"].items()})
        code = ("def collect_sources(*args, **kwargs):\n    return "+repr(manifest)+", [], []\n").encode()
        self.assembler = self.root/"assembler.py"
        self.assembler.write_bytes(code)
        self.pin = self.add("deployment","release/assemble-operators.py",code)["sha256"]
        self.record["operators"]["assemble-operators.py"] = self.pin
        self.sync()
        self.parser = {"git":self.git, "digest":lambda p,limit:hashlib.sha256(p.read_bytes()).hexdigest()}

    def add(self, owner, path, data):
        blob = hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
        self.blobs[blob] = data
        item = dict(blob=blob,mode="100644",sha256=hashlib.sha256(data).hexdigest())
        self.inventories[owner][path] = item
        return item

    def set_policy(self):
        self.add("console","policy/allowed-check.json",C["canonical"](self.policy))

    def sync(self):
        for owner, files in self.inventories.items():
            self.record["sources"][owner]["inventorySha256"] = C["inventory"](files)
        self.sources = {owner:(copy.deepcopy(self.record["sources"][owner]),files) for owner,files in self.inventories.items()}

    def git(self, repo, command, *args):
        if command == "rev-parse":
            return self.sources[repo.name][0]["tree"].encode()
        if command == "cat-file":
            return self.blobs[args[1]]
        raise AssertionError(command)

    def validate(self, **overrides):
        raw = C["canonical"](self.record)
        kwargs = dict(approved_sha256=C["sha256"](raw),expected_run_id=F["RUN"],now=F["NOW"],
            sources=self.sources,repos=self.repos,operator_pins=copy.deepcopy(self.record["operators"]),
            build_pins={k:self.record[k] for k in ("cacheManifestSha256","toolchainSha256","buildContractSha256")},
            assembler_path=self.assembler,assembler_sha256=self.pin,parser=self.parser,contract=C)
        kwargs.update(overrides)
        return M["compose"](raw,**kwargs)

    def test_exact_composition(self):
        r=self.validate()
        self.assertEqual(r,self.validate())
        self.assertEqual(len(r["provenance"]["retained"]),1)
        self.assertEqual(len(r["provenance"]["supplied"]),48)
        for flag in ("executionAuthorized","activationEligible","receiptIssued"):
            self.assertIs(r[flag],False)

    def test_assembler_pin_before_loading(self):
        self.assembler.write_text("raise AssertionError('must not execute')")
        with self.assertRaisesRegex(ValueError,"ASSEMBLER_CUSTODY"):
            self.validate()

    def test_independent_pin(self):
        with self.assertRaisesRegex(ValueError,"ASSEMBLER_PIN"):
            self.validate(assembler_sha256="0"*64)

    def test_scanner_limit_drift(self):
        self.policy["checks"]["security_fleet_scan"]["timeoutMs"] += 1
        self.set_policy(); self.sync()
        with self.assertRaisesRegex(ValueError,"SCANNER_POLICY"):
            self.validate()

    def test_scanner_pin_drift(self):
        self.policy["checks"]["security_fleet_scan"]["runtimeAssetSha256"].pop("tool/security-scan.ps1")
        self.set_policy(); self.sync()
        with self.assertRaisesRegex(ValueError,"SCANNER_POLICY"):
            self.validate()

    def test_approval_cannot_choose_mapping(self):
        self.record["members"]["operators"]["ops/ubuntu/deployment/op-1.py"]["path"]="controller/op-2.py"
        with self.assertRaisesRegex(ValueError,"OBSERVATION_DRIFT|MAPPING_DUPLICATE_SOURCE"):
            self.validate()

    def test_repo_alias(self):
        with self.assertRaisesRegex(ValueError,"REPO_ALIAS"):
            self.validate(repos=dict(self.repos,console=self.repos["deployment"]))

    def test_inventory_drift(self):
        self.inventories["console"]["src/index.ts"]["sha256"]="0"*64
        with self.assertRaisesRegex(ValueError,"COMPOSITION_INVENTORY"):
            self.validate()


if __name__ == "__main__":
    unittest.main(verbosity=2)
