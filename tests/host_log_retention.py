"""Run as root on a Linux host with logrotate. Only rotate temporary test files."""
import gzip
from pathlib import Path
import subprocess
import tempfile
import unittest


class LogRotationTest(unittest.TestCase):
    def test_size_rotation(self):
        config = (Path(__file__).resolve().parents[1] /
                  "roles/host-log-retention/files/rsyslog").read_text()
        # Replace production paths and avoid signalling the real syslog daemon.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = config.replace("/var/log/", tmp + "/").replace(
                "/usr/lib/rsyslog/rsyslog-rotate", "/bin/true")
            self.assertNotIn("/var/log/", config)
            self.assertNotIn("rsyslog-rotate", config)
            (root / "policy").write_text(config)
            cmd = ["logrotate", "--wait-for-state-lock", "-s", str(root / "state"),
                   str(root / "policy")]
            log = root / "syslog"
            log.write_bytes(b"small")
            subprocess.run(cmd, check=True)
            self.assertEqual(log.read_bytes(), b"small")
            for i in range(2):
                with log.open("wb") as stream:
                    stream.write(bytes([65 + i]))
                    stream.truncate(100 * 1024 * 1024 + 1)
                subprocess.run(cmd, check=True)
                self.assertEqual(log.stat().st_size, 0)
                with (root / "syslog.1").open("rb") as stream:
                    self.assertEqual(stream.read(1), bytes([65 + i]))
            with gzip.open(root / "syslog.2.gz") as archive:
                self.assertEqual(archive.read(1), b"A")


if __name__ == "__main__":
    unittest.main()
