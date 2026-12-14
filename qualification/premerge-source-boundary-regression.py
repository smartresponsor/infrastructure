"""Historical policy v3 source custody; scratch fixtures, no live unit calls."""
import hashlib
from pathlib import Path
import runpy
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
A=runpy.run_path(str(ROOT/'admission/premerge-admission.py'))
G=A['import_source'].__globals__
OPS=('premerge-admission.py','premerge-bwrap-launcher.py','premerge-provision.py')
SHA='a'*40


class SourceBoundary(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.base=self.root/'installed';self.base.mkdir()
        self.source=self.root/'input';self.source.mkdir()
        self.run=self.root/'run';self.run.mkdir()
        self.snapshot=self.run/'source-snapshot';self.snapshot.mkdir()
        self.signers=self.root/'signers';self.signers.write_bytes(b'fixture')
        (self.source/'source.bundle').write_bytes(b'fixture bundle')
        for name in ('package.json','package-lock.json','tsconfig.json','tool/m5-manifest.json'):
            dest=self.snapshot/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(b'{}')
        self.pins={}
        for name in OPS:
            raw=(ROOT/('admission' if name=='premerge-admission.py' else 'provision')/name).read_bytes()
            (self.base/name).write_bytes(raw)
            dest=self.snapshot/'ops/ubuntu/deployment'/name
            dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(raw)
            self.pins[name]=hashlib.sha256(raw).hexdigest()
        self.policy=dict(schemaVersion=3,bundleSha256=self.hash(self.source/'source.bundle'),
                         signerFingerprint='SHA256:'+'A'*43,operators=self.pins,
                         lockfileSha256=self.hash(self.snapshot/'package-lock.json'))
        self.patch=patch.dict(G,BASE=self.base,SIGNERS=self.signers,
                             protected=lambda path,directory=False:path,
                             unit=lambda *args:SimpleNamespace(stdout='PREMERGE_SIGNED_SOURCE_PASS'),
                             stop=lambda *args:None)
        self.patch.start();self.addCleanup(self.patch.stop)

    @staticmethod
    def hash(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def admit(self):
        return A['import_source'](self.source,self.run,SHA,self.policy)

    def test_v3_all_three_exact_operators_required(self):
        self.assertEqual(self.admit(),self.snapshot)

    def test_missing_signed_operator_denied_even_if_installed(self):
        (self.snapshot/'ops/ubuntu/deployment'/OPS[0]).unlink()
        with self.assertRaisesRegex(ValueError,'PREMERGE_OPERATOR_SOURCE'):
            self.admit()

    def test_installed_operator_drift_denied(self):
        (self.base/OPS[1]).write_bytes(b'drift')
        with self.assertRaisesRegex(ValueError,'PREMERGE_OPERATOR_SOURCE'):
            self.admit()

    def test_signed_operator_drift_denied(self):
        (self.snapshot/'ops/ubuntu/deployment'/OPS[2]).write_bytes(b'drift')
        with self.assertRaisesRegex(ValueError,'PREMERGE_OPERATOR_SOURCE'):
            self.admit()

    def test_external_payload_not_admitted_by_legacy_snapshot(self):
        files=A['source_inventory'](self.snapshot)
        files['dist/fixture.js']='b'*64
        A['verify_snapshot_members'](self.snapshot,files)
        for extra in ('ops/ubuntu/script/prepare-console-release.py',
                      'ops/ubuntu/deployment/canonical-source-manifest.json'):
            with self.subTest(extra=extra):
                with self.assertRaisesRegex(ValueError,'PREMERGE_SOURCE_MEMBER_MISMATCH'):
                    A['verify_snapshot_members'](self.snapshot,dict(files,**{extra:'c'*64}))

    def test_unneeded_sealer_copy_not_required_by_v3(self):
        self.assertFalse((self.snapshot/'ops/ubuntu/script/prepare-console-release.py').exists())
        self.assertEqual(self.admit(),self.snapshot)


if __name__=='__main__':unittest.main(verbosity=2)
