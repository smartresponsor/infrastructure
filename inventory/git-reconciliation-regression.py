#!/usr/bin/env python3
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('reconciliation',Path(__file__).with_name('git-reconciliation.py'))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class Tests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.repo=Path(t.name)/'repo';self.repo.mkdir()
        self.git('init','-q','-b','master')
        self.git('config','user.name','Synthetic Fixture')
        self.git('config','user.email','fixture@example.invalid')
        self.git('config','commit.gpgsign','false')
        (self.repo/'source').write_text('base')
        self.git('add','source');self.git('commit','-qm','base')
        self.base=self.git('rev-parse','HEAD').strip()
        self.git('update-ref',m.BASE,self.base)
    def git(self,*args):
        return subprocess.check_output(['/usr/bin/git','-C',str(self.repo),*args],text=True).strip()
    def commit(self,value):
        (self.repo/'source').write_text(value);self.git('commit','-qam',value)
        return self.git('rev-parse','HEAD')
    def test_aligned_dirty_and_no_authority(self):
        (self.repo/'extra').write_text('preserve')
        before=self.git('status','--porcelain=v1')
        r=m.inspect(self.repo)
        self.assertEqual((r['status'],r['relationship'],r['statusCounts']),('OBSERVED','ALIGNED',{'??':1}))
        self.assertFalse(r['executionAuthorized']);self.assertFalse(r['mergeAuthorized'])
        self.assertEqual(before,self.git('status','--porcelain=v1'))
    def test_ahead(self):
        self.commit('ahead');r=m.inspect(self.repo);self.assertEqual((r['ahead'],r['behind']),(1,0))
    def test_behind(self):
        new=self.commit('remote');self.git('update-ref',m.BASE,new)
        self.git('reset','--hard',self.base);r=m.inspect(self.repo)
        self.assertEqual(r['relationship'],'BEHIND')
    def test_divergence(self):
        remote=self.commit('remote');self.git('update-ref',m.BASE,remote)
        self.git('reset','--hard',self.base);self.commit('local');r=m.inspect(self.repo)
        self.assertEqual((r['relationship'],r['ahead'],r['behind']),('DIVERGED',1,1))
    def test_missing_base(self):
        self.git('update-ref','-d',m.BASE);self.assertEqual(m.inspect(self.repo)['status'],'LOCAL_BASE_MISSING')
    def test_subdirectory_rejected(self):
        sub=self.repo/'child';sub.mkdir();self.assertEqual(m.inspect(sub)['reasonCode'],'NOT_REPOSITORY_ROOT')
    def test_status_drift(self):
        a=m.state(self.repo)
        with patch.object(m,'state',side_effect=[a,(a[0],a[1],a[2],b'?? different\0',a[4])]):
            self.assertEqual(m.inspect(self.repo)['reasonCode'],'OBSERVATION_DRIFT')
    def test_warnings_fail_closed(self):
        warning=subprocess.CompletedProcess([],0,b'',b'permission denied')
        with patch.object(m.subprocess,'run',return_value=warning):
            self.assertEqual(m.inspect(self.repo)['reasonCode'],'GIT_QUERY_INCOMPLETE')

if __name__=='__main__':unittest.main()
