#!/usr/bin/env python3
"""Synthetic lock comparisons, no Composer or application execution."""
import copy
import json
from pathlib import Path
import runpy
import unittest

compare=runpy.run_path(str(Path(__file__).with_name('composer-lock-refresh.py')))['compare']
class Tests(unittest.TestCase):
    def setUp(self):
        self.a={'content-hash':'a'*32,'packages':[{'name':'fixture/one','version':'1.0','source':{'reference':'old'},'require':{'php':'>=8.4'}},{'name':'fixture/two','version':'2.0'}],'packages-dev':[{'name':'fixture/test','version':'1.0'}],'platform':{'php':'>=8.4'},'plugin-api-version':'2.6.0'}
        self.b=copy.deepcopy(self.a);self.b['content-hash']='b'*32
    def check(self):
        return compare(json.dumps(self.a).encode(),json.dumps(self.b).encode())
    def test_hash_only(self):
        r=self.check();self.assertTrue(r['unchangedExceptContentHash']);self.assertTrue(r['contentHashChanged']);self.assertFalse(r['publicationAuthorized'])
    def test_reordering(self):
        self.b['packages'].reverse();self.assertTrue(self.check()['unchangedExceptContentHash'])
    def test_reference_drift(self):
        self.b['packages'][0]['source']['reference']='other';self.assertFalse(self.check()['unchangedExceptContentHash'])
    def test_version_drift(self):
        self.b['packages'][0]['version']='1.1';self.assertFalse(self.check()['unchangedExceptContentHash'])
    def test_requirement_drift(self):
        self.b['packages'][0]['require']['php']='>=8.3';self.assertFalse(self.check()['unchangedExceptContentHash'])
    def test_dev_scope_drift(self):
        self.b['packages'].append(self.b['packages-dev'].pop());self.assertFalse(self.check()['unchangedExceptContentHash'])
    def test_platform_drift(self):
        self.b['platform']['php']='>=8.3';self.assertFalse(self.check()['unchangedExceptContentHash'])
    def test_extra_metadata_drift(self):
        self.b['minimum-stability']='dev';self.assertFalse(self.check()['unchangedExceptContentHash'])
    def test_duplicate_package(self):
        self.b['packages-dev'].append(copy.deepcopy(self.b['packages'][0]))
        with self.assertRaisesRegex(ValueError,'DUPLICATE_PACKAGE'):self.check()
    def test_duplicate_key(self):
        with self.assertRaisesRegex(ValueError,'DUPLICATE_JSON_KEY'):compare(b'{"packages":[],"packages":[]}',b'{}')
    def test_missing_dev(self):
        del self.b['packages-dev']
        with self.assertRaisesRegex(ValueError,'LOCK_PACKAGE_SECTION'):self.check()
    def test_bad_hash(self):
        self.b['content-hash']='invalid'
        with self.assertRaisesRegex(ValueError,'LOCK_CONTENT_HASH'):self.check()
if __name__=='__main__':unittest.main()
