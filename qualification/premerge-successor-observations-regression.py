"""Real ephemeral SSH signatures; fixture custody only, no native admission."""
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
O=runpy.run_path(str(ROOT/'admission/premerge-successor-observations.py'))
C=runpy.run_path(str(ROOT/'admission/premerge-successor-contract.py'))
P=runpy.run_path(str(ROOT/'admission/premerge-admission.py'))


def command(*args):
    return subprocess.check_output(args,env=P['ENV'],stderr=subprocess.PIPE,timeout=30)


class Observations(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.key=self.root/'key'
        self.approval=self.root/'approval'
        for key in (self.key,self.approval):
            command('/usr/bin/ssh-keygen','-q','-t','ed25519','-N','','-f',str(key))
        self.signers=self.root/'signers'
        self.signers.write_text('fixture '+self.key.with_suffix('.pub').read_text())
        self.approval_signers=self.root/'approval-signers'
        self.approval_signers.write_text(O['PRINCIPAL']+' '+self.approval.with_suffix('.pub').read_text())
        # Only custody is substituted: actual historical Git verification runs.
        self.g=P['git'].__globals__
        old={k:self.g[k] for k in ('SIGNERS','protected')}
        self.addCleanup(self.g.update,old)
        self.g['SIGNERS']=self.signers
        self.g['protected']=lambda p,directory=False: Path(p)
        self.repo=self.root/'origin'
        command('/usr/bin/git','init','-q','-b','premerge',str(self.repo))
        for path in ('package.json','package-lock.json','tsconfig.json','tool/m5-manifest.json','policy/allowed-check.json'):
            p=self.repo/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('{}')
        self.git('add','.')
        self.git('-c','user.name=Fixture','-c','user.email=fixture@example.invalid','-c','gpg.format=ssh',
                 '-c','user.signingkey='+str(self.key),'commit','-q','-S','-m','fixture')
        self.sha=self.git('rev-parse','HEAD').decode().strip()
        self.bundle=self.root/'source.bundle'
        self.git('bundle','create',str(self.bundle),'refs/heads/premerge')
        fingerprint=command('/usr/bin/ssh-keygen','-lf',str(self.key.with_suffix('.pub'))).decode().split()[1]
        files=O['source_inventory'](self.repo/'.git',self.sha,P,C,console=True)
        self.expected=dict(commit=self.sha,tree=self.git('rev-parse','HEAD^{tree}').decode().strip(),
                           bundleSha256=P['digest'](self.bundle),signerFingerprint=fingerprint,
                           inventorySha256=C['inventory'](files))

    def git(self,*args):
        return command('/usr/bin/git','-C',str(self.repo),*args)

    def verify(self,expected=None):
        return O['verify_source'](self.bundle,self.root/'import',expected or self.expected,
                 parser=P,contract=C,console=True,signers_sha256=P['digest'](self.signers))

    def test_real_signed_bundle(self):
        identity,files=self.verify()
        self.assertEqual(identity,self.expected)
        self.assertEqual(len(files),5)

    def test_wrong_tree(self):
        with self.assertRaisesRegex(ValueError,'SOURCE_TREE'):
            self.verify(dict(self.expected,tree='f'*40))

    def test_wrong_inventory(self):
        with self.assertRaisesRegex(ValueError,'INVENTORY_PIN'):
            self.verify(dict(self.expected,inventorySha256='f'*64))

    def test_wrong_bundle(self):
        with self.assertRaisesRegex(ValueError,'BUNDLE_PIN'):
            self.verify(dict(self.expected,bundleSha256='f'*64))

    def test_wrong_signer(self):
        with self.assertRaisesRegex(ValueError,'PREMERGE_SIGNATURE'):
            self.verify(dict(self.expected,signerFingerprint='SHA256:'+'Z'*43))

    def test_approval(self):
        raw=b'{"fixture":true}'
        record=self.root/'record';record.write_bytes(raw)
        command('/usr/bin/ssh-keygen','-Y','sign','-f',str(self.approval),'-n',O['NAMESPACE'],str(record))
        kwargs=dict(approved_sha256=O['digest'](raw),signature=record.with_suffix('.sig'),
                    signers=self.approval_signers,signers_sha256=P['digest'](self.approval_signers),parser=P)
        self.assertFalse(O['verify_approval'](raw,**kwargs)['executionAuthorized'])
        with self.assertRaisesRegex(ValueError,'APPROVAL_SIGNATURE'):
            O['verify_approval'](raw+b' ',**dict(kwargs,approved_sha256=O['digest'](raw+b' ')))
        with self.assertRaisesRegex(ValueError,'APPROVAL_SIGNERS_PIN'):
            O['verify_approval'](raw,**dict(kwargs,signers_sha256='f'*64))


if __name__=='__main__':
    unittest.main(verbosity=2)
