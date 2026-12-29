"""Report aggregate Frigate health without publishing footage or camera names."""
import json
import os
from pathlib import Path
import ssl
import time
from urllib.parse import quote
from urllib.request import build_opener, ProxyHandler

OUTPUT = Path("/var/lib/prometheus/node-exporter/vanlab_nvr.prom")
HTTP = build_opener(ProxyHandler({}))


def read(endpoint):
    with HTTP.open("http://127.0.0.1:5000/api/" + endpoint, timeout=3) as response:
        return json.loads(response.read(1_000_000))


def sample(now):
    stats = read("stats")
    cameras = stats["cameras"]
    if not cameras or not 0 <= now - stats["service"]["last_updated"] < 180:
        raise ValueError("Unavailable camera statistics")
    frames = recent = 0
    for name, camera in cameras.items():
        frames += camera["camera_fps"] > 0 and camera["process_fps"] > 0
        rows = read(f"{quote(name, safe='')}/recordings?after={now-900}&before={now}")
        recent += any(now - 900 <= row["end_time"] <= now + 10 for row in rows)
    logs = read("logs/frigate?start=-100")["lines"]
    drops = sum("too many unprocessed recording segments" in line.lower() for line in logs)
    return {"sample_timestamp_seconds": now, "cameras_processing": frames,
            "cameras_recording_15m": recent, "unprocessed_warnings": drops}


def collect():
    try:
        metrics = sample(int(time.time()))
    except (ValueError, KeyError, TypeError, OSError):
        metrics = {"sample_timestamp_seconds": 0}
    try:
        context = ssl.create_default_context(cafile="/var/lib/frigate/config/certs/ca.crt")
        metrics["mqtt_ca_expiry_seconds"] = max(
            ssl.cert_time_to_seconds(cert["notAfter"]) for cert in context.get_ca_certs()
        )
    except (ValueError, OSError, KeyError):
        metrics["mqtt_ca_expiry_seconds"] = 0
    tmp = OUTPUT.with_suffix(".tmp")
    tmp.write_text("".join(f"vanlab_nvr_{key} {value}\n" for key, value in metrics.items()))
    os.replace(tmp, OUTPUT)


if __name__ == "__main__":
    collect()
