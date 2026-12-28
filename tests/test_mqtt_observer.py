import base64
from datetime import timedelta
import hashlib
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import jinja2
from cryptography import x509
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import hashes
import yaml

ROOT = Path(__file__).resolve().parents[1] / "deploy/mqtt-trust-observer"
spec = spec_from_file_location("observe", ROOT / "observe.py")
obs = module_from_spec(spec)
spec.loader.exec_module(obs)


def helper(name):
    path = ROOT.parent / "mqtt-trust-distribution" / (name + ".py")
    source = spec_from_file_location(name, path)
    module = module_from_spec(source)
    with patch.dict(sys.modules, observe=obs), patch.object(sys, "path", sys.path.copy()):
        source.loader.exec_module(module)
    return module


publisher = helper("publish")
client = helper("client")


class ObserverTests(unittest.TestCase):
    def test_node_red_projects_only_published_ca_at_existing_flow_path(self):
        repo = ROOT.parents[1]
        role = repo / "roles/node-red"
        defaults = yaml.safe_load((role / "defaults/main.yml").read_text())
        template = jinja2.Template((role / "templates/values.yaml.j2").read_text(),
                                   undefined=jinja2.StrictUndefined)
        desired = yaml.safe_load((repo / "manifests/home-automation/node-red-values.yaml").read_text())
        self.assertEqual(yaml.safe_load(template.render(defaults)), desired)
        self.assertEqual(desired["deploymentStrategy"], "Recreate")
        watch = desired["deploymentAnnotations"]["configmap.reloader.stakater.com/reload"]
        self.assertEqual(watch, "mqtt-trust-public")
        volume, = desired["extraVolumes"]
        self.assertEqual(desired["extraVolumeMounts"], [
            dict(name=volume["name"], mountPath="/certs/mqtt-client", readOnly=True)])
        self.assertEqual(volume["projected"]["sources"], [
            {"configMap": dict(name=watch, items=[dict(key="ca.crt", path="ca.crt")])},
            {"secret": dict(name="node-red-mqtt-client",
                            items=[dict(key=f, path=f) for f in ("tls.crt", "tls.key")])}])

    def test_issuer_lifetime_preserves_pinned_key(self):
        repo = ROOT.parents[1]
        specs = []
        for path in ("manifests/home-automation/prereqs/ca-issuer.yaml",
                     "roles/mosquitto/templates/ca-issuer.yaml.j2"):
            docs = yaml.safe_load_all((repo / path).read_text())
            ca, = [d for d in docs if d["kind"] == "Certificate"]
            self.assertEqual(ca["metadata"]["name"], "home-automation-ca")
            specs.append(ca["spec"])
        self.assertEqual(*specs)
        self.assertEqual(specs[0]["duration"], "26280h")
        self.assertEqual(specs[0]["renewBefore"], "2160h")
        self.assertEqual(specs[0]["privateKey"]["rotationPolicy"], "Never")
        self.assertEqual(specs[0]["secretName"], "home-automation-ca-secret")

    def test_home_assistant_pinned_and_read_only(self):
        repo = ROOT.parents[1]
        role = repo / "roles/home-assistant"
        defaults = yaml.safe_load((role / "defaults/main.yml").read_text())
        template = jinja2.Template((role / "templates/values.yaml.j2").read_text(),
                                   undefined=jinja2.StrictUndefined)
        desired = yaml.safe_load((repo / "manifests/home-automation/home-assistant-values.yaml").read_text())
        self.assertEqual(yaml.safe_load(template.render(defaults)), desired)
        tag = desired["image"]["tag"]
        self.assertRegex(tag, r"^2026\.12\.3@sha256:[0-9a-f]{64}$")
        init, = desired["initContainers"]
        self.assertEqual(init["image"], desired["image"]["repository"] + ":" + tag)
        self.assertEqual(init["imagePullPolicy"], "IfNotPresent")
        self.assertEqual(desired["image"]["pullPolicy"], "IfNotPresent")
        mount_patch = ROOT.parent / "mqtt-trust-distribution/home-assistant-values.patch.yaml"
        for field, items in yaml.safe_load(mount_patch.read_text()).items():
            for item in items:
                self.assertIn(item, desired[field])
        mounts = {m["name"] for m in desired["additionalMounts"]}
        self.assertTrue({"config-extra", "mqtt-client-cert", "shared-certs"} <= mounts)

    def test_alert_baseline_matches_verified_client_expiry(self):
        rules = yaml.safe_load((ROOT / "alerts.yaml").read_text())["spec"]["groups"][0]["rules"]
        self.assertEqual(rules[0]["expr"], f"vector({int(obs.EXPIRES.timestamp())})")

    def setUp(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.now = obs.EXPIRES - timedelta(days=10)
        pin = self.key.public_key().public_bytes(obs.Encoding.DER,
                                               obs.PublicFormat.SubjectPublicKeyInfo)
        self.baseline = self.issue(0)
        ca = x509.load_pem_x509_certificate(self.baseline)
        config = patch.multiple(obs, PIN=hashlib.sha256(pin).hexdigest(),
                                BASELINE=ca.fingerprint(hashes.SHA256()).hex())
        config.start()
        self.addCleanup(config.stop)

    def issue(self, offset, ca=True, signer=None):
        subject = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, obs.NAME)])
        builder = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
                   .public_key(self.key.public_key()).serial_number(x509.random_serial_number())
                   .not_valid_before(self.now - timedelta(days=30))
                   .not_valid_after(obs.EXPIRES + timedelta(days=offset))
                   .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True))
        return builder.sign(signer or self.key, hashes.SHA256()).public_bytes(obs.Encoding.PEM)

    def test_baseline_and_renewal(self):
        self.assertEqual(obs.validate(self.baseline, self.now)[0], "baseline")
        self.assertEqual(obs.validate(self.issue(90), self.now)[0], "renewal_pending")

    def test_same_key_different_identifiers_across_broker_renewal(self):
        name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, obs.NAME)])
        leaf_key = ec.generate_private_key(ec.SECP256R1())

        def issue(identifier, ca):
            subject = name if ca else x509.Name([x509.NameAttribute(
                x509.NameOID.COMMON_NAME, "broker.invalid")])
            extension = (x509.SubjectKeyIdentifier(identifier) if ca else
                         x509.AuthorityKeyIdentifier(identifier, None, None))
            return (x509.CertificateBuilder().subject_name(subject).issuer_name(name)
                    .serial_number(x509.random_serial_number())
                    .public_key((self.key if ca else leaf_key).public_key())
                    .not_valid_before(self.now - timedelta(days=1))
                    .not_valid_after(self.now + timedelta(days=20))
                    .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
                    .add_extension(extension, critical=False)
                    .sign(self.key, hashes.SHA256()).public_bytes(obs.Encoding.PEM))

        old, new = [issue(i, True) for i in (b"a" * 20, b"b" * 20)]
        with tempfile.TemporaryDirectory() as temp:
            roots, leaf = Path(temp) / "roots.pem", Path(temp) / "broker.pem"
            for identifier, expected in ((b"a" * 20, [True, False, True]),
                                         (b"b" * 20, [False, True, True])):
                leaf.write_bytes(issue(identifier, False))
                for bundle, success in zip((old, new, old + new), expected):
                    roots.write_bytes(bundle)
                    result = subprocess.run(["openssl", "verify", "-attime", str(int(self.now.timestamp())),
                                             "-CAfile", str(roots), str(leaf)], capture_output=True)
                    self.assertEqual(result.returncode == 0, success, result.stderr)

    def test_retired_bridge_cannot_reinstall_a_pair(self):
        with self.assertRaisesRegex(ValueError, "bridge_retired"):
            obs.bridge_parts(self.baseline + self.issue(900), self.now)

    def test_bridge_is_exact_and_requires_explicit_finalization(self):
        new = self.issue(900)
        pair = self.baseline + new
        fingerprint = x509.load_pem_x509_certificate(new).fingerprint(hashes.SHA256()).hex()
        stored = {"metadata": {"resourceVersion": "8"},
                  "data": {"revision": "4", "ca.crt": self.baseline.decode()}}

        def request(payload=None):
            if payload:
                stored["data"].update(payload["data"])
            return stored

        with patch.object(obs, "REVISION_5", fingerprint), patch.object(publisher, "datetime") as clock, \
                patch.object(obs, "check_broker") as tls, patch.object(publisher, "request", request), \
                patch.object(obs, "public_request", return_value=(5, new)):
            clock.now.return_value = self.now
            for invalid in (new + self.baseline, pair + new, pair + b"junk",
                            self.baseline + self.issue(901), self.baseline * 2):
                with self.assertRaises(ValueError):
                    obs.bridge_parts(invalid, self.now)
            with self.assertRaises(ValueError):
                obs.validate(pair, self.now)
            tls.side_effect = OSError
            with self.assertRaises(OSError):
                publisher.publish(True, "bridge")
            self.assertEqual(stored["data"]["revision"], "4")
            tls.side_effect = None
            self.assertEqual(publisher.publish(True, "bridge"), "published")
            tls.assert_called_with(pair)
            self.assertEqual(stored["data"]["previous.crt"], self.baseline.decode())
            self.assertEqual(publisher.publish(True), "awaiting_finalization")
            tls.side_effect = OSError
            with self.assertRaises(OSError):
                publisher.publish(True, "finalize")
            tls.assert_called_with(new)
            self.assertEqual(stored["data"]["ca.crt"], pair.decode())
            tls.side_effect = None
            self.assertEqual(publisher.publish(True, "finalize"), "published")
            self.assertEqual(stored["data"]["ca.crt"], new.decode())
            self.assertEqual(stored["data"]["previous.crt"], pair.decode())

    def test_bridge_client_rollback_and_cutover(self):
        new = self.issue(900)
        pair = self.baseline + new
        fingerprint = x509.load_pem_x509_certificate(new).fingerprint(hashes.SHA256()).hex()
        with tempfile.TemporaryDirectory() as temp, patch.object(client, "datetime") as clock, \
                patch.object(obs, "REVISION_5", fingerprint), patch.object(obs, "check_broker") as tls:
            clock.now.return_value = self.now
            path = Path(temp) / "ca.crt"
            path.write_bytes(self.baseline)
            trust = client.Trust(path, "example.invalid", 8883)
            self.assertEqual(trust.stage(pair, True), "staged")
            self.assertEqual(trust.confirm(), "confirmed")
            self.assertEqual(trust.stage(pair, True), "unchanged")
            for invalid in (self.baseline, self.issue(901), pair + new):
                with self.assertRaises(ValueError):
                    trust.stage(invalid, True)
            tls.side_effect = OSError
            with self.assertRaises(OSError):
                trust.stage(new, True)
            self.assertEqual(path.read_bytes(), pair)
            tls.side_effect = None
            self.assertEqual(trust.stage(new, True), "staged")
            self.assertEqual(trust.rollback(), "restored")
            self.assertEqual(path.read_bytes(), pair)
            with self.assertRaisesRegex(ValueError, "rejected_revision"):
                trust.stage(new, True)

    def test_publisher_guard_and_optimistic_patch(self):
        stored = {"metadata": {"resourceVersion": "7"}, "data": {"ca.crt": self.baseline.decode()}}
        with patch.object(publisher, "datetime") as clock, patch.object(obs, "check_broker"), \
                patch.object(obs, "public_request") as read, patch.object(publisher, "request") as request:
            clock.now.return_value = self.now
            request.return_value = stored
            read.return_value = 4, self.baseline
            self.assertEqual(publisher.publish(True), "unchanged")
            request.assert_called_once_with()
            newer = self.issue(90)
            read.return_value = 5, newer
            self.assertEqual(publisher.publish(), "would_publish")
            request.side_effect = [stored, {"data": {"ca.crt": newer.decode()}}]
            self.assertEqual(publisher.publish(True), "published")
            payload, = request.call_args.args
            self.assertEqual(payload["metadata"], {"resourceVersion": "7"})
            self.assertEqual(payload["data"]["previous.crt"], self.baseline.decode())
            self.assertEqual(payload["data"]["ca.crt"], newer.decode())

    def test_suspended_and_least_privilege(self):
        output = subprocess.check_output(["kubectl", "kustomize", str(ROOT.parent / "mqtt-trust-distribution")])
        docs = {d["kind"]: d for d in yaml.safe_load_all(output)
                if d["metadata"]["name"] == "mqtt-trust-publisher"}
        self.assertTrue(docs["CronJob"]["spec"]["suspend"])
        self.assertEqual(docs["Role"]["rules"], [
            dict(apiGroups=[""], resources=["configmaps"], resourceNames=["mqtt-trust-public"],
                 verbs=["get", "patch"])])

    def test_publisher_requires_baseline_and_valid_tls(self):
        with patch.object(publisher, "datetime") as clock, patch.object(obs, "check_broker") as tls, \
                patch.object(obs, "public_request") as read, patch.object(publisher, "request") as request:
            clock.now.return_value = self.now
            request.return_value = {"metadata": {"resourceVersion": "1"}}
            read.return_value = 5, self.issue(90)
            with self.assertRaisesRegex(ValueError, "unverified_bootstrap"):
                publisher.publish(True)
            request.assert_called_once_with()
            read.return_value = 4, self.baseline
            self.assertEqual(publisher.publish(), "would_publish")
            request.reset_mock()
            tls.side_effect = OSError
            with self.assertRaises(OSError):
                publisher.publish(True)
            request.assert_not_called()

    def test_publisher_opt_in_changes_only_schedule_activation(self):
        def resources(name):
            data = subprocess.check_output(["kubectl", "kustomize", str(ROOT.parent / name)])
            return list(yaml.safe_load_all(data))
        base = resources("mqtt-trust-distribution")
        job, = [r for r in base if r["metadata"]["name"] == "mqtt-trust-publisher" and r["kind"] == "CronJob"]
        self.assertTrue(job["spec"]["suspend"])
        job["spec"]["suspend"] = False
        self.assertEqual(base, resources("mqtt-trust-enabled"))

    def test_private_ha_activation(self):
        root = ROOT.parent / "mqtt-trust-distribution"
        spec = spec_from_file_location("installer", root / "install-package.py")
        installer = module_from_spec(spec)
        spec.loader.exec_module(installer)
        source = (root / "home-assistant-package.yaml").read_text()
        entry = dict(domain="mqtt", entry_id="fixture", data=dict(certificate_file="/config/mqtt-trust/ca.crt"))
        for entries in ([], [entry, entry], [dict(entry, data={})]):
            with self.assertRaises(ValueError):
                installer.render(source, entries)
        action, = yaml.safe_load(installer.render(source, [entry]))["automation"]
        self.assertNotIn("initial_state", action)
        self.assertEqual(action["variables"]["mqtt_entry"], "fixture")
        self.assertEqual(action["trace"]["stored_traces"], 0)

    def test_client_defaults_are_passive(self):
        root = ROOT.parent / "mqtt-trust-distribution"
        package = yaml.safe_load((root / "home-assistant-package.yaml").read_text())
        self.assertFalse(package["automation"][0]["initial_state"])
        self.assertNotIn("--apply", (root / "vanlab-mqtt-trust.service").read_text())
        resources = yaml.safe_load((root / "kustomization.yaml").read_text())["resources"]
        self.assertNotIn("nvr-feed.yaml", resources)
        policy, feed, service, tls, route = yaml.safe_load_all((root / "nvr-feed.yaml").read_text())
        self.assertFalse(feed["spec"]["template"]["spec"]["automountServiceAccountToken"])
        self.assertEqual(policy["spec"]["podSelector"], feed["spec"]["selector"])
        source, = policy["spec"]["ingress"][0]["from"]
        self.assertEqual(source["namespaceSelector"]["matchLabels"]["kubernetes.io/metadata.name"],
                         "traefik")
        self.assertEqual(source["podSelector"]["matchLabels"]["app.kubernetes.io/name"], "traefik")
        self.assertEqual(tls["spec"]["clientAuth"], {
            "clientAuthType": "RequireAndVerifyClientCert", "secretNames": ["mqtt-feed-nvr-public"]})
        self.assertTrue(tls["spec"]["sniStrict"])
        self.assertEqual(route["spec"]["tls"]["options"]["name"], tls["metadata"]["name"])
        self.assertEqual(route["spec"]["entryPoints"], ["websecure"])
        self.assertIn("Method(`GET`) && Path(`/.well-known/vanlab/mqtt-ca.crt`)",
                      route["spec"]["routes"][0]["match"])
        self.assertEqual(service["spec"].get("type", "ClusterIP"), "ClusterIP")

    def test_rollout_and_rollback(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(client, "datetime") as clock, \
                patch.object(obs, "check_broker"):
            clock.now.return_value = self.now
            path = Path(temp) / "ca.crt"
            path.write_bytes(self.baseline)
            trust = client.Trust(path, "example.invalid", 8883)
            newer = self.issue(90)
            calls = []
            restart = lambda: calls.append(path.read_bytes())
            self.assertEqual(client.update_nvr(trust, lambda: newer, restart, None), "would_update")
            self.assertEqual(calls, [])
            health = iter([False, True])
            with self.assertRaisesRegex(ValueError, "client_health"):
                client.update_nvr(trust, lambda: newer, restart, lambda: next(health), True)
            self.assertEqual(calls, [newer, self.baseline])
            with self.assertRaisesRegex(ValueError, "rejected_revision"):
                trust.stage(newer, True)
            latest = self.issue(120)
            self.assertEqual(client.update_nvr(trust, lambda: latest, restart, lambda: True, True),
                             "confirmed")
            self.assertEqual(trust.stage(latest, True), "unchanged")
            self.assertEqual(path.read_bytes(), latest)
            self.assertFalse(trust.pending.exists())
            with self.assertRaisesRegex(ValueError, "downgrade"):
                trust.stage(self.baseline, True)

    def test_preflight_failure_and_interruption(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(client, "datetime") as clock, \
                patch.object(obs, "check_broker") as tls:
            clock.now.return_value = self.now
            path = Path(temp) / "ca.crt"
            path.write_bytes(self.baseline)
            trust = client.Trust(path, "example.invalid", 8883)
            tls.side_effect = OSError
            with self.assertRaises(OSError):
                trust.stage(self.issue(90), True)
            self.assertEqual(path.read_bytes(), self.baseline)
            tls.side_effect = None
            trust.stage(self.issue(90), True)
            with self.assertRaisesRegex(RuntimeError, "interrupted_update_restored"):
                client.update_nvr(trust, None, lambda: None, lambda: True, True)
            self.assertEqual(path.read_bytes(), self.baseline)

    def test_reject_invalid(self):
        from cryptography.exceptions import InvalidSignature
        other = ec.generate_private_key(ec.SECP256R1())
        with self.assertRaises((ValueError, InvalidSignature)):
            obs.validate(self.issue(90, signer=other), self.now)
        for bad in (self.issue(-1), self.issue(-20), self.issue(90, ca=False),
                    self.baseline * 2, b"bad", self.baseline + b"extra"):
            with self.assertRaises(ValueError):
                obs.validate(bad, self.now)
        self.key = other
        with self.assertRaisesRegex(ValueError, "unexpected_key"):
            obs.validate(self.issue(90), self.now)

    def test_revision_ownership_and_approval(self):
        ready = {"type": "Ready", "status": "True"}
        issuer = {"metadata": {"name": obs.NAME, "uid": "test"}, "spec": {"isCA": True},
                  "status": {"conditions": [ready], "revision": 4}}
        owner = {"name": obs.NAME, "uid": "test", "kind": "Certificate"}
        request = {"metadata": {"annotations": {"cert-manager.io/certificate-revision": "4"},
                                "ownerReferences": [owner]},
                   "spec": {"isCA": True, "issuerRef": {"name": "selfsigned-issuer",
                                                        "kind": "ClusterIssuer"}},
                   "status": {"certificate": base64.b64encode(self.baseline),
                              "conditions": [ready, {"type": "Approved", "status": "True"}]}}
        with patch.object(obs, "read", side_effect=[issuer, request] * 3):
            self.assertEqual(obs.public_request(), (4, self.baseline))
            owner["uid"] = "other"
            with self.assertRaisesRegex(ValueError, "ownership"):
                obs.public_request()
            owner["uid"] = "test"
            request["status"]["conditions"].pop()
            with self.assertRaisesRegex(ValueError, "approval"):
                obs.public_request()

    def test_scoped_access_and_job(self):
        rendered = subprocess.check_output(["kubectl", "kustomize", str(ROOT)])
        docs = {d["kind"]: d for d in yaml.safe_load_all(rendered)}
        self.assertEqual(set(docs), {"ServiceAccount", "Role", "RoleBinding", "ConfigMap", "CronJob"})
        role = docs["Role"]
        self.assertEqual(role["metadata"]["namespace"], "cert-manager")
        self.assertEqual(role["rules"], [
            dict(apiGroups=["cert-manager.io"], resources=["certificates"],
                 resourceNames=[obs.NAME], verbs=["get"]),
            dict(apiGroups=["cert-manager.io"], resources=["certificaterequests"], verbs=["get"])])
        job = docs["CronJob"]["spec"]
        self.assertEqual(job["concurrencyPolicy"], "Forbid")
        pod = job["jobTemplate"]["spec"]["template"]["spec"]
        self.assertTrue(pod["securityContext"]["runAsNonRoot"])
        self.assertTrue(pod["containers"][0]["securityContext"]["readOnlyRootFilesystem"])
        self.assertEqual(pod["volumes"][0]["configMap"]["name"], docs["ConfigMap"]["metadata"]["name"])
        self.assertEqual(pod["serviceAccountName"], docs["RoleBinding"]["subjects"][0]["name"])
