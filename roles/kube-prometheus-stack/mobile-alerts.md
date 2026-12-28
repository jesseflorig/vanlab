# K3s mobile notifications

The two mobile files are opt-in fixtures. The monitoring role applies the memory, root disk and three-voter etcd rules. The operator scopes AlertmanagerConfig routes to their namespace, so alerts carry the monitoring namespace label.

1. Connect the Companion app and verify the intended notify.mobile_app service in Home Assistant.
2. Generate a random webhook ID in memory. Substitute it and the selected service in files/k3s-mobile-automation.yaml. Install the automation through the authenticated Home Assistant API. Keep local-only POST enabled and verify the cluster source is local.
3. Store the matching internal Home Assistant webhook URL in the url key of the vanlab-k3s-webhook Secret in monitoring. Never commit the URL or print the rendered automation.
4. Apply files/k3s-memory.yaml, files/root-disk.yaml and files/k3s-mobile-route.yaml. Verify the generated receiver and both routes. Keep the existing default receiver for unmatched alerts.
5. Send a short-lived VanlabMobileTest with namespace monitoring, severity critical, and a clearly marked test summary. Confirm receipt and recovery on the phone. Check webhook success and failure counters separately. HTTP acceptance alone does not prove push delivery.
6. To disable only this route, remove the vanlab-k3s-mobile AlertmanagerConfig after approval. Leave memory and disk detection enabled.

## Root disk notifications

Only the root mount is included. The percentage uses bytes available to unprivileged users divided by total filesystem size. Check one series per node with `vanlab:root_disk_available:percent`. The summary uses the hostname when available and falls back to the exporter instance.

| Rule | Free space | Hold | Notification |
|---|---|---|---|
| VanlabRootDiskLow | Below 25% | 5 minutes | Warning group, 2 minute initial wait |
| VanlabRootDiskCritical | Below 15% | 1 minute | Critical route, no initial wait |

Critical alerts suppress the warning for the same instance. Critical recovery only means the critical threshold cleared. A warning can continue until free space reaches 25%. Recovery messages show the last breaching value. Check live free space before taking action.

Run `tests/root-disk.test.yml` with promtool against the rule spec. Verify both names in the active mobile matcher and check that the inhibition rule matches on instance. Use synthetic alerts for delivery checks and never fill a host disk to trigger a test.

## Embedded etcd

The three-voter Vanlab cluster uses the existing node exporter. Each control-plane
host reads the loopback health and metrics endpoints on port 2381 every 15 seconds.
Only selected metrics are written atomically under /run/vanlab-etcd. The collector
uses a dynamic user, no database credentials and no new listening socket.
Workers need the empty directory because the DaemonSet runs on all nodes.

1. Run `ansible-playbook playbooks/cluster/etcd-monitoring.yml` before deploying
   the monitoring stack. Check each server with `systemctl status vanlab-etcd-metrics`.
2. Deploy the monitoring role with its pinned Helm values. Check for six
   `node_textfile_scrape_error` series at zero, three fresh `vanlab_etcd_health`
   samples at one and exactly one `vanlab_etcd_server_is_leader` at one.
   The etcd rules assume three voters. Review thresholds and inventory before
   adding or removing voters.
3. Apply the opt-in mobile route after configuring the Home Assistant receiver.
   Verify `vanlab:etcd_healthy_members` is three and the nine alert rules are healthy.
   Test with synthetic data only. Never interrupt a voter to test alert delivery.

A member counts when its local health endpoint succeeds, it sees a leader and
the sample is less than 90 seconds old. Two healthy reports for two minutes
trigger a warning. Fewer than two for one minute trigger a critical quorum-risk
alert. Missing data also triggers this check. Confirm local health and collector
freshness before concluding that quorum was lost.

The remaining warnings cover leader changes, peer send or heartbeat failures,
failed or pending proposals, database usage over 80% of quota, and sustained
five-minute p99 WAL sync or backend commit latency above 10 or 25 ms respectively.
See [the rules](files/etcd.yaml) for hold times. Check disk contention, memory
pressure and peer connectivity before any restart.

Prometheus, Alertmanager and Home Assistant depend on the cluster. A separate
edge host could monitor API readiness and the monitoring heartbeat. It needs
an independent delivery channel. TCP reachability alone cannot confirm quorum.
