import unittest

from scripts.mqtt_retained import summarize


class RetainedAuditTest(unittest.TestCase):
    def test_exact_ownership_and_counts_only(self):
        policies = {"sample": {"read": ["private/a/set"],
                               "write_retained": ["private/a/state", "private/a/availability",
                                                  "homeassistant/light/a/config"]}}
        topics = {"private/a/state", "homeassistant/light/a/config", "private/a/set",
                  "frigate/cam/recordings/set", "frigate/restart", "frigate/cam/ptz",
                  "frigate/onConnect", "frigate/cam/recordings/state",
                  "homeassistant/status", "homeassistant/light/other/config",
                  "test/demo", "nodered/flow", "frigate-other/private"}
        self.assertEqual(summarize(topics, policies), {
            "total": 13, "missing_fleet": 1, "fleet_retained": 2,
            "retained_commands": 5, "frigate": 1, "ha_status": 1,
            "other_discovery": 1, "test": 1, "nodered": 1, "unclassified": 1})

    def test_empty_inventory_does_not_claim_unrelated_state(self):
        self.assertEqual(summarize({"old/a/state"}, {}),
                         {"total": 1, "missing_fleet": 0, "unclassified": 1})
