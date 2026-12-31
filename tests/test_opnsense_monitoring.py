import unittest
from unittest.mock import patch

from playbooks.network import opnsense_monitoring as monitor


class PluginTest(unittest.TestCase):
    @patch("subprocess.check_output", return_value="fixture\n")
    def test_vault_value_uses_stdin(self, decrypt):
        self.assertEqual(monitor.inventory_value("plain"), "plain")
        decrypt.assert_not_called()
        self.assertEqual(monitor.inventory_value({"__ansible_vault": "cipher"}), "fixture")
        decrypt.assert_called_once_with(["ansible-vault", "decrypt", "--output", "-"],
                                        input="cipher", text=True)

    def setUp(self):
        self.writes = []
        self.rules = {}
        self.settings = {"enabled": "0"}
        self.installed = False
        self.reload = " OK\n"

    def api(self, path, data=None):
        if data is not None:
            self.writes.append(path)
        if path == "diagnostics/interface/get_interface_statistics":
            return {"statistics": {"lan": {"name": "vlan02", "address": "10.1.20.1"}}}
        if path == "core/firmware/info":
            return {"plugin": [{"name": "os-node_exporter", "installed": str(int(self.installed))}]}
        if path == "core/firmware/install/os-node_exporter":
            self.installed = True
            return {"status": "ok"}
        if path == "firewall/filter/get":
            return {"filter": {"rules": {"rule": self.rules}}}
        if path == "firewall/filter/add_rule":
            self.rules[len(self.rules)] = data["rule"].copy()
            return {"result": "saved"}
        if path == "firewall/filter/apply":
            return {"status": self.reload}
        if path == "nodeexporter/general/get":
            return {"general": self.settings}
        if path == "nodeexporter/general/set":
            self.settings = data["general"]
            return {"result": "saved"}
        if path in ("nodeexporter/service/reconfigure", "nodeexporter/service/status"):
            return {"status": "running"}
        raise AssertionError(path)

    @patch("time.sleep")
    def test_check_install_and_repeat(self, sleep):
        monitor.configure(self.api)
        self.assertFalse(self.writes)
        monitor.configure(self.api, True)
        self.assertLess(self.writes.index("firewall/filter/apply"),
                        self.writes.index("nodeexporter/general/set"))
        self.assertEqual(self.settings["listenaddress"], "10.1.20.1")
        self.assertEqual(self.settings["exec"], "0")
        self.assertEqual(self.rules[0]["source_not"], "1")
        self.assertEqual(self.rules[0]["action"], "block")
        self.assertEqual(self.rules[1]["interface"], "opt2")
        for rule in self.rules.values():
            self.assertEqual(rule["destination_net"], "10.1.20.1")
            self.assertEqual(rule["source_net"], "10.1.20.0/24")
            self.assertEqual(rule["destination_port"], "9100")
        self.writes.clear()
        monitor.configure(self.api, True)
        self.assertFalse(self.writes)

    def test_filter_failure_prevents_enable(self):
        self.installed = True
        self.reload = "failed"
        with self.assertRaises(SystemExit):
            monitor.configure(self.api, True)
        self.assertEqual(self.settings["enabled"], "0")

    @patch("time.sleep")
    def test_firmware_gate_never_upgrades_or_changes_filter(self, sleep):
        def gated(path, data=None):
            if path == "core/firmware/upgradestatus":
                return {"log": "Installation out of date."}
            result = self.api(path, data)
            self.installed = False
            return result

        with self.assertRaisesRegex(SystemExit, "firmware update"):
            monitor.configure(gated, True)
        self.assertEqual(self.writes, ["core/firmware/install/os-node_exporter"])

    def test_rule_drift_stops_before_writes(self):
        self.rules[0] = dict(monitor.RULES[0], source_not="0")
        with self.assertRaises(SystemExit):
            monitor.configure(self.api, True)
        self.assertFalse(self.writes)
