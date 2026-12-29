"""Verify dashboard registration using only the public example inventory."""
from pathlib import Path
import unittest

import jinja2
import yaml


ROOT = Path(__file__).resolve().parents[1]


class DashboardRegistrationTest(unittest.TestCase):
    def test_application_tracks_published_site(self):
        role = ROOT / "roles/argocd-bootstrap"
        defaults = yaml.safe_load((role / "defaults/main.yml").read_text())
        inventory = yaml.safe_load((ROOT / "group_vars/example.all.yml").read_text())
        item, = [app for app in inventory["argocd_apps"] if app["name"] == "fvs-dashboard"]
        template = jinja2.Environment(undefined=jinja2.StrictUndefined).from_string(
            (role / "templates/application.yaml.j2").read_text())
        app = yaml.safe_load(template.render(item=item, **defaults))
        self.assertEqual(app["metadata"]["namespace"], "argocd")
        self.assertEqual(app["spec"]["destination"]["namespace"], "fvs-dashboard")
        self.assertEqual(app["spec"]["source"], {
            "repoURL": "https://gitea.fleet1.cloud:30443/gitadmin/fvs-dashboard.git",
            "targetRevision": "deploy", "path": ".",
        })
        policy = app["spec"]["syncPolicy"]
        self.assertTrue(policy["automated"]["selfHeal"])
        self.assertIn("CreateNamespace=true", policy["syncOptions"])
