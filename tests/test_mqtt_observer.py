import base64
from datetime import timedelta
import hashlib
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import hashes
import yaml

ROOT = Path(__file__).resolve().parents[1] / "deploy/mqtt-trust-observer"
spec = spec_from_file_location("observe", ROOT / "observe.py")
obs = module_from_spec(spec)
spec.loader.exec_module(obs)


class ObserverTests(unittest.TestCase):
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
