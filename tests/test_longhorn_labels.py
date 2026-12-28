from pathlib import Path
import unittest


class LonghornLabels(unittest.TestCase):
    def test_each_label_command_sets_source_and_tier_together(self):
        path = Path(__file__).resolve().parents[1] / "playbooks/utilities/label-pvcs.yml"
        commands = path.read_text().split("kubectl label pvc ")[1:]
        self.assertEqual(len(commands), 8)
        for block in commands:
            command = block.split("\n      register:", 1)[0].split("\n      loop:", 1)[0]
            with self.subTest(target=command.splitlines()[0]):
                self.assertIn("recurring-job.longhorn.io/source=enabled", command.split())
                self.assertRegex(command, r"recurring-job-group\.longhorn\.io/tier-[ab]=enabled\s")
