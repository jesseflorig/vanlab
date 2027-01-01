import os
from pathlib import Path
import pty
import select
import signal
import subprocess
import tempfile
import time
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
PLAYS = yaml.safe_load((ROOT / "playbooks/utilities/rack-shutdown.yml").read_text())


class RackShutdownTest(unittest.TestCase):
    """Runs the real confirmation tasks, followed by a stand-in for the shutdown plays."""

    def run_playbook(self, answer=None, check=False):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "shut-down"
            book = Path(tmp) / "play.yml"
            book.write_text(yaml.safe_dump([
                {"hosts": "localhost", "gather_facts": False, "tasks": PLAYS[0]["tasks"][-2:]},
                {"hosts": "stand_in", "gather_facts": False, "tasks": [
                    {"ansible.builtin.raw": f"touch {marker}"}]},
            ]))
            command = ["ansible-playbook", "-i", "localhost,stand_in,", "-c", "local", str(book)]
            command += ["--check"] if check else []
            config = Path(tmp) / "ansible.cfg"
            config.touch()
            env = dict(os.environ, ANSIBLE_CONFIG=str(config), ANSIBLE_LOCAL_TEMP=tmp, TERM="dumb")
            if answer is None:
                result = subprocess.run(command, env=env, stdin=subprocess.DEVNULL, timeout=30,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                code, output = result.returncode, result.stdout
            else:
                # The prompt only accepts an answer from a terminal.
                pid, terminal = pty.fork()
                if pid == 0:
                    os.execvpe(command[0], command, env)
                output, next_try, deadline = b"", 0, time.monotonic() + 20
                try:
                    while time.monotonic() < deadline:
                        # Ansible discards keys typed before it is ready, so repeat until it moves on.
                        if (b"anything else to stop" in output and b"ok: [localhost]" not in output
                                and time.monotonic() >= next_try):
                            os.write(terminal, answer.encode() + b"\r")
                            next_try = time.monotonic() + 1
                        if select.select([terminal], [], [], 0.1)[0]:
                            chunk = os.read(terminal, 4096)
                            if not chunk:
                                break
                            output += chunk
                    else:
                        os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass  # The playbook finished and closed the terminal.
                code = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
                os.close(terminal)
            return code, marker.exists(), output.decode()

    def assert_stopped(self, code, shut_down, output):
        self.assertNotEqual(code, 0)
        self.assertFalse(shut_down)
        self.assertIn("Nothing was shut down", output)

    def test_only_the_exact_word_continues(self):
        code, shut_down, output = self.run_playbook("shutdown")
        self.assertEqual((code, shut_down), (0, True), output)
        for answer in ("", "yes", "Shutdown"):
            self.assert_stopped(*self.run_playbook(answer))

    def test_no_terminal_stops(self):
        self.assert_stopped(*self.run_playbook())

    def test_dry_run_does_not_ask(self):
        code, _, output = self.run_playbook(check=True)
        self.assertEqual(code, 0, output)
        self.assertNotIn("Type shutdown", output)

    def test_confirmation_ends_the_first_play(self):
        self.assertEqual(PLAYS[0]["hosts"], "localhost")
        self.assertEqual([task["name"] for task in PLAYS[0]["tasks"][-2:]],
                         ["Ask for confirmation", "Stop unless confirmed"])


if __name__ == "__main__":
    unittest.main()
