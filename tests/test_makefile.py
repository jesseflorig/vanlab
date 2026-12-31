from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


class MakefileTest(unittest.TestCase):
    def test_bare_make_only_lists_commands(self):
        # -n prints commands without running them, so a regression cannot reach the rack.
        steps = subprocess.check_output(["make", "-n"], cwd=ROOT, text=True).splitlines()
        self.assertTrue(steps)
        for step in steps:
            self.assertTrue(step.startswith('echo "make '), step)


if __name__ == "__main__":
    unittest.main()
