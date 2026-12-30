"""Publish aggregate edge health only. Never persist peer or tunnel details."""
import http.client
import json
import math
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time


def tailscale():
    status = json.loads(subprocess.check_output(
        ["tailscale", "status", "--json"], timeout=5, stderr=subprocess.DEVNULL))
    return status["BackendState"] == "Running" and status["Self"]["Online"] is True


def ssh():
    with socket.create_connection(("10.1.10.10", 22), timeout=3) as conn:
        return conn.recv(255).startswith(b"SSH-")


def tunnel():
    conn = http.client.HTTPConnection("127.0.0.1", 20241, timeout=3)
    try:
        conn.request("GET", "/metrics")
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError
        for line in response:
            if line.startswith(b"cloudflared_tunnel_ha_connections "):
                count = float(line.split()[1])
                if math.isfinite(count) and count >= 0:
                    return count
        raise ValueError
    finally:
        conn.close()


def sample(expiry):
    lines = []
    for name, check in (("tailscale", tailscale), ("ssh", ssh), ("cloudflared", tunnel)):
        try:
            result = check()
        except (OSError, subprocess.SubprocessError, http.client.HTTPException,
                ValueError, KeyError, IndexError, TypeError):
            result = 0
        if name == "cloudflared":
            lines.append(f"vanlab_edge_tunnel_connections {result}")
        lines.append(f'vanlab_edge_service_up{{service="{name}"}} {int(result > 0)}')
    lines.append(f"vanlab_edge_certificate_expiry_seconds {expiry}")
    lines.append(f"vanlab_edge_sample_timestamp_seconds {int(time.time())}")
    return "\n".join(lines) + "\n"


def publish(directory, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=directory, delete=False) as tmp:
        tmp.write(data)
        os.fchmod(tmp.fileno(), 0o644)
    os.replace(tmp.name, directory / "edge.prom")


if __name__ == "__main__":
    import ssl
    import sys
    # Read the public certificate only, even when the exporter cannot be scraped.
    end = subprocess.check_output(["openssl", "x509", "-in", sys.argv[1],
                                   "-noout", "-enddate"], text=True, timeout=3)
    publish(Path("/var/lib/prometheus/edge"), sample(int(ssl.cert_time_to_seconds(
        end.strip().split("=", 1)[1]))))
