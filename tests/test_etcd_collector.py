from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest
from unittest.mock import patch

spec = spec_from_file_location("collector", Path(__file__).resolve().parents[1] /
                               "roles/etcd-monitoring/files/collect.py")
collector = module_from_spec(spec)
spec.loader.exec_module(collector)
SAMPLE = """# TYPE etcd_server_has_leader gauge
etcd_server_has_leader 1
# TYPE etcd_disk_wal_fsync_duration_seconds histogram
etcd_disk_wal_fsync_duration_seconds_bucket{le="0.01"} 3
etcd_disk_wal_fsync_duration_seconds_count 4
etcd_disk_wal_fsync_duration_seconds_sum 0.02
etcd_server_leader_changes_seen_total 1
etcd_network_peer_sent_failures_total{To="peer"} 3
etcd_debugging_unrelated 9
process_resident_memory_bytes 1
"""


class CollectorTest(unittest.TestCase):
    def test_selected_metrics(self):
        with patch.object(collector, "request", side_effect=[SAMPLE, '{"health":"true"}']):
            output = collector.collect()
        self.assertIn("vanlab_etcd_health 1", output)
        self.assertIn("# TYPE vanlab_etcd_disk_wal_fsync_duration_seconds histogram", output)
        self.assertIn('vanlab_etcd_disk_wal_fsync_duration_seconds_bucket{le="0.01"} 3', output)
        self.assertIn('vanlab_etcd_network_peer_sent_failures_total{To="peer"} 3', output)
        self.assertNotIn("debugging", output)
        self.assertNotIn("process_resident", output)

    def test_unavailable_or_incomplete(self):
        for responses in ([TimeoutError(), TimeoutError()], ["", '{"health":true}'],
                          [SAMPLE, '{"health":"false"}'], [SAMPLE, "invalid"]):
            with patch.object(collector, "request", side_effect=responses):
                output = collector.collect()
                self.assertIn("vanlab_etcd_health 0", output)
                self.assertIn("vanlab_etcd_sample_timestamp_seconds", output)
