"""Check the OPNsense exporter contract without contacting a firewall."""
import json
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

import yaml


ROOT = Path(__file__).resolve().parents[1]
EXPORTER = ROOT / "manifests/monitoring/exporter"


class ServiceAclTest(unittest.TestCase):
    def test_exporter_grant_is_limited_to_collector_reads(self):
        path = ROOT / "deploy/opnsense-monitoring/Vanlab/Exporter/ACL/ACL.xml"
        root = ET.parse(path).getroot()
        self.assertEqual(root.tag, "acl")
        grant, = root
        self.assertEqual(grant.tag, "vanlab-exporter-reads")
        self.assertEqual([child.tag for child in grant], ["name", "patterns"])
        self.assertEqual([node.text for node in grant.find("patterns")], [
            "api/diagnostics/traffic/interface",
            "api/routing/settings/searchGateway",
            "api/core/firmware/status",
            "api/cron/settings/searchJobs",
            "api/unbound/diagnostics/stats",
            "api/wireguard/service/show",
        ])

    def test_only_service_search_is_granted(self):
        path = ROOT / "deploy/opnsense-monitoring/Vanlab/Monitoring/ACL/ACL.xml"
        root = ET.parse(path).getroot()
        self.assertEqual(root.tag, "acl")
        grant, = root
        self.assertEqual(grant.tag, "vanlab-service-search")
        self.assertEqual([child.tag for child in grant], ["name", "patterns"])
        pattern, = grant.find("patterns")
        self.assertEqual(pattern.tag, "pattern")
        self.assertEqual(pattern.text, "api/core/service/search")


class ExporterTest(unittest.TestCase):
    def setUp(self):
        self.pod = yaml.safe_load((EXPORTER / "deployment.yaml").read_text())["spec"]["template"]["spec"]
        self.container, = self.pod["containers"]
        self.env = {e["name"]: e for e in self.container["env"]}

    def test_tls_uses_hostname_and_public_ca(self):
        host = "opnsense.fleet1.lan"
        self.assertEqual(self.pod["hostAliases"], [{"ip": "10.1.1.1", "hostnames": [host]}])
        self.assertIn("--opnsense.address=" + host, self.container["args"])
        self.assertEqual(self.env["OPNSENSE_EXPORTER_OPS_PROTOCOL"]["value"], "https")
        self.assertEqual(self.env["OPNSENSE_EXPORTER_OPS_INSECURE"]["value"], "false")
        self.assertNotIn("--opnsense.insecure", self.container["args"])
        volume, = self.pod["volumes"]
        mount, = self.container["volumeMounts"]
        self.assertTrue(mount["readOnly"])
        self.assertEqual(mount["name"], volume["name"])
        self.assertEqual(volume["configMap"]["name"], "opnsense-api-ca")
        self.assertEqual(volume["configMap"]["items"], [{"key": "ca.crt", "path": "ca.crt"}])
        self.assertEqual(self.env["SSL_CERT_FILE"]["value"], mount["mountPath"] + "/ca.crt")

    def test_probes_do_not_scrape_or_poll_unused_vpns(self):
        for probe in ("readinessProbe", "livenessProbe"):
            self.assertEqual(self.container[probe]["httpGet"], {"path": "/", "port": "metrics"})
        scrape = yaml.safe_load((EXPORTER / "scrapeconfig.yaml").read_text())["spec"]
        self.assertEqual(scrape["metricsPath"], "/metrics")
        self.assertEqual(scrape["scrapeInterval"], "60s")
        disabled = {arg for arg in self.container["args"] if arg.startswith("--exporter.disable-")}
        self.assertEqual(disabled, {"--exporter.disable-ipsec", "--exporter.disable-openvpn"})

    def test_private_monitoring_credentials_match_sealer(self):
        plays = yaml.safe_load((ROOT / "playbooks/utilities/seal-secrets.yml").read_text())
        play, = [p for p in plays if p.get("tags") == "opnsense-exporter"]
        secret = play["vars"]["monitoring_secret"]
        self.assertEqual(secret, "opnsense-monitoring-credentials")
        self.assertFalse(self.pod["automountServiceAccountToken"])
        seal, = [t for t in play["tasks"] if t.get("register") == "sealed_opnsense"]
        self.assertTrue(seal["no_log"])
        command = seal["ansible.builtin.command"]
        self.assertIn("exporter_secret", command["stdin"])
        self.assertNotIn("api_secret", json.dumps(command["argv"]))
        for key in ("key", "secret"):
            ref = self.env["OPNSENSE_EXPORTER_OPS_API_" + key.upper()]["valueFrom"]["secretKeyRef"]
            self.assertEqual(ref, {"name": secret, "key": "api-" + key})
            self.assertIn("opnsense_monitoring_api_" + key, seal["vars"]["exporter_secret"]["data"][ref["key"]])
