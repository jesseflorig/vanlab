"""Keep emergency CA refresh separate from Frigate config and client keys."""
from pathlib import Path
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]


class NvrMqttTest(unittest.TestCase):
    def test_refresh_uses_current_public_issuer_only(self):
        source = ROOT / "deploy/mqtt-trust-distribution/access.yaml"
        ca, = [doc for doc in yaml.safe_load_all(source.read_text())
               if doc and doc["kind"] == "ConfigMap" and doc["metadata"]["name"] == "mqtt-trust-public"]
        tasks = yaml.safe_load((ROOT / "roles/nvr/tasks/frigate-config.yml").read_text())
        read, deploy = [t for t in tasks if "nvr-mqtt-ca" in t.get("tags", [])]
        command = read["ansible.builtin.command"].strip()
        self.assertEqual(command, "kubectl get configmap " + ca["metadata"]["name"]
                         + " -n " + ca["metadata"]["namespace"]
                         + r" -o jsonpath='{.data.ca\.crt}'")
        self.assertFalse(read["check_mode"])
        copy = deploy["ansible.builtin.copy"]
        self.assertEqual(copy["content"], "{{ " + read["register"] + ".stdout }}\n")
        self.assertEqual(copy["dest"], "/var/lib/frigate/config/certs/ca.crt")
        self.assertIn("-checkend 0", copy["validate"])
        self.assertTrue(copy["backup"])
        self.assertEqual(deploy["notify"], "restart-frigate")
