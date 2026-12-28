from pathlib import Path
import unittest

from jinja2 import Template
import yaml


class AlloyTest(unittest.TestCase):
    def test_node_local_discovery(self):
        role = Path(__file__).resolve().parents[1] / "roles/alloy"
        defaults = yaml.safe_load((role / "defaults/main.yml").read_text())

        def render(name):
            return Template((role / "templates" / name).read_text()).render(**defaults)

        values = yaml.safe_load(render("values.yaml.j2"))
        self.assertEqual(values["controller"]["type"], "daemonset")
        for config in (values["alloy"]["configMap"]["content"], render("config.alloy.j2")):
            with self.subTest(config=config[:20]):
                self.assertRegex(config, r'discovery\.kubernetes "pods"\s*\{\s*role = "pod"\s*'
                                 r'selectors\s*\{\s*role\s*= "pod"\s*'
                                 r'field = "spec\.nodeName=" \+ sys\.env\("HOSTNAME"\)')
                self.assertIn('loki.source.journal "system"', config)
                self.assertIn('loki.source.kubernetes "pods"', config)
                self.assertEqual(config.count("loki.write.default.receiver"), 2)
                self.assertIn(defaults["alloy_loki_endpoint"], config)
