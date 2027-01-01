from copy import deepcopy
from pathlib import Path
import unittest

import yaml

from scripts.mqtt_acl import PILOT, render


ROOT = Path(__file__).resolve().parents[1]
MANIFESTS = ROOT / "manifests/home-automation/prereqs"
PROFILE = {
    PILOT: {
        "account": PILOT,
        "read": ["fixture/light/rgb/set"],
        "write_retained": ["fixture/light/availability", "fixture/light/rgb/state",
                           "homeassistant/light/example/rgb/config"],
    }
}


class TopicAclTest(unittest.TestCase):
    def test_exact_direction_and_service_compatibility(self):
        sections = render(PROFILE).strip().split("\n\n")
        self.assertEqual(len(sections), 4)
        for service, section in zip(("homeassistant", "nodered"), sections):
            self.assertEqual(section.splitlines(), [
                "user " + service, "topic readwrite #", "topic read $SYS/#"])
        controls = ("enabled recordings snapshots detect audio motion improve_contrast "
                    "ptz_autotracker motion_threshold motion_contour_area birdseye birdseye_mode "
                    "review_alerts review_detections object_descriptions review_descriptions").split()
        self.assertEqual(sections[2].splitlines(), [
            "user frigate-nvr", "topic write frigate/#", "topic read frigate/onConnect",
            "topic read frigate/restart", "topic read frigate/notifications/set",
            "topic read frigate/+/ptz", *(f"topic read frigate/+/{key}/set" for key in controls)])
        self.assertEqual(sections[-1].splitlines(), [
            "user feather-test", "topic read fixture/light/rgb/set",
            "topic write fixture/light/availability", "topic write fixture/light/rgb/state",
            "topic write homeassistant/light/example/rgb/config"])
        self.assertNotIn("user feather-test", render({}))

    def test_reject_grant_expansion(self):
        for namespace in ("frigate", "homeassistant", "test", "nodered"):
            collision = deepcopy(PROFILE)
            for field in ("read", "write_retained"):
                collision[PILOT][field] = [t.replace("fixture/light/", namespace + "/light/")
                                           for t in collision[PILOT][field]]
            with self.assertRaises(ValueError):
                render(collision)
        for topic in ["#", "fixture/+/rgb/set", "fixture/light/rgb/set\ntopic readwrite #",
                      "fixture/peer/rgb/set", "fixture/light/rgb/state", "$SYS/test/rgb/set"]:
            with self.subTest(topic=topic), self.assertRaises(ValueError):
                profile = deepcopy(PROFILE)
                profile[PILOT]["read"] = [topic]
                render(profile)
        for override in [{"account": "homeassistant"}, {"write": ["#"]},
                         {"write_retained": PROFILE[PILOT]["write_retained"] + ["test/extra"]}]:
            with self.assertRaises(ValueError):
                render({PILOT: {**PROFILE[PILOT], **override}})
        with self.assertRaises(ValueError):
            render({**PROFILE, "new-device": PROFILE[PILOT]})

    def test_required_read_only_acl_mount_and_wave(self):
        objects = list(yaml.safe_load_all((MANIFESTS / "mosquitto.yaml").read_text()))
        config, = [o for o in objects if o["kind"] == "ConfigMap"]
        deploy, = [o for o in objects if o["kind"] == "Deployment"]
        pod = deploy["spec"]["template"]["spec"]
        volume, = [v for v in pod["volumes"] if v["name"] == "acl"]
        mount, = [v for v in pod["containers"][0]["volumeMounts"] if v["name"] == "acl"]
        self.assertTrue(mount["readOnly"])
        self.assertFalse(volume["secret"].get("optional", False))
        file, = volume["secret"]["items"]
        conf = config["data"]["mosquitto.conf"].splitlines()
        self.assertIn("acl_file " + mount["mountPath"] + "/" + file["path"], conf)
        self.assertIn("allow_anonymous false", conf)
        self.assertIn("password_file /mosquitto/passwd/passwordfile", conf)
        sealed = yaml.safe_load((MANIFESTS / "mosquitto-acl.yaml").read_text())
        self.assertEqual(sealed["kind"], "SealedSecret")
        self.assertEqual(sealed["metadata"]["name"], volume["secret"]["secretName"])
        self.assertEqual(sealed["metadata"]["namespace"], deploy["metadata"]["namespace"])
        self.assertEqual(list(sealed["spec"]["encryptedData"]), [file["key"]])
        self.assertNotIn("data", sealed["spec"]["template"])
        wave = "argocd.argoproj.io/sync-wave"
        self.assertLess(int(sealed["metadata"]["annotations"][wave]),
                        int(deploy["metadata"]["annotations"][wave]))
