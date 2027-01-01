"""Read-only retained MQTT sample. Only aggregate counts may leave the HA pod."""
from collections import Counter
import json
from pathlib import Path
import time


def summarize(topics, policies):
    expected = {t for policy in policies.values() for t in policy["write_retained"]}
    commands = {t for policy in policies.values() for t in policy["read"]}
    counts = Counter()
    for topic in topics:
        root = topic.split("/", 1)[0]
        if topic in expected:
            category = "fleet_retained"
        elif topic in commands or (root == "frigate" and topic.endswith(
                ("/set", "/ptz", "/restart", "/onConnect"))):
            category = "retained_commands"
        elif topic == "homeassistant/status":
            category = "ha_status"
        elif root == "homeassistant" and topic.endswith("/config"):
            category = "other_discovery"
        elif root in ("frigate", "test", "nodered"):
            category = root
        else:
            category = "unclassified"
        counts[category] += 1
    return dict(counts, total=len(topics), missing_fleet=len(expected - topics))


def sample():
    import paho.mqtt.client as mqtt

    entries = json.loads(Path("/config/.storage/core.config_entries").read_text())["data"]["entries"]
    entry, = [e for e in entries if e["domain"] == "mqtt" and not e.get("disabled_by")]
    cfg = entry["data"]
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, clean_session=True)
    client.tls_set(ca_certs=cfg["certificate_file"])
    client.username_pw_set(cfg["username"], cfg["password"])
    topics = set()
    subscribed = False

    def connected(c, userdata, flags, reason, properties):
        if reason.is_failure or c.subscribe("#")[0] != mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError("Subscription failed")

    def ready(c, userdata, mid, reasons, properties):
        nonlocal subscribed
        subscribed = bool(reasons) and all(not r.is_failure for r in reasons)

    def received(c, userdata, message):
        if message.retain:
            topics.add(message.topic)

    client.on_connect = connected
    client.on_subscribe = ready
    client.on_message = received
    client.connect_timeout = 5
    client.connect(cfg["broker"], cfg["port"])
    try:
        end = time.monotonic() + 8
        while time.monotonic() < end:
            if client.loop(timeout=0.5) != mqtt.MQTT_ERR_SUCCESS:
                raise RuntimeError("Sample interrupted")
        if not subscribed:
            raise RuntimeError("No subscription acknowledgement")
        return topics
    finally:
        client.disconnect()
