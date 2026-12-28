"""NVR timer entry point. With no arguments, perform validation only."""
import http.client
import json
from pathlib import Path
import ssl
import subprocess
import sys
import time
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from client import Trust, update_nvr
from observe import require

HOST = "mqtt.fleet1.lan"
ACTIVE = Path("/var/lib/frigate/config/certs/ca.crt")


def fetch():
    context = ssl.create_default_context(cafile="/etc/vanlab-mqtt/fleet1-lan.crt")
    context.load_cert_chain("/etc/vanlab-mqtt/feed.crt", "/etc/vanlab-mqtt/feed.key")
    conn = http.client.HTTPSConnection(HOST, 30443, context=context, timeout=8)
    try:
        conn.request("GET", "/.well-known/vanlab/mqtt-ca.crt")
        response = conn.getresponse()
        require(response.status == 200, "download")
        pem = response.read(16385)
        require(len(pem) <= 16384, "oversized")
        return pem
    finally:
        conn.close()


def command(*args, timeout=8):
    return subprocess.check_output(args, timeout=timeout, text=True,
                                   stderr=subprocess.DEVNULL).strip()


def restart():
    command("systemctl", "restart", "frigate.service", timeout=150)


def ready():
    try:
        with urlopen("http://127.0.0.1:5000/api/stats", timeout=3) as response:
            stats = json.load(response)
        cameras = stats["cameras"]
        if len(cameras) != 4 or not all(c["camera_fps"] > 0 and c["process_fps"] > 0
                                        for c in cameras.values()):
            return False
        if not 0 <= time.time() - stats["service"]["last_updated"] < 120:
            return False
        pid = command("docker", "inspect", "--format", "{{.State.Pid}}", "frigate")
        if not pid.isdigit() or int(pid) <= 1:
            return False
        with urlopen("http://127.0.0.1:5000/api/logs/frigate?start=-100", timeout=3) as response:
            logs = json.load(response)["lines"]
        if any("too many unprocessed recording segments" in line.lower() for line in logs):
            return False
        sockets = command("nsenter", "-t", pid, "-n", "ss", "-Htn", "state", "established")
        return any(line.split()[-1].endswith(":30883") for line in sockets.splitlines() if line)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return False


def healthy():
    deadline = time.monotonic() + 150
    while time.monotonic() < deadline:
        if ready():
            time.sleep(10)
            if ready():
                return True
        time.sleep(5)
    return False


def main(apply):
    trust = Trust(ACTIVE, HOST, 30883)
    if apply and not trust.pending.exists():
        require(command("stat", "-f", "-c", "%T", "/mnt/frigate-clips") in ("nfs", "nfs4"),
                "clips_mount")
        require(ready(), "initial_health")
    return update_nvr(trust, fetch, restart, healthy, apply)


if __name__ == "__main__":
    try:
        print(main(sys.argv[1:] == ["--apply"]))
    except Exception as error:
        print("NVR trust check failed", type(error).__name__)
        sys.exit(1)
