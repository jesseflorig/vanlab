# K3s mobile notifications

The two mobile files are opt-in fixtures. The monitoring role applies the memory and root disk rules. The operator scopes AlertmanagerConfig routes to their namespace, so alerts carry the monitoring namespace label.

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
