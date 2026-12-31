# OPNsense monitoring (096)

The existing [OPNsense dashboard](https://grafana.fleet1.lan/d/cdmf5fk3ip4aob/opnsense-exporter)
uses the REST exporter in the monitoring namespace. Prometheus scrapes the
exporter once per minute. A successful scrape confirms the exporter answered.
In [exporter 0.0.14](https://github.com/AthennaMind/opnsense-exporter/blob/v0.0.14/internal/collector/collector.go#L195-L254),
`opnsense_up` comes from the system health request. It can be zero even
when other collectors work. The counter below covers individual collectors
and excludes the initial system health request. Check both signals.

```promql
increase(opnsense_exporter_endpoint_errors_total{job="opnsense-exporter"}[15m]) > 0
```

## Monitoring identity and TLS cutover (100)

Both manifests directories are watched by Argo CD.
Stage the prerequisites first in a separate approved change. Keep the
current credential available for rollback until the replacement is verified.
Do not publish the Deployment before the new Secret and CA are ready.

On December 30 the live exporter used the deployment credential and skipped
TLS verification. The API returned 200 for service search and 403 for the
four calls below. Each denial appeared 45 times in five minutes because
both Kubernetes probes also scraped metrics. The current probes use the
exporter's landing page. Prometheus still checks /metrics every minute.

| API path | Treatment |
| --- | --- |
| `core/system/status` | Require System Status for the health signal. Review the bundled dismiss action. |
| `routing/settings/searchGateway` | Grant only the search action. It includes gateway status. The pinned exporter does not call `routes/gateway/status`. |
| `ipsec/sessions/search_phase1` | Disable IPsec collection. No grant. |
| `openvpn/service/search_sessions` | Disable OpenVPN collection. No grant. |

### Account and permission checks

1. With approval, create a dedicated local API user with no administrator
   group or shell access. Review effective inherited privileges. Start with
   System Deny config write. Use the [26.1.11 ACL definitions](https://github.com/opnsense/core/blob/26.1.11/src/opnsense/mvc/app/models/OPNsense/Core/ACL/ACL.xml)
   and verify the installed version before assigning privileges.
2. Preserve the existing dashboard and alert inputs. Use the service search ACL below,
   Diagnostics Netstat, ARP Table, Firewall statistics and Reporting Traffic
   against the [pinned collector list](https://github.com/AthennaMind/opnsense-exporter/tree/v0.0.14).
   Add only reviewed privileges needed by enabled collectors. Check service
   controls and settings actions separately. Denying config writes alone
   does not establish that operational actions are blocked.
3. Leave System Gateways unassigned. It covers the entire routing settings
   API. Use the exact exporter reads below instead. Never test
   destructive calls on the live router. Keep plugin configuration, firewall
   administration and firmware installation out of the monitoring role.
   The separate 403 on `nodeexporter/general/get` concerns provisioning only.
4. Generate a new API pair for the dedicated user. Store it encrypted in
   the private inventory as `opnsense_monitoring_api_key` and
   `opnsense_monitoring_api_secret`. Do not reuse another key or share a
   user with deployment automation. Verify the read calls with TLS enabled
   before staging anything. Never log response data or credentials.

### Service search and exporter ACLs

Exporter 0.0.14 uses only `api/core/service/search` for service status.
The built-in Status Services privilege also covers service controls.
Keep System Deny config write and leave Status Services unassigned.

1. Back up the firewall configuration. From this directory install
   `Vanlab/Monitoring/ACL/ACL.xml` and `Vanlab/Exporter/ACL/ACL.xml` under
   `/usr/local/opnsense/mvc/app/models/`, preserving their relative paths.
   Use root-owned directories (0755) and file (0644). Stop on a conflicting
   file. Both modules are outside the configuration backup.
2. Allow up to one hour for ACL cache expiry on 26.1.11. Assign only
   the additional privileges **Vanlab: Service status only** and
   **Vanlab: Exporter reads** to the pilot. The latter permits interface
   traffic, gateway search, firmware status, cron search, Unbound stats
   and WireGuard status. Cron results can include command arguments.
   Do not log response bodies.
3. Verify the pilot gets HTTP 200 and the expected service rows. Use the
   firewall's ACL evaluator to check start, stop and restart are denied
   without invoking those endpoints. Recheck after upgrades or restores.
4. To roll back, revoke the custom privileges and verify search returns 403.
   Leave the modules unassigned until removal is approved.

### Recovery after a firewall upgrade or restore

On 26.1.11_10 both installed hashes matched Git and a fresh scan without
the cache loaded one service action and six exporter actions. Neither file
belongs to a package. Survival across firmware changes is unverified.
Before maintenance back up the configuration and retain the matching Git
revision. After maintenance compare both files from this directory.

```sh
shasum -a 256 Vanlab/*/ACL/ACL.xml
ssh opnsense 'sha256 /usr/local/opnsense/mvc/app/models/Vanlab/*/ACL/ACL.xml'
```

If either file is missing, review the installed controllers for changes
to the seven actions first. Transfer the reviewed Vanlab tree to a private
staging directory on the firewall and compare hashes again. From that
directory on the firewall run the following for missing modules only.

```sh
set -eu
for m in Monitoring Exporter; do
  src="Vanlab/$m/ACL/ACL.xml"
  dst="/usr/local/opnsense/mvc/app/models/Vanlab/$m/ACL"
  if test -e "$dst/ACL.xml"; then
    cmp "$src" "$dst/ACL.xml"
    continue
  fi
  sudo install -d -o root -g wheel -m 0755 "$dst"
  sudo install -o root -g wheel -m 0644 "$src" "$dst/ACL.xml"
done
```

Wait for cache expiry, confirm both grants remain assigned, then repeat
the permission checks above. Verify all seven reads, two gateway series
and five critical services. A cached privilege can mask a missing file.
Check the independent host exporter while repairing API access.
Never substitute the deployment account or broaden privileges for recovery.

### Staging and acceptance

1. Prepare a monitoring ConfigMap named `opnsense-api-ca` with only the
   independently verified public Fleet1 LAN root under `ca.crt`. Validate
   the chain and hostname against `opnsense.fleet1.lan` at 10.1.1.1.
   The certificate covers the hostname, not the IP address. Refresh the
   CA and roll the exporter when the trust root changes.
2. Run `ansible-playbook -i hosts.ini playbooks/utilities/seal-secrets.yml --tags opnsense-exporter`
   only after approval. Review the generated `opnsense-monitoring.yaml`
   and public CA ConfigMap in `manifests/monitoring/prereqs/`. Publish just
   the prerequisites first. Verify the controller synced the SealedSecret
   and created `opnsense-monitoring-credentials` with both expected keys.
3. Test the pinned exporter with the new identity in isolation, outside
   the production Service selector. Require verified TLS and reject a
   wrong CA. Compare services, interfaces, ARP and gateway data with
   baseline. Check approved endpoints, all remaining 403s and the health
   response. A successful landing page alone cannot prove API access.
4. After review, publish the exporter and dashboard changes. Verify both
   monitoring apps sync, all API alerts evaluate, all five monitored
   services report and the host exporter remains healthy. Check two
   scrapes and 15 minutes of endpoint errors. Confirm no VPN requests
   and approximately one API collection per minute without manual probes.
5. On regression, keep verified TLS and the dedicated identity. Restore
   the current monitoring Secret from its SealedSecret and check the CA.
   Pre-cutover ReplicaSets reference a revoked credential. Do not roll
   back to those revisions.

## December 31 baseline

PRs 128 and 129 deployed the dedicated monitoring identity and Fleet1 CA.
Prometheus recorded 15 healthy scrapes, zero endpoint errors and 15 API
collections in 15 minutes. The previous probes caused nine collections
per minute. The old deployment pair was rotated in private inventory.
The retired pair returned 401 and the two distinct active pairs returned
200 for service search. Deployment reads also passed through Ansible.

The two dynamic WAN gateways use their own next hops with monitor host
routes and state killing disabled. Both answered with zero loss during
verification. The IPv6 target is link-local. No global IPv6 address or
default IPv6 route was present. These checks cover the first hop only.
Prometheus returned two series each for RTT, deviation, loss and status.
If the gateway count changes, review the missing-data rule.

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
| OpnsenseGatewayDown | Gateway status other than online for 3 minutes | Critical |
| OpnsenseGatewayDataMissing | Fewer than two named gateways report status for 5 minutes while scrapes succeed | Warning |
| OpnsenseGatewayLatency | Online gateway RTT at least 50 ms for 5 minutes | Warning |
| OpnsenseGatewayLoss | Online gateway loss at least 5% for 5 minutes | Warning |

The dashboard ConfigMap follows the existing exporter Argo CD application.
The alert manifests here are staged outside automatic sync. After approval,
apply `api-rules.yaml` in the Vanlab cluster, confirm all eight rules evaluate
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
