"""Render the private Fleet1 RGB topic contract for Mosquitto. Pipe only to the sealer."""
import json
from pathlib import Path
import re
import subprocess
import sys


SERVICES = ("homeassistant", "nodered", "frigate-nvr")
PILOT = "feather-test"


def render(policies):
    if set(policies) - {PILOT}:
        raise ValueError("Review new deployed assets before granting broker access")
    lines = []
    for service in SERVICES:
        lines.extend([f"user {service}", "topic readwrite #", "topic read $SYS/#", ""])
    # An absent (planned or retired) pilot receives no grants.
    if PILOT not in policies:
        return "\n".join(lines)
    policy = policies[PILOT]
    if set(policy) != {"account", "read", "write_retained"} or policy["account"] != PILOT:
        raise ValueError("Unexpected pilot identity or grant type")
    command, = policy["read"]
    availability, state, discovery = policy["write_retained"]
    for topic in (command, availability, state, discovery):
        if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*(/[A-Za-z0-9_-][A-Za-z0-9_.-]*)+", topic):
            raise ValueError("Expected literal MQTT topics")
    root, module, verb = command.rsplit("/", 2)
    if (verb != "set" or root.split("/")[0] == "homeassistant"
            or availability != f"{root}/availability" or state != f"{root}/{module}/state"
            or not re.fullmatch(r"homeassistant/light/[^/]+/" + re.escape(module) + "/config", discovery)):
        raise ValueError("Inconsistent RGB profile")
    lines.extend([f"user {PILOT}", f"topic read {command}",
                  f"topic write {availability}", f"topic write {state}", f"topic write {discovery}", ""])
    return "\n".join(lines)


def inventory(path):
    raw = subprocess.check_output([sys.executable, "-B", str(Path(path) / "scripts/inventory.py")])
    return json.loads(raw)


if __name__ == "__main__":
    if sys.stdout.isatty():
        sys.exit("Use the ACL sealing playbook to avoid displaying private topics")
    sys.stdout.write(render(inventory(sys.argv[1])))
