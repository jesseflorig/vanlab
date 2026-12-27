"""Use Ansible's Python with Helm and promtool on PATH. No cluster required."""
from pathlib import Path
import subprocess
import tempfile
import unittest

import jinja2
import yaml


ROOT = Path(__file__).resolve().parents[1]
ROLE = ROOT / "roles/kube-prometheus-stack"
DEFAULTS = yaml.safe_load((ROLE / "defaults/main.yml").read_text())


def values():
    template = jinja2.Template((ROLE / "templates/values.yaml.j2").read_text(),
                               undefined=jinja2.StrictUndefined)
    return template.render({**DEFAULTS, "grafana_admin_password": "fixture",
                            "grafana_oidc_client_id": "fixture",
                            "grafana_oidc_client_secret": "fixture"})


def helm_command():
    return ["helm", "template", DEFAULTS["prometheus_stack_release"],
            "kube-prometheus-stack", "--repo", "https://prometheus-community.github.io/helm-charts",
            "--namespace", DEFAULTS["monitoring_namespace"], "--kube-version", "1.34.6",
            "--version", DEFAULTS["prometheus_stack_chart_version"],
            "--show-only", "templates/prometheus/prometheus.yaml", "-f", "-"]


class PrometheusTest(unittest.TestCase):
    def check_render(self, rendered):
        resource = yaml.safe_load(rendered)
        self.assertEqual(resource["kind"], "Prometheus")
        spec = resource["spec"]
        self.assertEqual(spec["retention"], "10d")
        self.assertEqual(spec["retentionSize"], "30GB")
        self.assertNotIn("kubernetes.io/hostname", spec.get("nodeSelector") or {})
        claim = spec["storage"]["volumeClaimTemplate"]
        self.assertEqual(claim["spec"]["resources"]["requests"]["storage"], "40Gi")
        self.assertEqual(claim["spec"]["storageClassName"], "longhorn")
        self.assertEqual(claim["spec"]["accessModes"], ["ReadWriteOnce"])
        for label in ["recurring-job.longhorn.io/source", "recurring-job-group.longhorn.io/tier-b"]:
            self.assertEqual(claim["metadata"]["labels"][label], "enabled")

    def test_render(self):
        self.check_render(subprocess.check_output(helm_command(), input=values(), text=True))

    def test_memory_rules(self):
        self.check_rules(ROLE / "files/k3s-memory.yaml", "k3s-memory.test.yml")

    def test_backup_rule(self):
        rule = ROOT / "manifests/longhorn-backup/prometheus-rules.yaml"
        self.check_rules(rule, "longhorn-backup.test.yml")

    def check_rules(self, rule, fixture):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "rules.yml").write_text(yaml.safe_dump(yaml.safe_load(rule.read_text())["spec"]))
            (path / "sample.yml").write_bytes((ROOT / "tests" / fixture).read_bytes())
            subprocess.run(["promtool", "test", "rules", "sample.yml"], cwd=tmp, check=True)


if __name__ == "__main__":
    unittest.main()
