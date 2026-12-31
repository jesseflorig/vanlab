"""Protect the Home Assistant HTTP migration and shared package mount."""
from pathlib import Path
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1] / "manifests/home-automation"


class HomeAssistantPackagesTest(unittest.TestCase):
    def test_proxy_settings_stay_out_of_packages(self):
        packages = yaml.safe_load((ROOT / "prereqs/config-extra.yaml").read_text())
        data = packages["data"]
        self.assertNotIn("http.yaml", data)
        for name, body in data.items():
            if name.endswith((".yaml", ".yml")):
                self.assertNotIn("http:", [line.strip() for line in body.splitlines()])
        self.assertIn("frigate", yaml.safe_load(data["frigate.yaml"]))
        self.assertEqual(data["mqtt_trust.yaml"].strip(),
                         "!include_dir_merge_named /config/mqtt-trust/packages")
        values = yaml.safe_load((ROOT / "home-assistant-values.yaml").read_text())
        volumes = {v["name"]: v for v in values["additionalVolumes"]}
        mount, = [m for m in values["additionalMounts"] if m["mountPath"] == "/config/packages"]
        self.assertTrue(mount["readOnly"])
        self.assertEqual(volumes[mount["name"]]["configMap"]["name"], packages["metadata"]["name"])
