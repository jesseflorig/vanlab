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
