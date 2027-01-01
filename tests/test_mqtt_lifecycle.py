"""Synthetic Fleet1 records only. No cluster, deployment keys or sibling repo required."""
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import yaml

from scripts.mqtt_acl import SERVICES, render_devices
from scripts.mqtt_lifecycle import target, transition


ROOT = Path(__file__).resolve().parents[1]
BASE = "\n".join(name + ":$fixture" for name in SERVICES)
PROFILE = {"account": "bench", "read": ["lab/a/rgb/set"],
           "write_retained": ["lab/a/availability", "lab/a/rgb/state",
                              "homeassistant/light/a/rgb/config"]}
ACL = render_devices({}).rstrip()


class Lifecycle(unittest.TestCase):
    def test_round_trip_preserves_services_and_peer(self):
        peer = json.loads(json.dumps(PROFILE).replace("bench", "peer").replace("/a/", "/b/"))
        policies = {"b": peer}
        original = BASE + "\npeer:$fixture"
        acl = render_devices(policies).rstrip()
        result = transition(policies, "a", "planned", PROFILE, "onboard", original, original, acl)
        rows = result["passwordfile"]
        self.assertTrue(rows.startswith(original + "\nbench:"))
        _, algorithm, rounds, salt, digest = rows.splitlines()[-1].split("$")
        self.assertEqual(algorithm, "7")
        self.assertEqual(base64.b64decode(digest), hashlib.pbkdf2_hmac(
            "sha512", result["login"]["mqtt_password"].encode(), base64.b64decode(salt), int(rounds)))
        policies["a"] = PROFILE
        self.assertIsNone(transition(policies, "a", "deployed", PROFILE, "onboard",
                                     rows, rows, result["topics"]))
        retired = transition(policies, "a", "deployed", PROFILE, "retire", rows, rows, result["topics"])
        self.assertEqual(retired, {"passwordfile": original, "topics": acl, "login": None})
        self.assertIsNone(transition({"b": peer}, "a", "retired", PROFILE, "retire",
                                     original, original, acl))

    def test_fail_closed(self):
        for private, live, acl in [(BASE, BASE + "\npeer:$x", ACL), (BASE, BASE, ACL + "\nuser other"),
                                   (BASE + "\npeer:$x", BASE + "\npeer:$x", ACL),
                                   (BASE + "\nnodered:$x", BASE + "\nnodered:$x", ACL)]:
            with self.assertRaises(ValueError):
                transition({}, "a", "planned", PROFILE, "onboard", private, live, acl)
        for profile in [dict(PROFILE, account="nodered"), dict(PROFILE, account="bad\nuser x")]:
            with self.assertRaises(ValueError):
                transition({}, "a", "planned", profile, "onboard", BASE, BASE, ACL)
        with self.assertRaises(ValueError):
            render_devices({"a": PROFILE, "b": dict(PROFILE, account="peer")})
        with self.assertRaises(ValueError):
            transition({}, "a", "retired", PROFILE, "onboard", BASE, BASE, ACL)

    def test_staging_playbook(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            fleet = root / "fleet"
            for folder in ("devices", "inventory", "scripts"):
                (fleet / folder).mkdir(parents=True)
            (fleet / "scripts/inventory.py").write_text("print('{}')")
            (fleet / "devices/a.yml").write_text(json.dumps({
                "device": {"id": "a"}, "mqtt": {"topic_root": "lab/a", "client_id": "a"},
                "standalone_modules": [{"id": "rgb"}]}))
            record = fleet / "inventory/a.yml"
            record.write_text("status: planned\nmqtt_account: bench\ncredential_ref: change-me\n")
            with self.assertRaises(ValueError):
                target(fleet, "a")
            record.write_text(record.read_text().replace("change-me", "fixture"))
            self.assertEqual(target(fleet, "a"), ("planned", PROFILE))
            for name in ("scripts/__init__.py", "scripts/mqtt_lifecycle.py", "scripts/mqtt_acl.py",
                         "playbooks/utilities/mqtt-lifecycle.yml"):
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(ROOT / name, root / name)
            directory = root / "manifests/home-automation/prereqs"
            directory.mkdir(parents=True)
            for name in ("sealed-secrets.yaml", "mosquitto-acl.yaml"):
                shutil.copy(ROOT / directory.relative_to(root) / name, directory / name)
            env = dict(os.environ, HOME=tmp, ANSIBLE_CONFIG=str(root / "ansible.cfg"),
                       ANSIBLE_REMOTE_TEMP=tmp + "/remote", ANSIBLE_LOCAL_TEMP=tmp + "/local",
                       PATH=tmp + os.pathsep + os.environ["PATH"])
            (root / "ansible.cfg").write_text("[defaults]\nvault_password_file = ./fixture\n")
            (root / "fixture").write_text("fixture-only")
            (root / "hosts").write_text("[servers]\nlocalhost ansible_connection=local ansible_become=false\n")

            def run(*cmd, payload=None):
                return subprocess.run(cmd, cwd=root, env=env, input=payload, text=True,
                                      capture_output=True, check=True).stdout

            run("git", "init", "-b", "107-test")
            run("git", "add", "manifests")
            run("git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                "-c", "commit.gpgsign=false", "commit", "-m", "fixture")
            run("openssl", "req", "-newkey", "rsa:2048", "-nodes", "-x509", "-days", "1",
                "-subj", "/CN=fixture", "-keyout", "key", "-out", "ca")
            private = root / "group_vars/all.yml"
            private.parent.mkdir()
            encrypted = run("ansible-vault", "encrypt", "--output", "-", "-", payload=BASE)
            private.write_text("mosquitto_password_entry: !vault |\n  " +
                               encrypted.strip().replace("\n", "\n  ") + "\nunrelated: true\n")
            for name, body in {
                "kubectl": "import base64\nvalues=" + repr({"passwordfile": BASE, "topics": ACL}) +
                           "\nprint(json.dumps({'data':{**{k:base64.b64encode(v.encode()).decode() "
                           "for k,v in values.items()},'ca.crt':open(" + repr(str(root / "ca")) + ").read()}}))",
                "kubeseal": """resource=json.load(sys.stdin)
if '--validate' in sys.argv:
    assert resource['kind']=='SealedSecret'
else:
    key,=resource['data']
    print(json.dumps({'kind':'SealedSecret','metadata':resource['metadata'],
                      'spec':{'encryptedData':{key:'A'*200}}}))"""
            }.items():
                tool = root / name
                tool.write_text("#!/usr/bin/env python3\nimport json, sys\n" + body)
                tool.chmod(0o700)
            output = run("ansible-playbook", "-i", "hosts", "playbooks/utilities/mqtt-lifecycle.yml",
                         "-e", "mqtt_action=onboard", "-e", "mqtt_asset=a", "-e", "mqtt_stage=true",
                         "-e", "fleet_inventory=" + str(fleet))
            handoff = root / ".vanlab/mqtt/a/device.vault"
            login = json.loads(run("ansible-vault", "view", str(handoff)))
            self.assertEqual(login["runtime"]["mqtt_username"], "bench")
            self.assertEqual(login["ca.crt"], (root / "ca").read_text())
            self.assertNotIn(login["runtime"]["mqtt_password"], output)
            self.assertNotIn("$fixture", private.read_text())
            self.assertIn("unrelated: true", private.read_text())
            entry = "\n".join(line.strip() for line in private.read_text().splitlines()[1:-1])
            decoded = run("ansible-vault", "decrypt", "--output", "-", "-", payload=entry)
            self.assertTrue(decoded.startswith(BASE + "\nbench:$7$"))
            for file in directory.iterdir():
                self.assertIn("A" * 200, file.read_text())
                self.assertNotIn("bench", file.read_text())
                list(yaml.safe_load_all(file.read_text()))
