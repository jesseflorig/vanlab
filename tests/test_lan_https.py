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
        self.edge, = [t["block"] for t in tasks if "block" in t and
                      "tailscale-https" in t.get("tags", [])]
        self.env = Environment(undefined=StrictUndefined)

    def test_creation_and_repair_use_the_same_host(self):
        create = self.tasks["dnat_create_result"]["ansible.builtin.uri"]["body"]
        repair = self.tasks["lan_https_repair"]["ansible.builtin.uri"]["body"]
        self.assertEqual(create["rule"]["destination"]["network"], "10.1.20.11/32")
        self.assertEqual(repair, {"rule": {"destination": {"network": "10.1.20.11/32"}}})

    def test_edge_redirect_is_limited_to_one_source_and_ingress(self):
        create, apply = self.edge[-2:]
        rule = create["ansible.builtin.uri"]["body"]["rule"]
        self.assertEqual(rule["source"], {"network": "10.1.10.10/32", "not": "0"})
        self.assertEqual(rule["destination"], {"network": "10.1.20.11/32", "port": "443", "not": "0"})
        self.assertEqual([rule[k] for k in ("interface", "protocol", "target", "local-port")],
                         ["opt1", "tcp", "10.1.20.11", "30443"])
        should_create = self.env.compile_expression(create["when"])
        self.assertTrue(should_create(ansible_check_mode=False, edge_rules=[]))
        self.assertFalse(should_create(ansible_check_mode=True, edge_rules=[]))
        self.assertFalse(should_create(ansible_check_mode=False, edge_rules=[rule]))
        self.assertEqual(apply["when"], "not ansible_check_mode and edge_create is changed")

    def test_edge_reload_accepts_only_successful_backend_status(self):
        failed = self.env.compile_expression(self.edge[-1]["failed_when"])
        for code, status, expected in [(200, "OK\n", False), (200, "ok", False),
                                       (200, "error", True), (200, "", True), (500, "ok", True)]:
            with self.subTest(code=code, status=status):
                self.assertEqual(failed(edge_apply=dict(status=code, json=dict(status=status))), expected)

    def test_edge_rule_drift_stops_deployment(self):
        rule = self.edge[-2]["ansible.builtin.uri"]["body"]["rule"].copy()
        for field in ("source", "destination"):
            rule.update({field + "." + k: v for k, v in rule.pop(field).items()})
        checks = [self.env.compile_expression(c) for c in self.edge[1]["ansible.builtin.assert"]["that"]]
        self.assertTrue(all(c(item=rule) for c in checks))
        for key, value in [("source.network", ""), ("source.not", "1"),
                           ("destination.network", ""), ("destination.not", "1"),
                           ("target", "10.1.20.13"), ("local-port", "30883"),
                           ("destination.port", "80"), ("disabled", "1")]:
            with self.subTest(key=key):
                self.assertFalse(all(c(item={**rule, key: value}) for c in checks))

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
