"""Run the upgrade playbook locally with fake Helm and kubectl executables."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class UpgradeTest(unittest.TestCase):
    def stage(self, current, target, *, auto="", policy="Never", stop=None):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            # Copy only the playbook and role. Never load the site's inventory.
            shutil.copy(ROOT / "playbooks/cluster/cert-manager-upgrade.yml", work)
            shutil.copytree(ROOT / "roles/cert-manager", work / "roles/cert-manager")
            for tool in ("kubectl", "helm"):
                exe = work / tool
                exe.write_text("""#!/bin/sh
echo "$*" >> "$TRACE"
case "$*" in
  "list "*) printf '[{"app_version":"%s","status":"deployed"}]' "$CURRENT" ;;
  *"get application minio"*) printf '%s' "$AUTO" ;;
  *"get certificate "*) printf '%s' "$POLICY" ;;
  "template "*|"apply "*|"upgrade "*|*"rollout status "*) exit 0 ;;
  *) exit 2 ;;
esac
""")
                exe.chmod(0o700)
            trace = work / "calls"
            (work / "ansible.cfg").write_text("[defaults]\n")
            env = dict(os.environ, PATH=tmp + os.pathsep + os.environ["PATH"],
                       TRACE=str(trace), CURRENT=current, AUTO=auto, POLICY=policy,
                       ANSIBLE_LOCAL_TEMP=str(work / "local"),
                       ANSIBLE_REMOTE_TEMP=str(work / "remote"),
                       ANSIBLE_CONFIG=str(work / "ansible.cfg"))
            result = subprocess.run(
                ["ansible-playbook", "-i", "node3,", "-c", "local",
                 "-e", "ansible_become=false", "-e", "cm_target=" + target,
                 "cert-manager-upgrade.yml"], cwd=work, env=env,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            self.assertTrue(trace.exists(), result.stdout)
            calls = trace.read_text()
            if stop:
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(stop, result.stdout)
                self.assertNotIn("apply -f", calls)
                self.assertNotIn("upgrade cert-manager", calls)
            else:
                self.assertEqual(result.returncode, 0, result.stdout)
                self.assertLess(calls.index("template cert-manager"), calls.index("apply -f"))
                self.assertLess(calls.index(target + "/cert-manager.crds.yaml"),
                                calls.index("upgrade cert-manager"))
                self.assertEqual(calls.count("--version " + target), 2)
                self.assertEqual(calls.count("rollout status"), 3)

    def test_first_stage(self):
        self.stage("v1.14.5", "v1.15.5")

    def test_skip_blocked(self):
        self.stage("v1.14.5", "v1.21.4", stop="Reject unknown versions")

    def test_minio_protection(self):
        self.stage("v1.14.5", "v1.15.5", auto="{}", stop="Check that MinIO")

    def test_ca_guard(self):
        self.stage("v1.17.4", "v1.18.6", policy="", stop="Verify CA key")

    def test_final_stage(self):
        self.stage("v1.20.5", "v1.21.4")
