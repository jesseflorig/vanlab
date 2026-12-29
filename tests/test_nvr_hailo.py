from pathlib import Path
import unittest

from jinja2 import Environment
import yaml


TASKS = yaml.safe_load((Path(__file__).resolve().parents[1] /
                        "roles/nvr/tasks/hailo.yml").read_text())


class HailoProvisioningTest(unittest.TestCase):
    def test_install_only_on_fresh_hosts(self):
        gate = next(t["ansible.builtin.assert"]["that"][0] for t in TASKS
                    if "ansible.builtin.assert" in t)
        install = next(t for t in TASKS if "block" in t)
        env = Environment()
        ok = "install ok installed 4.21.0"
        for pair, allowed, fresh in [
            (("", ""), True, True),
            ((ok, ok), True, False),
            ((ok, ""), False, False),
            ((ok, "install ok half-configured 4.21.0"), False, False),
            ((ok, "install ok installed 4.20.0"), False, False),
        ]:
            with self.subTest(pair=pair):
                context = dict(hailo_pcie_version="4.21.0", hailo_packages=dict(
                    results=[dict(rc=int(not s), stdout=s) for s in pair]))
                self.assertEqual(env.compile_expression(gate)(**context), allowed)
                self.assertEqual(allowed and env.compile_expression(
                    install["when"])(**context), fresh)

    def test_driver_answers_dkms_and_propagates_failures(self):
        block = next(t["block"] for t in TASKS if "block" in t)
        driver, = [t for t in block if "hailort-pcie-driver_" in
                   t.get("ansible.builtin.command", {}).get("cmd", "")]
        self.assertEqual(driver["ansible.builtin.command"]["stdin"], "Y")
        self.assertNotIn("failed_when", driver)
        self.assertFalse(driver.get("ignore_errors", False))
        self.assertTrue(any("dkms status" in t.get("ansible.builtin.command", {}).get("cmd", "")
                            and "installed" in t["failed_when"] for t in TASKS))
