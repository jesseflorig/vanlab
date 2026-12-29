"""Offline enrollment and TLS tests. No cluster or live identities required."""
from pathlib import Path
import re
import ssl
import subprocess
import tempfile
import unittest

from jinja2 import Environment, StrictUndefined
import yaml

from test_nvr_feed import OPENSSL, ROOT, accepted, issue

HOST = "nvr-loki.fleet1.lan"
URL = f"https://{HOST}:30443/loki/api/v1/push"
TASKS = yaml.safe_load((ROOT / "playbooks/nvr/loki-identity.yml").read_text())[0]["tasks"]


class NvrLokiTest(unittest.TestCase):
    def test_only_enrolled_writer_connects(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            command, = [t["ansible.builtin.command"]["argv"] for t in TASKS
                        if t["name"].startswith("Generate a dedicated")]
            argv = [a.replace("/etc/vanlab-loki/", "") for a in command]
            if OPENSSL.exists():
                argv[0] = str(OPENSSL)
            subprocess.run(argv, cwd=root, check=True, capture_output=True)
            crt, key = root / "writer.crt", root / "writer.key"
            self.assertEqual(key.stat().st_mode & 0o777, 0o600)
            verify = TASKS[-1]["block"][0]["ansible.builtin.shell"]
            verify = verify.replace("cd /etc/vanlab-loki", "cd .").replace(
                'test "$(stat -c %u writer.key)" = 0', "test -f writer.key")
            if OPENSSL.exists():
                verify = verify.replace("openssl ", str(OPENSSL) + " ")
            subprocess.run(["bash", "-c", verify], cwd=root, capture_output=True, check=True)
            server_crt, server_key = issue(root / "server", server=True, hostname=HOST)
            server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            server.load_cert_chain(server_crt, server_key)
            server.verify_mode = ssl.CERT_REQUIRED
            server.load_verify_locations(cafile=crt)
            client = ssl.create_default_context(cafile=server_crt)
            self.assertFalse(accepted(server, client, HOST))
            client.load_cert_chain(*issue(root / "mqtt"))
            self.assertFalse(accepted(server, client, HOST))
            client.load_cert_chain(crt, key)
            self.assertFalse(accepted(server, client, "loki.fleet1.lan"))
            self.assertTrue(accepted(server, client, HOST))

    def test_single_exact_route_and_public_pin(self):
        option, ingress = yaml.safe_load_all((ROOT / "deploy/nvr-loki/route.yaml").read_text())
        self.assertEqual(option["metadata"]["namespace"], "monitoring")
        self.assertEqual(ingress["metadata"]["namespace"], "monitoring")
        self.assertEqual(option["spec"]["clientAuth"], dict(
            secretNames=["nvr-loki-public"], clientAuthType="RequireAndVerifyClientCert"))
        self.assertTrue(option["spec"]["sniStrict"])
        self.assertEqual(ingress["spec"]["tls"]["options"], {"name": option["metadata"]["name"]})
        self.assertEqual(ingress["spec"]["entryPoints"], ["websecure"])
        route, = ingress["spec"]["routes"]
        self.assertEqual(route["match"], f"Host(`{HOST}`) && Method(`POST`) && Path(`/loki/api/v1/push`)")
        self.assertEqual(route["services"], [dict(name="loki", port=3100)])
        pin = TASKS[-1]["block"][-1]["block"][-1]["ansible.builtin.command"]["stdin"]
        secret = yaml.safe_load(pin)
        self.assertEqual(secret["metadata"], dict(name="nvr-loki-public", namespace="monitoring"))
        self.assertTrue(secret["immutable"])
        self.assertEqual(secret["data"], {"ca.crt": "{{ writer_public.content }}"})

    def test_rendered_writer_and_journal_filter(self):
        role = ROOT / "roles/nvr"
        env = Environment(undefined=StrictUndefined)
        tasks = yaml.safe_load((role / "tasks/logging.yml").read_text())
        probe = tasks[2]["ansible.builtin.uri"]
        self.assertEqual(probe["status_code"], 204)
        self.assertEqual(probe["follow_redirects"], "none")
        stream, = probe["body"]["streams"]
        self.assertEqual(stream["stream"], {"job": "nvr-ingest-check"})
        (timestamp, message), = stream["values"]
        self.assertTrue(message)
        self.assertEqual(env.from_string(timestamp).render(
            ansible_facts={"date_time": {"epoch": "1798504761"}}), "1798504761000000000")
        allow = env.compile_expression(tasks[0]["ansible.builtin.assert"]["that"][0])
        self.assertTrue(allow(nvr_loki_push_url=URL))
        for other in ("", URL.replace("https", "http"), URL.replace(HOST, "loki.fleet1.lan"), URL + "/"):
            self.assertFalse(allow(nvr_loki_push_url=other))
        config = env.from_string((role / "templates/alloy-nvr.config.j2").read_text()).render(
            nvr_loki_push_url=URL)
        self.assertIn(f'url = "{URL}"', config)
        self.assertIn('follow_redirects = false', config)
        self.assertNotIn("insecure_skip_verify", config)
        for field, name in [("ca_file", "ca_path"), ("key_file", "client_key"), ("cert_file", "client_cert")]:
            self.assertIn(f'{field} = "{tasks[2]["ansible.builtin.uri"][name]}"', config)
        pattern = re.search('regex = "([^"]+)"', config)[1]
        for labels in ("kernel;", "journal;1"):
            self.assertTrue(re.fullmatch(pattern, labels))
        for labels in ("stdout;100", "journal;11", "syslog;42"):
            self.assertFalse(re.fullmatch(pattern, labels))
