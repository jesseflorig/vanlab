"""Run within HA, feeding the package on stdin. Never export the entry ID."""
import json
import os
from pathlib import Path
import sys
import tempfile

import yaml

def render(source, entries):
    entry, = [item for item in entries if item["domain"] == "mqtt"]
    if entry["data"].get("certificate_file") != "/config/mqtt-trust/ca.crt":
        raise ValueError("unexpected MQTT trust path")
    config = yaml.safe_load(source)
    automation, = config["automation"]
    if automation["variables"]["mqtt_entry"] != "REPLACE_LOCALLY":
        raise ValueError("expected package template")
    automation["variables"]["mqtt_entry"] = entry["entry_id"]
    del automation["initial_state"]
    return yaml.safe_dump(config, sort_keys=False)

if __name__ == "__main__":
    root = Path("/config/mqtt-trust")
    entries = json.loads(Path("/config/.storage/core.config_entries").read_text())["data"]["entries"]
    body = render(sys.stdin.read(), entries)
    if sys.argv[1:] == ["--install"]:
        directory = root / "packages"
        directory.mkdir(mode=0o700, exist_ok=True)
        target = directory / "renewal.yaml"
        if target.exists():
            if target.read_text() != body:
                raise SystemExit("Existing package differs, review before replacement")
        else:
            with tempfile.NamedTemporaryFile(mode="w", dir=directory) as temp:
                temp.write(body)
                temp.flush()
                os.fsync(temp.fileno())
                os.link(temp.name, target)
        print("installed")
    elif not sys.argv[1:]:
        print("validated")
    else:
        raise SystemExit("unexpected arguments")
