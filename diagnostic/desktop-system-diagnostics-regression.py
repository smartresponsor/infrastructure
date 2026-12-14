#!/usr/bin/env python3
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('diagnostics',Path(__file__).with_name('desktop-system-diagnostics.py'))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Tests(unittest.TestCase):
    def test_stat_name_and_fields(self):
        f=['S']+['0']*19
        f[1]='2';f[11]='30';f[12]='5';f[19]='123'
        self.assertEqual(m.parse_proc_stat('42 (name with ) spaces) '+' '.join(f),42),('name with ) spaces',2,35,123))
    def test_bad_stat(self):
        with self.assertRaises(ValueError):m.parse_proc_stat('42 (chrome) S 0',42)
    def test_cpu_multicore_and_reuse(self):
        a={1:('chrome',0,100,1),2:('chrome',0,10,1),3:('chrome',0,1,1)}
        b={1:('chrome',0,400,1),2:('chrome',0,200,2),3:('chrome',0,0,1)}
        r=m.cpu_delta(a,b,100,2)
        self.assertEqual(r['totalOneCorePercent'],150)
        self.assertEqual(r['dropped']['new_or_reused'],1)
        self.assertEqual(r['dropped']['counter_regression'],1)
    def test_empty_sample(self):
        self.assertEqual(m.cpu_delta({}, {},100,1)['matchedProcesses'],0)
    def test_thermal_valid_and_invalid(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);a=root/'class/thermal/thermal_zone0';a.mkdir(parents=True);(a/'temp').write_text('42500')
            b=root/'class/hwmon/hwmon0';b.mkdir(parents=True);(b/'temp1_input').write_text('bad')
            r=m.thermal(root);self.assertEqual(r['status'],'partial');self.assertEqual(r['readings'][0]['celsius'],42.5)
    def test_thermal_empty(self):
        with tempfile.TemporaryDirectory() as d:self.assertEqual(m.thermal(Path(d))['status'],'no_data')
    def test_desktop_redaction(self):
        def cmd(*args):
            if 'loginctl' in args[0]:return '1 secret-user private-seat\n'
            if 'ss' in args[0]:return 'LISTEN 0 5 127.0.0.1:3390 0.0.0.0:*\n'
            return 'LoadState=loaded\nActiveState=active\nSubState=running\n'
        with patch.object(m,'command',side_effect=cmd):
            r=m.desktop();self.assertEqual(r['status'],'complete');self.assertEqual(r['rdpListenerCounts']['3390'],1)
            self.assertNotIn('secret-user',str(r));self.assertNotIn('127.0.0.1',str(r));self.assertFalse(r['visibilityVerified'])
    def test_desktop_unavailable(self):
        with patch.object(m,'command',return_value=None):
            r=m.desktop();self.assertEqual(r['status'],'partial');self.assertIsNone(r['sessionCount'])
if __name__=='__main__':unittest.main()
