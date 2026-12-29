from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = spec_from_file_location("health", Path(__file__).resolve().parents[1] /
                               "roles/nvr/files/recording_health.py")
health = module_from_spec(spec)
spec.loader.exec_module(health)


class NvrHealthTest(unittest.TestCase):
    def test_motion_and_processing_are_separate(self):
        stats = {"service": {"last_updated": 1990}, "cameras": {
            "one": {"camera_fps": 5, "process_fps": 5},
            "two": {"camera_fps": 5, "process_fps": 0}}}
        responses = [stats, [{"end_time": 1900}], [{"end_time": 800}],
                     {"lines": ["Too many unprocessed recording segments", "ok"]}]
        with patch.object(health, "read", side_effect=responses):
            self.assertEqual(health.sample(2000), dict(
                sample_timestamp_seconds=2000, cameras_processing=1,
                cameras_recording_15m=1, unprocessed_warnings=1))

    def test_stale_stats_are_rejected(self):
        with patch.object(health, "read", return_value={
                "cameras": {"one": {}}, "service": {"last_updated": 100}}):
            with self.assertRaises(ValueError):
                health.sample(400)

    def test_failed_read_replaces_old_success_without_error_details(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "test.prom"
            output.write_text("stale")
            with patch.object(health, "OUTPUT", output), \
                    patch.object(health, "sample", side_effect=TimeoutError), \
                    patch.object(health.ssl, "create_default_context", side_effect=OSError):
                health.collect()
            self.assertEqual(output.read_text(), "vanlab_nvr_sample_timestamp_seconds 0\n"
                             "vanlab_nvr_mqtt_ca_expiry_seconds 0\n")
