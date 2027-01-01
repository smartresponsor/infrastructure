#!/usr/bin/python3
"""Owner-local packaging qualification. No root seal, systemd, or actual host writes."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
api=runpy.run_path(str(ROOT/"provision/profile-artifact.py"))

class Artifacts(unittest.TestCase):
    def fixture(self,directory):
        source=directory/"source";source.mkdir()
        def git(*args):
            p=subprocess.run(["git","-C",str(source),*args],capture_output=True,text=True)
            self.assertEqual(p.returncode,0,p.stderr);return p.stdout.strip()
        git("init")
        (source/"policy").mkdir();(source/"policy/allowed-root.json").write_text("{}")
        (source/"package-lock.json").write_text("{}")
        git("add","package-lock.json","policy/allowed-root.json")
        git("-c","user.name=Profile Test","-c","user.email=profile@example.invalid","-c","commit.gpgsign=false","commit","-m","fixture")
        sha=git("rev-parse","HEAD")
        (source/"dist/Policy").mkdir(parents=True)
        (source/"dist/index.js").write_text("export const marker=1;\n")
        (source/"dist/Policy/LinuxSiteConfig.js").write_text("export const schemaVersion=1;\n")
        (source/"node_modules/@sample/package").mkdir(parents=True)
        (source/"node_modules/@sample/package/entry.js").write_text("module.exports=1;\n")
        (source/"node_modules/.bin").mkdir()
        (source/"node_modules/.bin/tool").symlink_to("../@sample/package/entry.js")
        (source/".env").write_text("FIXTURE_PRIVATE_SHOULD_NOT_BE_ARCHIVED")
        return source,sha

    @unittest.skipIf(os.geteuid()==0,"pack requires unprivileged compiler")
    def test_deterministic_candidate_exact_tracked_tree_and_no_local_env(self):
        with tempfile.TemporaryDirectory(prefix="mcpp39-artifact-") as tmp:
            d=Path(tmp);source,sha=self.fixture(d)
            a=api["pack"](source,sha,d/"a.tar")
            b=api["pack"](source,sha,d/"b.tar")
            self.assertEqual(a,b)
            self.assertEqual(a["status"],"CANDIDATE_ARCHIVE_READY_NOT_ADMITTED")
            with tarfile.open(d/"a.tar","r:") as archive:
                names=set(archive.getnames())
                self.assertNotIn(".env",names);self.assertNotIn(".git",names)
                self.assertIn("dist/Policy/LinuxSiteConfig.js",names)
                self.assertIn("node_modules/@sample/package/entry.js",names)
                self.assertTrue(archive.getmember("node_modules/.bin/tool").issym())
                raw=archive.extractfile("release.json").read();m=json.loads(raw)
                self.assertEqual(m["sourceCommit"],sha)
                self.assertEqual(a["runtimeManifestSha256"],hashlib.sha256(raw).hexdigest())
                self.assertEqual(m["files"]["node_modules/.bin/tool"],"link:../@sample/package/entry.js")
                self.assertEqual(set(m["files"]),names-{"release.json"})
            with self.assertRaises(api["Refused"]):api["pack"](source,sha,d/"a.tar")
            (source/"policy/allowed-root.json").write_text("MUTATED")
            with self.assertRaises(api["Refused"]):api["pack"](source,sha,d/"c.tar")

    @unittest.skipIf(os.geteuid()==0,"pack requires unprivileged compiler")
    def test_escape_and_site_contract_refused(self):
        with tempfile.TemporaryDirectory(prefix="mcpp39-artifact-") as tmp:
            d=Path(tmp);source,sha=self.fixture(d)
            (source/"dist/Policy/LinuxSiteConfig.js").unlink()
            with self.assertRaises(api["Refused"]):api["pack"](source,sha,d/"missing.tar")
            (source/"dist/Policy/LinuxSiteConfig.js").write_text("fixture")
            (source/"node_modules/bad").symlink_to("/etc/passwd")
            with self.assertRaises(api["Refused"]):api["pack"](source,sha,d/"escape.tar")

    def test_archive_member_paths_and_links(self):
        for path in ("/etc/evil","a/../../outside","./foo","a//b",".git/config","a\\b"):
            with self.subTest(path=path),self.assertRaises(api["Refused"]):api["member_name"](path)
        regular=tarfile.TarInfo("node_modules/pkg/x");good=tarfile.TarInfo("node_modules/.bin/x")
        good.type=tarfile.SYMTYPE;good.linkname="../pkg/x"
        names={regular.name:regular,good.name:good}
        api["safe_link"](good.name,good.linkname,names)
        for link in ("/etc/passwd","../../../outside","missing","x"):
            with self.subTest(link=link),self.assertRaises(api["Refused"]):api["safe_link"](good.name,link,names)

    def test_strict_umask_does_not_make_runtime_unreadable(self):
        with tempfile.TemporaryDirectory(prefix="private-stage-") as tmp:
            parent=Path(tmp);stage=parent/"runtime"
            old=os.umask(0o077)
            try:
                (stage/"node_modules/pkg").mkdir(parents=True,mode=0o755)
                (stage/"dist/Policy").mkdir(parents=True,mode=0o755)
                (stage/"var/run").mkdir(parents=True,mode=0o755)
                (stage/"dist/index.js").write_text("synthetic")
            finally:os.umask(old)
            self.assertEqual(stage.stat().st_mode&0o777,0o700)
            before=(stage/"dist/index.js").stat().st_mode&0o777
            api["normalize_runtime_directories"](stage)
            self.assertEqual(parent.stat().st_mode&0o777,0o700)
            for path in [stage,*[p for p in stage.rglob("*") if p.is_dir()]]:
                self.assertEqual(path.stat().st_mode&0o777,0o755)
            self.assertEqual((stage/"dist/index.js").stat().st_mode&0o777,before)
            (stage/"bad").symlink_to(parent,target_is_directory=True)
            with self.assertRaisesRegex(api["Refused"],"STAGED_DIRECTORY_LINK"):
                api["normalize_runtime_directories"](stage)
            self.assertEqual(parent.stat().st_mode&0o777,0o700)

    def test_root_seal_not_available_as_builder(self):
        if os.geteuid()==0:self.skipTest("root fixture does not call real seal")
        with self.assertRaisesRegex(api["Refused"],"ROOT_ISOLATED_ADMIN_REQUIRED"):
            api["seal"](Path("/never"),"1"*64,"2"*64,"3"*40,Path("/opt/never"))

if __name__=="__main__":
    unittest.main(verbosity=2)

