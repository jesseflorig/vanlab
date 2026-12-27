"""Offline checks using Ansible's existing Python environment."""

import unittest
from pathlib import Path

import yaml
from jinja2 import Environment, StrictUndefined


class LanHttpsTest(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).parents[1] / "playbooks/network/network-deploy.yml"
        tasks = yaml.safe_load(path.read_text())[0]["tasks"]
        self.tasks = {task.get("register"): task for task in tasks}
        self.env = Environment(undefined=StrictUndefined)

    def test_creation_and_repair_use_the_same_host(self):
        create = self.tasks["dnat_create_result"]["ansible.builtin.uri"]["body"]
        repair = self.tasks["lan_https_repair"]["ansible.builtin.uri"]["body"]
        self.assertEqual(create["rule"]["destination"]["network"], "10.1.20.11/32")
        self.assertEqual(repair, {"rule": {"destination": {"network": "10.1.20.11/32"}}})

    def test_only_repair_the_unrestricted_lan_https_rule(self):
        rule = {
            "interface": "lan", "ipprotocol": "inet", "protocol": "tcp",
            "destination.port": "443", "destination.not": "0",
            "destination.address": "", "destination.network": "",
            "source.address": "", "source.network": "",
            "target": "10.1.20.11", "local-port": "30443",
        }
        checks = [self.env.compile_expression(expr)
                  for expr in self.tasks["lan_https_repair"]["when"]]
        self.assertTrue(all(check(item=rule) for check in checks))
        for key, value in [
            ("destination.network", "10.1.20.11/32"), ("interface", "opt5"),
            ("destination.port", "8883"), ("target", "10.1.20.13"),
            ("source.network", "lan"), ("destination.not", "1"),
        ]:
            with self.subTest(field=key):
                self.assertFalse(all(check(item={**rule, key: value}) for check in checks))


if __name__ == "__main__":
    unittest.main()
