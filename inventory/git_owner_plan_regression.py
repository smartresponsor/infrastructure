#!/usr/bin/env python3
"""Nonprivileged regression for the read-only ownership planner."""
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest

inspect = runpy.run_path(str(Path(__file__).with_name("git_owner_plan.py")))["inspect"]

class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name) / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        (self.repo / "tracked.txt").write_text("content")
        self.git("add", "tracked.txt")
        self.git("commit", "-qm", "fixture")

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args])

    def plan(self, repo=None):
        return inspect(repo or self.repo, os.getuid(), os.getgid())

    def test_clean_canonical(self):
        before = self.git("rev-parse", "HEAD")
        r = self.plan()
        self.assertFalse(r["blockers"], r)
        self.assertFalse(r["writesPerformed"])
        self.assertFalse(r["applyAuthorized"])
        self.assertEqual(before, self.git("rev-parse", "HEAD"))

    def test_dirty(self):
        (self.repo / "tracked.txt").write_text("dirty")
        self.assertIn("DIRTY_WORKTREE_PRESERVATION_REQUIRED", self.plan()["blockers"])
        self.assertEqual((self.repo / "tracked.txt").read_text(), "dirty")

    def test_shared_metadata(self):
        self.git("worktree", "add", "--detach", str(self.repo.parent / "linked"))
        self.assertIn("SHARED_GIT_METADATA_REVIEW", self.plan()["blockers"])

    def test_linked_marker(self):
        linked = self.repo.parent / "linked"
        self.git("worktree", "add", "--detach", str(linked))
        self.assertIn("LINKED_OR_NONSTANDARD_GIT_MARKER", self.plan(linked)["blockers"])

    def test_ignored_artifacts(self):
        (self.repo / ".gitignore").write_text("cache/\n")
        self.git("add", ".gitignore")
        self.git("commit", "-qm", "ignore")
        (self.repo / "cache").mkdir()
        (self.repo / "cache/data").write_text("preserve")
        self.assertIn("IGNORED_ARTIFACT_PLACEMENT_REVIEW", self.plan()["blockers"])
        self.assertEqual((self.repo / "cache/data").read_text(), "preserve")

if __name__ == "__main__":
    unittest.main()
