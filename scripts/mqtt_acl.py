"""Render the private Fleet1 RGB topic contract for Mosquitto. Pipe only to the sealer."""
import json
from pathlib import Path
import re
import subprocess
import sys


SERVICES = ("homeassistant", "nodered", "frigate-nvr")
RESERVED_ROOTS = {"homeassistant", "frigate", "nodered", "test"}
PILOT = "feather-test"
FRIGATE_CONTROLS = (
    "enabled", "recordings", "snapshots", "detect", "audio", "motion",
    "improve_contrast", "ptz_autotracker", "motion_threshold", "motion_contour_area",
    "birdseye", "birdseye_mode", "review_alerts", "review_detections",
    "object_descriptions", "review_descriptions",
)


def render(policies):
    if set(policies) - {PILOT}:
        raise ValueError("Review new deployed assets before granting broker access")
    return render_devices(policies)


def render_devices(policies):
    lines = []
    for service in SERVICES:
        if service == "frigate-nvr":
            # Frigate subscribes to frigate/#. Mosquitto filters delivery per topic.
            lines.extend(["user frigate-nvr", "topic write frigate/#",
                          "topic read frigate/onConnect", "topic read frigate/restart",
                          "topic read frigate/notifications/set", "topic read frigate/+/ptz",
                          *(f"topic read frigate/+/{key}/set" for key in FRIGATE_CONTROLS), ""])
            continue
        lines.extend([f"user {service}", "topic readwrite #", "topic read $SYS/#", ""])
    seen = set(SERVICES)
    topics = set()
    for asset, policy in sorted(policies.items()):
        account = policy["account"]
        if (not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", account)
                or account in seen or (asset == PILOT) != (account == PILOT)):
            raise ValueError("Unexpected or duplicate account")
        seen.add(account)
        grants = rgb_topics(policy)
        if topics.intersection(grants):
            raise ValueError("Shared device topic")
        topics.update(grants)
        lines.extend([f"user {account}", f"topic read {grants[0]}",
                      *(f"topic write {topic}" for topic in grants[1:]), ""])
    return "\n".join(lines)


def rgb_topics(policy):
    if set(policy) != {"account", "read", "write_retained"}:
        raise ValueError("Unexpected grant type")
    command, = policy["read"]
    availability, state, discovery = policy["write_retained"]
    for topic in (command, availability, state, discovery):
        if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*(/[A-Za-z0-9_-][A-Za-z0-9_.-]*)+", topic):
            raise ValueError("Expected literal MQTT topics")
    root, module, verb = command.rsplit("/", 2)
    if (verb != "set" or root.split("/")[0] in RESERVED_ROOTS
            or availability != f"{root}/availability" or state != f"{root}/{module}/state"
            or not re.fullmatch(r"homeassistant/light/[^/]+/" + re.escape(module) + "/config", discovery)):
        raise ValueError("Inconsistent RGB profile")
    return command, availability, state, discovery


def inventory(path):
    raw = subprocess.check_output([sys.executable, "-B", str(Path(path) / "scripts/inventory.py")])
    return json.loads(raw)


if __name__ == "__main__":
    if sys.stdout.isatty():
        sys.exit("Use the ACL sealing playbook to avoid displaying private topics")
    policies = inventory(sys.argv[1])
    accounts = [row.split(":", 1)[0] for row in sys.stdin.read().splitlines()]
    if sorted(accounts) != sorted([*SERVICES, *(p["account"] for p in policies.values())]):
        sys.exit("Account mismatch. Use the MQTT lifecycle playbook.")
    sys.stdout.write(render(policies))
