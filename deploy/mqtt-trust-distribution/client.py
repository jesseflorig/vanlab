"""Transactional CA installation for the two MQTT clients."""
from datetime import datetime, timezone
from hashlib import sha256
import os
from pathlib import Path
import tempfile
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import observe


def replace(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
            tmp.chmod(0o644)
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


class Trust:
    def __init__(self, path, host, port):
        self.path = path
        self.host = host
        self.port = port
        self.previous = path.with_suffix(".previous")
        self.pending = path.with_suffix(".pending")
        self.rejected = path.with_suffix(".rejected")

    def stage(self, pem, apply=False):
        observe.require(not self.pending.exists(), "unfinished_change")
        now = datetime.now(timezone.utc)
        old = self.path.read_bytes()
        if len(observe.x509.load_pem_x509_certificates(pem)) > 1:
            first, _ = observe.bridge_parts(pem, now)
            observe.require(old == pem or old.strip() == first.strip(), "unexpected_predecessor")
        else:
            _, expiry = observe.validate(pem, now)
            previous = observe.x509.load_pem_x509_certificates(old)
            if len(previous) > 1:
                _, second = observe.bridge_parts(old, now)
                observe.require(pem == second, "unexpected_final_certificate")
            elif old.strip() != pem.strip():
                observe.require(expiry > observe.validity(previous[0])[1], "downgrade")
        observe.check_broker(pem, self.host, self.port)
        if old.strip() == pem.strip():
            return "unchanged"
        digest = sha256(pem.strip()).hexdigest().encode()
        observe.require(not self.rejected.exists() or self.rejected.read_bytes() != digest,
                        "rejected_revision")
        if not apply:
            return "would_update"
        replace(self.previous, old)
        replace(self.pending, digest)
        replace(self.path, pem)
        return "staged"

    def rollback(self):
        if not self.pending.exists():
            return "unchanged"
        replace(self.rejected, self.pending.read_bytes())
        replace(self.path, self.previous.read_bytes())
        self.pending.unlink()
        return "restored"

    def confirm(self):
        installed = self.path.read_bytes()
        observe.require(sha256(installed.strip()).hexdigest().encode() ==
                        self.pending.read_bytes(), "changed_during_check")
        observe.check_broker(installed, self.host, self.port)
        self.pending.unlink()
        return "confirmed"


def update_nvr(trust, fetch, restart, healthy, apply=False):
    if trust.pending.exists():
        observe.require(apply, "interrupted_update")
        trust.rollback()
        restart()
        observe.require(healthy(), "rollback_health")
        raise RuntimeError("interrupted_update_restored")
    status = trust.stage(fetch(), apply)
    if status != "staged":
        return status
    try:
        restart()
        observe.require(healthy(), "client_health")
        return trust.confirm()
    except Exception:
        trust.rollback()
        restart()
        observe.require(healthy(), "rollback_health")
        raise


def mqtt_connected():
    for filename in ("/proc/net/tcp", "/proc/net/tcp6"):
        if not Path(filename).exists():
            continue
        for row in Path(filename).read_text().splitlines()[1:]:
            fields = row.split()
            if fields[2].endswith(":22B3") and fields[3] == "01":
                return True
    return False


if __name__ == "__main__":
    # Fixed commands invoked by the Home Assistant package. No credentials.
    trust = Trust(Path("/config/mqtt-trust/ca.crt"), observe.BROKER, 8883)
    try:
        action, = sys.argv[1:]
        if action in ("check", "stage"):
            result = trust.stage(Path("/certs/mqtt-public/ca.crt").read_bytes(), action == "stage")
        elif action == "confirm":
            observe.require(mqtt_connected(), "mqtt_disconnected")
            result = trust.confirm()
        elif action == "rollback":
            result = trust.rollback()
        else:
            raise ValueError("unknown_action")
        print(result)
    except Exception as error:
        print("failed", type(error).__name__)
        sys.exit(1)
