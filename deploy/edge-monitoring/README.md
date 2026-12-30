# Edge monitoring rollout (095)

These manifests are staged outside automatic sync. Run each step only with
deployment approval. Use the verified Vanlab kubectl context throughout.
The playbook targets only edge. It does not restart SSH, Tailscale or Cloudflared.

1. Confirm LAN SSH and an independent recovery path. Verify that eth0 owns
   10.1.10.10 and the nftables table `ip vanlab_edge_metrics` is unused on
   first install. Leave the system-wide nftables service and the Tailscale
   tables alone. Check package changes
   with `apt-get -s --no-install-recommends install prometheus-node-exporter`.
   Confirm the tunnel runs on edge and its local
   [metrics endpoint](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/monitor-tunnels/metrics/)
   serves `cloudflared_tunnel_ha_connections` on 127.0.0.1 port 20241.
   Resolve any mismatch before rollout.
2. From the repository root, apply the dedicated certificate. Verify that
   the selected cluster has the Fleet1 LAN issuer. Keep Secret data out of logs.

   ```sh
   kubectl apply -f deploy/edge-monitoring/certificate.yaml
   kubectl -n monitoring wait --for=condition=Ready certificate/edge-exporter --timeout=120s
   ansible-playbook playbooks/edge/monitoring.yml -e "edge_kube_context=$(kubectl config current-context)" --check
   ansible-playbook playbooks/edge/monitoring.yml -e "edge_kube_context=$(kubectl config current-context)"
   ```

   On a fresh host check mode validates the firewall transaction and port,
   skips identity retrieval and simulates the package install. The exporter
   loads its own nftables table on every start. It permits local checks and
   cluster scrapes on eth0 and drops other traffic to 10.1.10.10 TCP 9100.
   Check `sudo nft list table ip vanlab_edge_metrics` and confirm a connection
   from the management VLAN fails while ordinary SSH still works.
   Repeat the playbook and verify zero changes. After certificate renewal,
   rerun it to refresh the host pair. The expiry warning tracks the host copy.
3. Apply `deploy/edge-monitoring/scrape.yaml` with kubectl. Verify
   `up{job="edge-node-exporter"} == 1` over two 30-second scrapes.
   If blocked, review routing and request a scoped firewall change for TCP
   9100 from 10.1.20.0/24 to 10.1.10.10 only. Do not run a full network deploy.
4. Check all three `vanlab_edge_service_up` series equal one, a positive
   `vanlab_edge_tunnel_connections`, and sample age below 180 seconds.
   SSH checks the local LAN banner. Tailscale checks running and self-online
   status. Neither proves a remote client can log in. Cloudflared checks
   active tunnel connections. Check the origin separately for application errors.
   In [Node Exporter Full](https://grafana.fleet1.lan/d/rYdddlPWk/node-exporter-full?var-job=edge-node-exporter)
   select edge and verify CPU, load, memory, uptime, disk and network history.
   Check network errors and drops in Prometheus and temperature if the kernel
   exposes sensors. Leave the saved NVR defaults unchanged.
5. Apply `deploy/edge-monitoring/rules.yaml`, verify six healthy inactive
   rules, then review and apply the shared
   `roles/kube-prometheus-stack/files/k3s-mobile-route.yaml`.
   Confirm a labeled synthetic EdgeServiceDown firing and recovery with the
   operator before closing rollout. Never stop a bastion service for testing.

## Deployment record — 2026-12-29

Prometheus scraped edge over HTTPS every 30 seconds. The management VLAN
could reach SSH but could not reach port 9100. A repeat Ansible run made
zero changes. Grafana displayed edge CPU, memory, disk and uptime. SSH and
Tailscale checks passed and Cloudflared reported four active connections.
All six alert rules were healthy and inactive. The operator confirmed both
the synthetic EdgeServiceDown notification and recovery on the phone.

## 24-hour verification — 2026-12-30

At 18:44 UTC, Prometheus returned 2,880 samples for
`count_over_time(up{job="edge-node-exporter"}[24h])` and a minimum of
one for the same window. All three local service probes stayed at one and
Cloudflared reported at least four connections. The six alert rules were
healthy and inactive at review. The certificate, scrape, rules and shared
mobile route specifications matched the live resources.

The local Tailscale check stayed green during a remote connectivity failure.
If a remote client cannot reach the dashboard, compare a discovery ping
with `tailscale ping --tsmp` to edge from that client. Record whether the
connection is direct or relayed before interpreting the service probe.

## Edge receive-drop baseline

On edge `eth0`, expect about **0.5 receive drops per second** with the
current switch configuration. Check the rate in Grafana Explore with Prometheus.

```promql
rate(node_network_receive_drop_total{job="edge-node-exporter",device="eth0"}[15m])
```

On 2026-12-29, one Realtek loop detection broadcast arrived every two
seconds (EtherType `0x8899`, subtype `0x23`). [Linux receive statistics](https://docs.kernel.org/6.12/networking/statistics.html)
include frames with no protocol handler in `rx_dropped`. A listener for
that EtherType changed the counter during verification.

| Sample | Broadcast frames | Increase in RX drops |
| --- | ---: | ---: |
| Before listening, 10 seconds | 5 | 5 |
| Listening for `0x8899`, 20 seconds | 10 | 0 |
| After listening, 10 seconds | 5 | 5 |

Measure the baseline with packet capture stopped. Compare two readings of
`ip -s -s link show dev eth0` and `sudo ethtool -S eth0` over the same
interval. At rollout, the drop count tracked `rx_broadcast_frames` while
CRC errors, missed packets and overruns stayed at zero. All 12 gateway
pings returned.

Keep loop detection enabled. Investigate sustained deviations from this
rate, rising hardware errors, TCP retransmissions or failed connectivity
checks. Recheck the baseline after switch or topology changes. This rate
applies only to edge `eth0` and does not measure application packet loss.

## Rollback

Remove the Edge matcher group alone and restore the previous shared route.
Retire edge rules before the scrape to avoid an absent-target alert. Disable
the edge health timer and exporter and stop both. With removal approval,
delete only the `ip vanlab_edge_metrics` table after the listener is gone.
Keep identity files and the certificate until removal is approved. Logs and
independent cluster availability checks are outside this rollout.
