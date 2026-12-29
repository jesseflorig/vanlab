"""Exercise the enrollment command with ephemeral identities and local sockets."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import socket
import ssl
import subprocess
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
OPENSSL = Path("/opt/homebrew/opt/openssl/bin/openssl")


def issue(directory, server=False, hostname="mqtt.fleet1.lan"):
    tasks = yaml.safe_load((ROOT / "playbooks/nvr/mqtt-trust.yml").read_text())[0]["tasks"]
    command, = [task["ansible.builtin.command"]["argv"] for task in tasks
                if task["name"].startswith("Generate a dedicated")]
    argv = [v.replace("/etc/vanlab-mqtt/", "") for v in command]
    if OPENSSL.exists():
        argv[0] = str(OPENSSL)
    if server:
        argv[argv.index("extendedKeyUsage=clientAuth")] = "extendedKeyUsage=serverAuth"
        argv.extend(["-addext", "subjectAltName=DNS:" + hostname])
    directory.mkdir()
    subprocess.run(argv, cwd=directory, check=True, capture_output=True)
    return directory / "feed.crt", directory / "feed.key"


def accepted(server, client, hostname="mqtt.fleet1.lan"):
    left, right = socket.socketpair()
    left.settimeout(3)
    right.settimeout(3)

    def serve():
        try:
            with server.wrap_socket(left, server_side=True) as tls:
                tls.sendall(b"ok")
            return True
        except ssl.SSLError:
            return False

    with left, right, ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(serve)
        try:
            with client.wrap_socket(right, server_hostname=hostname) as tls:
                data = tls.recv(2)
        except (ssl.SSLError, ConnectionResetError):
            data = b""
        return result.result() and data == b"ok"


class NvrFeedTest(unittest.TestCase):
    def test_only_pinned_identity_connects(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            crt, key = issue(root / "nvr")
            self.assertEqual(key.stat().st_mode & 0o777, 0o600)
            server_crt, server_key = issue(root / "server", server=True)
            server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            server.load_cert_chain(server_crt, server_key)
            server.verify_mode = ssl.CERT_REQUIRED
            server.load_verify_locations(cafile=crt)
            client = ssl.create_default_context(cafile=server_crt)
            self.assertFalse(accepted(server, client))
            client.load_cert_chain(*issue(root / "wrong"))
            self.assertFalse(accepted(server, client))
            client.load_cert_chain(crt, key)
            self.assertTrue(accepted(server, client))
