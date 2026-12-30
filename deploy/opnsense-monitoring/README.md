# OPNsense monitoring (096)

The existing [OPNsense dashboard](https://grafana.fleet1.lan/d/cdmf5fk3ip4aob/opnsense-exporter)
uses the REST exporter in the monitoring namespace. Prometheus scrapes the
exporter once per minute. A successful scrape confirms the exporter answered.
The aggregate `opnsense_up` signal can be zero when an individual API request
fails. Check the affected endpoints before concluding that the router is down.

```promql
increase(opnsense_exporter_endpoint_errors_total{job="opnsense-exporter"}[15m]) > 0
```

## Baseline on 2026-12-29

All 14 reported services were running. Packet filtering, configuration,
DNS, routing and SSH reported healthy over 24 hours. Gateway, IPsec phase 1
and OpenVPN session queries returned HTTP 403. The host diagnostics requests
also returned 403. Keep the monitoring account scoped to the intended data.

The interface statistics API reported zero dropped packets on igc0 through
igc3. The exporter reported 12 historical output errors on lagg0 and small
counts on VLANs. No input or output errors accrued over 24 hours. Compare
changes per interface to avoid counting the same event on a parent and VLAN.
The edge host's periodic receive drops are specific to that host.

```promql
increase(opnsense_interfaces_input_errors_total{job="opnsense-exporter"}[1h])
increase(opnsense_interfaces_output_errors_total{job="opnsense-exporter"}[1h])
```

## API alerts

| Alert | Condition | Severity |
| --- | --- | --- |
| OpnsenseExporterDown | Scrape failed or target absent for 3 minutes | Critical |
| OpnsenseServiceDataMissing | Exporter reachable but any of the five monitored services missing for 3 minutes | Warning |
| OpnsenseServiceDown | pf, configd, unbound, routing or openssh reports stopped for 3 minutes | Critical |
| OpnsenseInterfaceErrors | At least 10 errors in either direction on one interface in 10 minutes, sustained for 2 minutes | Warning |

The dashboard ConfigMap follows the existing exporter Argo CD application.
The alert manifests here are staged outside automatic sync. After approval,
apply `api-rules.yaml` in the Vanlab cluster, confirm all four rules evaluate
successfully and investigate any active alerts before applying `mobile.yaml`.
The dedicated route reuses the existing Home Assistant webhook and leaves
other hosts' matchers intact. Confirm a labeled synthetic service alert and
recovery with the operator. Never stop firewall services to trigger a test.

For rollback, retire the OPNsense route before the rules with removal
approval. Keep the shared webhook, exporter and other mobile routes intact.

## FreeBSD host metrics

On 2026-12-29 the four API rules evaluated successfully and Alertmanager
loaded the mobile route. The firmware installer on 26.1.6_2 required
26.1.11_10 before it would install os-node_exporter. No host scrape or
host rules should be applied until the plugin is running. Firmware changes
require their own approval and recovery plan.

1. From the repository root run `python3 playbooks/network/opnsense_monitoring.py`
   for the read-only plan. It uses Ansible inventory and the management
   machine's trusted Fleet1 CA. The API user needs firmware installation,
   firewall rule management and Services → Prometheus Exporter permissions.
2. With deployment approval and no unrelated filter changes pending, run
   the same command with `--apply`. It installs the plugin, blocks sources
   outside the cluster subnet on the exporter port and permits cluster
   scrapes on opt2. The listener uses HTTP on the cluster VLAN only.
   Verify that the management LAN cannot reach TCP 9100 on 10.1.20.1.
   Confirm the listener on the cluster side before enabling alerts.
3. Apply `host/scrape.yaml` from this directory and verify two good scrapes
   of `up{job="opnsense-node-exporter"}`. Then apply `host/dashboard.yaml`.
   Check the OPNsense / Host panels for CPU, memory, disk, uptime, load
   and per-interface throughput and drops. Temperature requires sensor
   support. FreeBSD free plus inactive memory is a proxy for headroom.
4. After verifying the metric names and root mount, apply `host/rules.yaml`.
   Verify three healthy rules. They cover two minutes without metrics,
   five minutes below 25% root disk free and ten minutes below 10% free
   plus inactive RAM while using swap. The shared OPNsense route already
   includes those alert names.

To roll back with approval, retire the host rules before the host scrape,
disable the exporter and verify the listener is closed before removing
the two dedicated rules. Preserve the API exporter and its alerts.
