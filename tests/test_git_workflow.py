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
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GIT_ALLOW_PROTOCOL="file")
        for name in ("source", "public", "worker"):
            self.git("init", "--bare", "-b", "main", name)
        self.git("init", "-b", "main", "dev")
        self.git("-C", "worker", "config", "url." + str(self.root / "source") + ".insteadOf",
                 "ssh://git@gitea.fleet1.lan:30022/gitadmin/vanlab.git")
        self.git("-C", "worker", "config", "url." + str(self.root / "public") + ".insteadOf",
                 "https://github.com/jesseflorig/vanlab.git")
        self.commit("base")
        for dest in ("source", "public"):
            self.git("-C", "dev", "push", "../" + dest, "main")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, env=self.env,
                                       stderr=subprocess.PIPE, text=True).strip()

    def commit(self, msg):
        self.git("-C", "dev", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                 "commit", "--allow-empty", "-m", msg)

    def mirror(self, action):
        return subprocess.run(["bash", ROOT / "scripts/mirror-main.sh", action],
                              cwd=self.root / "worker", env=self.env, capture_output=True).returncode

    def test_only_main_and_repeatable(self):
        self.commit("new")
        self.git("-C", "dev", "push", "../source", "main", "main:refs/heads/private", "main:refs/tags/test")
        self.assertNotEqual(self.mirror("check"), 0)
        self.assertEqual(self.mirror("publish"), 0)
        self.assertEqual(self.mirror("publish"), 0)
        self.assertEqual(self.mirror("check"), 0)
        self.assertEqual(self.git("-C", "public", "show-ref"),
                         self.git("-C", "source", "rev-parse", "main") + " refs/heads/main")

    def test_divergence_is_preserved(self):
        self.commit("public only")
        self.git("-C", "dev", "push", "../public", "main")
        before = self.git("-C", "public", "show-ref")
        self.git("-C", "dev", "switch", "-c", "other", "HEAD~1")
        self.commit("source only")
        self.git("-C", "dev", "push", "../source", "HEAD:main")
        self.assertNotEqual(self.mirror("publish"), 0)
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
