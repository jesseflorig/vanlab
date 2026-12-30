"""Use Ansible's Python with Helm and promtool on PATH. No cluster required."""
from pathlib import Path
import json
import re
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
    def test_etcd_textfile_directory(self):
        config = yaml.safe_load(values())
        args = config["prometheus-node-exporter"]["extraArgs"]
        self.assertIn("--collector.textfile.directory=/host/root/run/vanlab-etcd", args)
        for option in ("mount-points-exclude", "fs-types-exclude"):
            self.assertTrue(any(a.startswith("--collector.filesystem." + option + "=")
                                for a in args))
        self.assertFalse(config["kubeEtcd"]["enabled"])

    def test_logging_monitor(self):
        monitor = yaml.safe_load((ROLE / "files/logging-servicemonitor.yaml").read_text())
        self.assertEqual(monitor["kind"], "ServiceMonitor")
        spec = monitor["spec"]
        self.assertNotIn("namespaceSelector", spec)
        self.assertEqual(spec["selector"]["matchExpressions"], [
            {"key": "app.kubernetes.io/name", "operator": "In", "values": ["alloy", "loki"]}
        ])
        endpoint, = spec["endpoints"]
        self.assertEqual((endpoint["port"], endpoint["path"]), ("http-metrics", "/metrics"))
        rule, = endpoint["relabelings"]
        self.assertEqual(rule["action"], "keep")
        self.assertEqual(rule["sourceLabels"], ["__meta_kubernetes_service_name"])
        services = ["alloy", "loki", "loki-headless", "loki-canary", "loki-chunks-cache"]
        self.assertEqual([s for s in services if re.fullmatch(rule["regex"], s)], ["alloy", "loki"])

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

    def test_root_disk_rule(self):
        self.check_rules(ROLE / "files/root-disk.yaml", "root-disk.test.yml")

    def test_etcd_rule(self):
        self.check_rules(ROLE / "files/etcd.yaml", "etcd.test.yml")

    def test_edge_rules(self):
        directory = ROOT / "deploy/edge-monitoring"
        spec = yaml.safe_load((directory / "scrape.yaml").read_text())["spec"]
        cert = yaml.safe_load((directory / "certificate.yaml").read_text())["spec"]
        self.assertEqual(spec["jobName"], "edge-node-exporter")
        self.assertEqual(spec["scheme"], "HTTPS")
        self.assertFalse(spec["tlsConfig"].get("insecureSkipVerify"))
        self.assertEqual(spec["tlsConfig"]["ca"]["secret"],
                         {"name": cert["secretName"], "key": "ca.crt"})
        self.assertEqual(spec["staticConfigs"], [{"targets": [cert["ipAddresses"][0] + ":9100"]}])
        route = yaml.safe_load((ROLE / "files/k3s-mobile-route.yaml").read_text())
        matcher = route["spec"]["route"]["matchers"][0]["value"]
        rules = yaml.safe_load((directory / "rules.yaml").read_text())["spec"]["groups"][0]["rules"]
        for rule in rules:
            self.assertTrue(re.fullmatch(matcher, rule["alert"]))
            self.assertEqual(rule["labels"]["namespace"], "monitoring")
        self.assertFalse(re.fullmatch(matcher, "EdgeUnknown"))
        self.check_rules(directory / "rules.yaml", "edge.test.yml")

    def test_opnsense_dashboard(self):
        path = ROOT / "manifests/monitoring/exporter/dashboard-configmap.yaml"
        dashboard = json.loads(yaml.safe_load(path.read_text())["data"]["opnsense-exporter.json"])
        panels = {p["title"]: p for p in dashboard["panels"]}
        errors = panels["[TOTAL] Errors By Interface"]["targets"]
        self.assertEqual([t["expr"].split("{")[0] for t in errors], [
            "opnsense_interfaces_input_errors_total", "opnsense_interfaces_output_errors_total"
        ])
        self.assertIn("opnsense_up", panels["OPNsense API collection"]["targets"][0]["expr"])

    def test_opnsense_rules(self):
        directory = ROOT / "deploy/opnsense-monitoring"
        mobile = yaml.safe_load((directory / "mobile.yaml").read_text())["spec"]
        pattern = mobile["route"]["matchers"][0]["value"]
        self.assertFalse(re.fullmatch(pattern, "OpnsenseUnknown"))
        self.assertTrue(mobile["receivers"][0]["webhookConfigs"][0]["sendResolved"])
        for path, fixture in [("api-rules.yaml", "opnsense-api.test.yml"),
                              ("host/rules.yaml", "opnsense-host.test.yml")]:
            for rule in yaml.safe_load((directory / path).read_text())["spec"]["groups"][0]["rules"]:
                self.assertTrue(re.fullmatch(pattern, rule["alert"]))
                self.assertEqual(rule["labels"]["namespace"], "monitoring")
            self.check_rules(directory / path, fixture)

    def test_opnsense_host(self):
        directory = ROOT / "deploy/opnsense-monitoring/host"
        scrape = yaml.safe_load((directory / "scrape.yaml").read_text())["spec"]
        self.assertEqual(scrape["staticConfigs"], [{"targets": ["10.1.20.1:9100"]}])
        data = yaml.safe_load((directory / "dashboard.yaml").read_text())["data"]
        panels = json.loads(data["opnsense-host.json"])["panels"]
        self.assertEqual(len(panels), 10)
        for panel in panels:
            for target in panel["targets"]:
                self.assertIn('job="' + scrape["jobName"] + '"', target["expr"])
                self.assertNotIn("MemAvailable", target["expr"])

    def test_nvr_rules(self):
        directory = ROOT / "manifests/monitoring/exporter"
        target = yaml.safe_load((directory / "nvr-scrape.yaml").read_text())
        self.assertEqual(target["spec"]["jobName"], "nvr-node-exporter")
        self.assertEqual(target["spec"]["staticConfigs"], [{"targets": ["10.1.10.11:9100"]}])
        self.assertEqual(target["spec"]["scrapeInterval"], "30s")
        self.check_rules(directory / "nvr-rules.yaml", "nvr.test.yml")

    def test_mqtt_trust_rules(self):
        self.check_rules(ROOT / "deploy/mqtt-trust-observer/alerts.yaml", "mqtt-trust.test.yml")

    def test_mqtt_client_expiry_windows(self):
        # promtool's clock starts at the Unix epoch. Shift only the fixed baseline.
        rule = ROOT / "deploy/mqtt-trust-observer/alerts.yaml"
        data = yaml.safe_load(rule.read_text())
        with tempfile.TemporaryDirectory() as tmp:
            fixture = Path(tmp) / "alerts.yaml"
            for days, alert, severity, summary in [
                (30, "VanlabMqttRenewalPending", "warning",
                 "MQTT issuer renewed or client trust expires within 30 days. Check Frigate, Home Assistant and Node-RED."),
                (7, "VanlabMqttTrustCritical", "critical",
                 "MQTT client trust baseline expires within 7 days or has expired. Verify all three clients now."),
            ]:
                data["spec"]["groups"][0]["rules"][0]["expr"] = f"vector({days * 86400 + 60})"
                fixture.write_text(yaml.safe_dump(data))
                other = "VanlabMqttRenewalPending" if days == 7 else "VanlabMqttTrustCritical"
                sample = Path(tmp) / "expiry.yml"
                sample.write_text(yaml.safe_dump(dict(
                    rule_files=["rules.yml"], evaluation_interval="1m",
                    tests=[dict(interval="1m", alert_rule_test=[
                        dict(eval_time="10m", alertname=alert, exp_alerts=[]),
                        dict(eval_time="11m", alertname=other, exp_alerts=[]),
                        dict(eval_time="11m", alertname=alert, exp_alerts=[
                            dict(exp_labels=dict(namespace="monitoring", severity=severity),
                                 exp_annotations=dict(summary=summary))]),
                    ])])))
                self.check_rules(fixture, sample)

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
