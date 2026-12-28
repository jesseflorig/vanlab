"""Export selected loopback etcd metrics to node_exporter's textfile collector."""
from http.client import HTTPConnection, HTTPException
import json
from pathlib import Path
import time

DIRECTORY = Path("/run/vanlab-etcd")
GAUGES = {
    "etcd_server_has_leader", "etcd_server_is_leader", "etcd_server_quota_backend_bytes",
    "etcd_server_proposals_pending", "etcd_server_proposals_applied_total",
    "etcd_server_proposals_committed_total", "etcd_mvcc_db_total_size_in_bytes",
}
COUNTERS = {
    "etcd_server_leader_changes_seen_total", "etcd_server_heartbeat_send_failures_total",
    "etcd_server_proposals_failed_total", "etcd_network_peer_sent_failures_total",
}
HISTOGRAMS = {"etcd_disk_wal_fsync_duration_seconds", "etcd_disk_backend_commit_duration_seconds"}


def request(path):
    conn = HTTPConnection("127.0.0.1", 2381, timeout=3)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        if response.status != 200:
            raise OSError("etcd endpoint unavailable")
        return response.read().decode()
    finally:
        conn.close()


def metrics(text):
    lines = []
    for line in text.splitlines():
        if line.startswith("# TYPE "):
            name, kind = line[7:].split()
            if name in GAUGES | COUNTERS | HISTOGRAMS:
                lines.append(f"# TYPE vanlab_{name} {kind}")
        elif line.startswith("etcd_"):
            name = line.split("{", 1)[0].split()[0]
            if (name in GAUGES or name in COUNTERS or
                    any(name in (h + "_bucket", h + "_sum", h + "_count") for h in HISTOGRAMS)):
                lines.append("vanlab_" + line)
    if not any(s.startswith("vanlab_etcd_server_has_leader ") for s in lines):
        raise ValueError("missing leader metric")
    return lines


def collect():
    try:
        lines = metrics(request("/metrics"))
    except (OSError, ValueError, HTTPException):
        lines = []
    try:
        healthy = json.loads(request("/health")).get("health") in ("true", True)
    except (OSError, ValueError, HTTPException):
        healthy = False
    lines.append(f"vanlab_etcd_health {int(healthy and bool(lines))}")
    lines.append(f"vanlab_etcd_sample_timestamp_seconds {int(time.time())}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    while True:
        tmp = DIRECTORY / "member.tmp"
        tmp.write_text(collect())
        tmp.replace(DIRECTORY / "member.prom")
        time.sleep(15)
