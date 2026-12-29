from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from playbooks.edge.files import edge_health as edge


class EdgeHealthTest(unittest.TestCase):
    def test_tailscale_requires_running_and_online(self):
        with patch.object(subprocess, "check_output") as command:
            for state, online, expected in [("Running", "true", True),
                                            ("Running", "false", False),
                                            ("Stopped", "true", False)]:
                command.return_value = ('{"BackendState":"%s","Self":{"Online":%s}}'
                                        % (state, online))
                self.assertEqual(edge.tailscale(), expected)

    def test_tunnel_connections(self):
        with patch.object(edge.http.client, "HTTPConnection") as client:
            response = client.return_value.getresponse.return_value
            response.status = 200
            response.__iter__.return_value = [b"# HELP other", b"cloudflared_tunnel_ha_connections 4"]
            self.assertEqual(edge.tunnel(), 4)
            response.__iter__.return_value = [b"cloudflared_tunnel_ha_connections NaN"]
            with self.assertRaises(ValueError):
                edge.tunnel()
            response.status = 503
            with self.assertRaises(ValueError):
                edge.tunnel()

    def test_partial_failure_and_recovery(self):
        with patch.object(edge, "tailscale", side_effect=ValueError("private")), \
                patch.object(edge, "ssh", return_value=True), \
                patch.object(edge, "tunnel", side_effect=[TimeoutError(), 3]):
            data = edge.sample(999)
            self.assertNotIn("private", data)
            self.assertIn('service="tailscale"} 0', data)
            self.assertIn('service="ssh"} 1', data)
            self.assertIn('service="cloudflared"} 0', data)
            with tempfile.TemporaryDirectory() as tmp:
                directory = Path(tmp)
                edge.publish(directory, data)
                edge.publish(directory, edge.sample(999))
                file, = directory.iterdir()
                self.assertEqual(file.name, "edge.prom")
                self.assertIn('service="cloudflared"} 1', file.read_text())
                self.assertIn("tunnel_connections 3", file.read_text())

    def test_ssh_requires_banner(self):
        with patch.object(edge.socket, "create_connection") as connect:
            conn = connect.return_value.__enter__.return_value
            conn.recv.side_effect = [b"SSH-2.0-OpenSSH", b"HTTP/1.1"]
            self.assertTrue(edge.ssh())
            self.assertFalse(edge.ssh())
