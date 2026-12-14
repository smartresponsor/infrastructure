#!/usr/bin/env python3
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('inventory',Path(__file__).with_name('historical-worktree-inventory.py'))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name);self.repo=self.root/'repo';self.repo.mkdir()
        self.git(self.repo,'init','-q','-b','master')
        (self.repo/'source').write_text('base')
        self.git(self.repo,'add','source');self.git(self.repo,'commit','-qm','base')
        self.base=self.git(self.repo,'rev-parse','HEAD')
        self.git(self.repo,'update-ref',m.g.BASE,self.base)
    def git(self,p,*args):
        return subprocess.check_output(['/usr/bin/git','-C',str(p),'-c','core.hooksPath=/dev/null','-c','commit.gpgsign=false','-c','user.name=Fixture','-c','user.email=fixture@example.invalid',*args],stderr=subprocess.DEVNULL,text=True).strip()
    def worktree(self,name,*args):
        p=self.root/name;self.git(self.repo,'worktree','add','-q',*args,str(p));return p
    def test_parse_nul_paths_and_flags(self):
        r=m.parse(b'worktree /tmp/a b\nc\0HEAD '+b'a'*40+b'\0detached\0locked reason\0prunable reason\0\0')
        self.assertEqual(r[0]['path'],'/tmp/a b\nc');self.assertTrue(r[0]['locked']);self.assertTrue(r[0]['prunable'])
    def test_parse_rejects_duplicate(self):
        with self.assertRaises(ValueError):m.parse(b'worktree /tmp/x\0\0worktree /tmp/x\0\0')
    def test_dirty_and_reachable(self):
        p=self.worktree('linked','-b','review')
        (p/'extra').write_text('keep')
        r=m.inspect(self.repo,self.root,[(str(p/'source'),'unit:fixture.service')])
        w=next(w for w in r['worktrees'] if w['kind']=='linked')
        self.assertEqual(w['dirtyState'],'DIRTY');self.assertEqual(w['commitsOutsideCachedMaster'],0)
        self.assertEqual(w['refReachability'],'REFERENCED');self.assertEqual(w['dependencies'],['unit:fixture.service'])
        self.assertFalse(w['cleanupAuthorized']);self.assertTrue((p/'extra').exists())
    def test_detached_unique(self):
        p=self.worktree('detached','--detach')
        (p/'source').write_text('unique');self.git(p,'commit','-qam','unique')
        r=m.inspect(self.repo,self.root,[])
        w=next(w for w in r['worktrees'] if w['kind']=='linked')
        self.assertEqual(w['commitsOutsideCachedMaster'],1)
        self.assertEqual(w['refReachability'],'NO_CONTAINING_HEAD_REMOTE_TAG_REF')
        self.assertTrue(w['preservationRequired'])
    def test_missing_registration_preserved(self):
        p=self.worktree('missing','-b','missing')
        p.rename(self.root/'moved')
        r=m.inspect(self.repo,self.root,[])
        w=next(w for w in r['worktrees'] if w['kind']=='linked')
        self.assertEqual(w['presence'],'MISSING');self.assertEqual(w['dirtyState'],'UNKNOWN')
        self.assertTrue(w['preservationRequired'])
    def test_locked(self):
        p=self.worktree('locked','-b','locked')
        self.git(self.repo,'worktree','lock',str(p))
        r=m.inspect(self.repo,self.root,[])
        w=next(w for w in r['worktrees'] if w['kind']=='linked')
        self.assertTrue(w['locked']);self.assertFalse(w['cleanupAuthorized'])
    def test_dependency_boundary(self):
        self.assertEqual(m.dependencies('/repo/a',[('/repo/ab/x','wrong'),('/repo/a/x','right')]),['right'])
    def test_warning_not_clean(self):
        p=self.worktree('warning','--detach')
        original=m.g.git
        def query(repo,*args,**kw):
            if repo==p and args[0]=='status':raise m.g.Incomplete('GIT_QUERY_INCOMPLETE')
            return original(repo,*args,**kw)
        with patch.object(m.g,'git',side_effect=query):r=m.inspect(self.repo,self.root,[])
        w=next(w for w in r['worktrees'] if w['kind']=='linked')
        self.assertEqual(w['dirtyState'],'UNKNOWN')
    def test_missing_base_unknown(self):
        self.git(self.repo,'update-ref','-d',m.g.BASE)
        r=m.inspect(self.repo,self.root,[])
        self.assertIsNone(r['worktrees'][0]['commitsOutsideCachedMaster'])
    def test_discovery_does_not_follow_alias(self):
        (self.root/'alias').symlink_to(self.repo,target_is_directory=True)
        self.assertEqual(m.discover(self.root)[0],[self.repo])
if __name__=='__main__':unittest.main()
