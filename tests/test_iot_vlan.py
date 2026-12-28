"""Offline checks that VLAN30 devices reach only DNS, NTP and the MQTT broker."""

import ipaddress
import unittest
from pathlib import Path

import yaml
from jinja2 import Environment, StrictUndefined

# Made by hand in the OPNsense web UI. Evaluated after the managed rules.
WEB_UI_OPEN_RULE = {"action": "pass", "description": "web UI open rule"}


def in_network(address, network):
    if network in (None, "any"):
        return True
    return ipaddress.ip_address(address) in ipaddress.ip_network(network, strict=False)


def first_match(rules, protocol, source, destination, port):
    for rule in rules:
        if (
            protocol in rule.get("protocol", protocol).split("/")
            and in_network(source, rule.get("source_net"))
            and in_network(destination, rule.get("destination_net"))
            and rule.get("destination_port", str(port)) == str(port)
        ):
            return rule
    return None


class IotVlanTest(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).parents[1] / "playbooks/network/network-deploy.yml"
        play = yaml.safe_load(path.read_text())[0]
        self.vars = play["vars"]
        self.tasks = {task.get("register"): task for task in play["tasks"]}
        self.rules = sorted(self.vars["iot_rules"], key=lambda rule: rule["seq"])

    def action(self, protocol, destination, port, source="10.1.30.50"):
        rules = [*self.rules, WEB_UI_OPEN_RULE]
        return first_match(rules, protocol, source, destination, port)["action"]

    def test_required_services_are_allowed(self):
        for protocol, destination, port in [
            ("UDP", "10.1.30.1", 53), ("TCP", "10.1.30.1", 53),
            ("UDP", "10.1.30.1", 123), ("TCP", "10.1.20.11", 30883),
        ]:
            with self.subTest(protocol=protocol, destination=destination, port=port):
                self.assertEqual(self.action(protocol, destination, port), "pass")

    def test_everything_else_is_blocked(self):
        for protocol, destination, port in [
            ("TCP", "10.1.30.1", 443), ("TCP", "10.1.30.1", 22),
            ("TCP", "10.1.1.1", 443), ("TCP", "10.1.1.11", 80),
            ("TCP", "10.1.10.11", 22), ("TCP", "10.1.20.11", 22),
            ("TCP", "10.1.20.11", 6443), ("TCP", "10.1.20.11", 30443),
            ("TCP", "10.1.20.12", 30883), ("UDP", "10.1.20.11", 30883),
            ("TCP", "10.1.40.11", 554), ("TCP", "10.1.50.100", 443),
            ("ICMP", "10.1.1.1", 0), ("TCP", "1.1.1.1", 443), ("UDP", "8.8.8.8", 53),
        ]:
            with self.subTest(protocol=protocol, destination=destination, port=port):
                self.assertEqual(self.action(protocol, destination, port), "block")

    def test_unexpected_source_address_is_blocked(self):
        self.assertEqual(
            self.action("TCP", "10.1.20.11", 30883, source="10.1.20.99"), "block")

    def test_rules_apply_to_incoming_iot_traffic(self):
        for rule in self.rules:
            self.assertEqual((rule["interface"], rule["direction"]), ("opt3", "in"))

    def test_rule_keys_are_unique(self):
        # The playbook finds existing rules by description.
        rules = self.vars["nvr_rules"] + self.vars["wifi_rules"] + self.vars["iot_rules"]
        for key in ("description", "seq"):
            values = [rule[key] for rule in rules]
            self.assertEqual(len(values), len(set(values)), key)

    def test_playbook_applies_the_rules_and_stops_on_rejection(self):
        task = self.tasks["wifi_rule_result"]
        env = Environment(undefined=StrictUndefined)
        loop = env.compile_expression(task["loop"].strip("{} "))
        self.assertEqual(loop(**self.vars)[-len(self.rules):], self.vars["iot_rules"])
        failed = env.compile_expression(task["failed_when"])
        self.assertFalse(failed(wifi_rule_result={"json": {"result": "saved"}}))
        self.assertTrue(failed(wifi_rule_result={"json": {"result": "failed"}}))
        self.assertTrue(failed(wifi_rule_result={"status": 500}))


if __name__ == "__main__":
    unittest.main()
