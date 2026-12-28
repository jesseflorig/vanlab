import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import gitea_pr


ROOT = Path(__file__).resolve().parents[1]


class MirrorTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=str(self.root / "gitconfig"), GIT_CONFIG_NOSYSTEM="1",
                        GIT_ALLOW_PROTOCOL="file")
        for name in ("source", "public"):
            self.git("init", "--bare", "-b", "main", name)
        self.git("init", "-b", "main", "dev")
        self.git("config", "--global", "url." + str(self.root / "source") + ".insteadOf",
                 "ssh://git@gitea.fleet1.lan:30022/gitadmin/vanlab.git")
        self.git("config", "--global", "url." + str(self.root / "public") + ".insteadOf",
                 "git@github.com:jesseflorig/vanlab.git")
        (self.root / "dev" / "Makefile").write_bytes((ROOT / "Makefile").read_bytes())
        (self.root / "dev" / "scripts").mkdir()
        (self.root / "dev/scripts/mirror-main.sh").write_bytes((ROOT / "scripts/mirror-main.sh").read_bytes())
        self.git("-C", "dev", "add", ".")
        self.commit("base")
        for dest in ("source", "public"):
            self.git("-C", "dev", "push", "../" + dest, "main")
        self.git("clone", "-o", "gitea", str(self.root / "source"), "worker")
        self.git("-C", "worker", "switch", "-c", "local-feature")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, env=self.env,
                                       stderr=subprocess.PIPE, text=True).strip()

    def commit(self, msg):
        self.git("-C", "dev", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                 "commit", "--allow-empty", "-m", msg)

    def mirror(self, action):
        result = subprocess.run(["make", action], cwd=self.root / "worker", env=self.env,
                                capture_output=True, text=True)
        self.last_error = result.stderr
        return result.returncode

    def test_only_main_and_repeatable(self):
        self.commit("new")
        self.git("-C", "dev", "push", "../source", "main", "main:refs/heads/private", "main:refs/tags/test")
        self.assertNotEqual(self.mirror("mirror-check"), 0)
        self.assertEqual(self.git("-C", "worker", "branch", "--show-current"), "local-feature")
        self.assertEqual(self.mirror("sync"), 0, self.last_error)
        self.assertEqual(self.mirror("sync"), 0, self.last_error)
        self.assertEqual(self.mirror("mirror-check"), 0, self.last_error)
        self.assertEqual(self.git("-C", "worker", "branch", "--show-current"), "main")
        self.assertEqual(self.git("-C", "public", "show-ref"),
                         self.git("-C", "source", "rev-parse", "main") + " refs/heads/main")

    def test_divergence_is_preserved(self):
        self.commit("public only")
        self.git("-C", "dev", "push", "../public", "main")
        before = self.git("-C", "public", "show-ref")
        self.git("-C", "dev", "switch", "-c", "other", "HEAD~1")
        self.commit("source only")
        self.git("-C", "dev", "push", "../source", "HEAD:main")
        self.assertNotEqual(self.mirror("sync"), 0)
        self.assertIn("Cannot prove a fast-forward", self.last_error)
        self.assertEqual(self.git("-C", "public", "show-ref"), before)

    def test_retry_after_outage_and_protected_branch(self):
        self.commit("advance")
        self.git("-C", "dev", "push", "../source", "main")
        public = self.root / "public"
        offline = self.root / "offline"
        public.rename(offline)
        self.assertNotEqual(self.mirror("sync"), 0)
        self.assertIn("retry make sync", self.last_error)
        self.assertEqual(self.git("-C", "worker", "rev-parse", "HEAD"),
                         self.git("-C", "source", "rev-parse", "main"))
        offline.rename(public)
        hook = public / "hooks/pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        self.assertNotEqual(self.mirror("sync"), 0)
        self.assertIn("pre-receive hook declined", self.last_error)
        hook.rename(public / "hooks/pre-receive.fixture")
        self.assertEqual(self.mirror("sync"), 0, self.last_error)

    def test_dirty_or_ahead_checkout_stops_before_publish(self):
        before = self.git("-C", "public", "show-ref")
        dirty = self.root / "worker/untracked"
        dirty.touch()
        self.assertNotEqual(self.mirror("sync"), 0)
        self.assertIn("Clean the working tree", self.last_error)
        dirty.rename(self.root / "untracked")
        self.git("-C", "worker", "switch", "main")
        self.git("-C", "worker", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                 "commit", "--allow-empty", "-m", "local only")
        self.assertNotEqual(self.mirror("sync"), 0)
        self.assertIn("independent commits", self.last_error)
        self.assertEqual(self.git("-C", "public", "show-ref"), before)


class PullRequestTest(unittest.TestCase):
    @patch.object(gitea_pr, "api")
    @patch.object(gitea_pr, "git", side_effect=["feature", "tip", ""])
    def test_merge_pins_reviewed_commit(self, git, api):
        pr = {"number": 1, "head": {"ref": "feature", "sha": "tip", "repo": {"id": 1}},
              "base": {"ref": "main", "repo": {"id": 1}}}
        api.side_effect = [[pr], None, {"merged": True}]
        gitea_pr.run("merge")
        api.assert_any_call("/1/merge", {"Do": "merge", "head_commit_id": "tip",
                                         "delete_branch_after_merge": False})
        api.assert_called_with("/1")

    @patch.object(gitea_pr, "api")
    @patch.object(gitea_pr, "git", side_effect=["feature", "tip", ""])
    def test_stale_head_cannot_merge(self, git, api):
        api.return_value = [{"head": {"ref": "feature", "sha": "old"}, "base": {"ref": "main"}}]
        with self.assertRaises(SystemExit):
            gitea_pr.run("merge")
        api.assert_called_once_with("?state=open&limit=50")

    @patch.object(gitea_pr, "api")
    @patch.object(gitea_pr, "git", return_value="main")
    def test_no_pr_from_main(self, git, api):
        with self.assertRaises(SystemExit):
            gitea_pr.run("create")
        api.assert_not_called()
