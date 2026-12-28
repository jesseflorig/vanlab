# vanlab Development Guidelines

Auto-generated from all feature plans. Last updated: 2026-06-03

## Active Technologies
- YAML (Ansible 2.x) — existing project conventions (002-project-reorganization)
- N/A — no persistent storage required (004-static-site-tls)
- YAML (Ansible 2.x) — existing project conventions + Longhorn Helm chart v1.11.1 (`https://charts.longhorn.io`), open-iscsi, nfs-common (006-longhorn-storage)
- Longhorn itself — uses `/var/lib/longhorn` on each node's local NVMe disk (006-longhorn-storage)
- YAML (Ansible 2.x) — existing project conventions + K3s (already installed), embedded etcd (bundled with K3s — no separate install) (008-etcd-cluster-backend)
- N/A — etcd state stored at `/var/lib/rancher/k3s/server/db/` on server nodes (008-etcd-cluster-backend)
- YAML (Ansible 2.x) — existing project conventions + `prometheus-community/kube-prometheus-stack` Helm chart; Longhorn (already deployed) (009-prometheus-longhorn-monitoring)
- Longhorn `storageClassName: longhorn` — Prometheus 20Gi, Grafana 5Gi, Alertmanager 5Gi (009-prometheus-longhorn-monitoring)
- Longhorn `storageClass: longhorn` — Loki 20Gi PVC (014-loki-log-shipping)
- Longhorn `storageClass: longhorn` — Mosquitto: 1Gi, HA: 10Gi, Node-RED: 5Gi, InfluxDB: 20Gi (016-home-automation-stack)
- YAML (Ansible 2.x) — follows existing project conventions + `community.general.parted`, `community.general.filesystem`, `ansible.posix.mount` (all in existing collections); `kubectl` (on nodes via sudo); `e2fsprogs`, `parted` (apt) (037-nvme-migration)
- ext4 filesystem on `nvme0n1p1`; Longhorn v1.11.1 `nodes.longhorn.io` CRD for disk registration (037-nvme-migration)
- YAML (Kubernetes manifests + Ansible 2.x) (038-opnsense-metrics)
- N/A — exporter is stateless; no PVC required (038-opnsense-metrics)
- YAML (Ansible 2.x) — existing project conventions + Ansible, kubectl (delegated to localhost for Longhorn pre-flight check), SSH (040-rack-shutdown-script)
- N/A — no persistent state; playbook is stateless (040-rack-shutdown-script)
- YAML (Ansible 2.x) for host provisioning; YAML (Kubernetes manifests) for cluster-side resources + Ansible, Docker (on NVR host), Hailo PCIe driver (`h10-hailort-pcie-driver` + `hailo-all`), Frigate (`ghcr.io/blakeblackshear/frigate:stable`), Longhorn v1.11.1 (existing), Traefik (existing), cert-manager (existing), ArgoCD (existing) (041-nvr-frigate-hailo)
- Local NVMe at `/var/lib/frigate/media` (continuous recordings); Longhorn RWX PVC `frigate-clips` (50Gi) NFS-mounted at `/mnt/frigate-clips` (event clips) (041-nvr-frigate-hailo)
- YAML (Ansible 2.x) + Ansible, OPNsense REST API (`oxlorg.opnsense`), Docker (Frigate on NVR host), Jinja2 (049-frigate-cameras)
- Local NVMe at `/var/lib/frigate/media` (continuous recordings, storage-managed); Longhorn RWX NFS PVC `frigate-clips` 50Gi (event clips, 30-day retention) (049-frigate-cameras)
- YAML (Ansible 2.x + Kubernetes manifests) + cert-manager (already deployed), Traefik (already deployed), OPNsense (054-fleet1-lan-wildcard)
- N/A — cert-manager secrets are in-cluster etcd; no PVC required (054-fleet1-lan-wildcard)
- N/A — procedural upgrade (OPNsense web UI + SSH console) + OPNsense firmware upgrade mechanism; management laptop SSH access to `10.1.1.1` (055-opnsense-upgrade)
- N/A — config backups stored as XML files on management laptop (055-opnsense-upgrade)
- YAML (Ansible 2.x + Kubernetes manifests) + cert-manager (Certificate), Traefik v3 (IngressRouteTCP), ArgoCD (GitOps sync), OPNsense REST API (d_nat, unbound, firewall) (056-mqtt-lan-migration)
- N/A — no storage changes (056-mqtt-lan-migration)
- YAML (Ansible playbook syntax; existing project conventions) + OPNsense Unbound REST API via `ansible.builtin.uri`; existing OPNsense API credentials in `group_vars/all.yml` (057-add-lan-dns-hosts)
- YAML (Ansible 2.x), YAML (Kubernetes manifests / Traefik CRDs / cert-manager CRDs) (059-tailscale-remote-access)
- N/A — Tailscale daemon is stateless; device cert private key lives in cluster-managed K8s Secret (never committed to Git) (059-tailscale-remote-access)
- YAML (Ansible 2.x for inventory + utility playbooks; Kubernetes manifests; Helm values v3) + ArgoCD (already deployed, spec 005), Sealed Secrets controller (already deployed, per Principle XI infra list), Longhorn v1.11.1 (spec 006), Traefik v3 (existing), cert-manager + fleet1.lan wildcard cert (spec 054), MinIO `minio/minio` Helm chart (community) (060-minio-object-store)
- Longhorn `storageClassName: longhorn`, 200Gi initial PVC for MinIO data; online expansion via Longhorn when usage crosses ~70% (060-minio-object-store)
- YAML (Ansible 2.x + Kubernetes manifests, Longhorn CRDs `longhorn.io/v1beta2`) + Longhorn v1.11.1, ArgoCD, Sealed Secrets controller, kube-prometheus-stack (PrometheusRule CRD) (061-longhorn-backup-target)
- No new PVCs — configuring backup of existing PVCs to MinIO (`longhorn-backups` bucket) (061-longhorn-backup-target)
- YAML (Kubernetes manifests + Helm values) + guerzon/vaultwarden Helm chart (version pinned at plan time — see research.md), Traefik v3 (existing), cert-manager wildcard cert (spec 054, existing), Longhorn v1.11.1 (existing), Sealed Secrets controller (existing), ArgoCD (existing) (066-vaultwarden-vault)
- Longhorn PVC, 1Gi, `storageClassName: longhorn` (066-vaultwarden-vault)
- YAML (Kubernetes manifests + Helm values) + goauthentik/authentik Helm chart v2026.5.0; bitnami/postgresql (bundled subchart); bitnami/valkey (bundled subchart); Traefik v3 (existing); cert-manager wildcard cert (spec 054, existing); Longhorn v1.11.1 (existing); Sealed Secrets controller (existing); ArgoCD (existing) (063-authentik-idp)
- Longhorn PVC `data-authentik-postgresql-0` (10Gi, Tier A backup); Longhorn PVC for Valkey master (1Gi, no backup — cache only) (063-authentik-idp)
- N/A — no new PVCs (064-authentik-oidc-apps)
- YAML (Kubernetes manifests + Traefik CRDs) + Authentik embedded outpost (spec 063), Traefik v3 (existing), kube-prometheus-stack (existing), Loki (existing), Node-RED (existing, ArgoCD-managed) (065-authentik-forward-auth)
- N/A — purely configuration; no new PVCs (065-authentik-forward-auth)
- YAML (Ansible 2.x) — follows existing project conventions + `oxlorg.opnsense` REST API collection (already in use), OPNsense 26.1 (already deployed) (067-wifi-vlans)
- N/A — no new PVCs; purely network configuration (067-wifi-vlans)
- YAML (Ansible 2.x + Kubernetes manifests) — existing project conventions + `prometheus-node-exporter` (apt), Grafana Alloy (apt, Grafana repo), `ScrapeConfig`/`PrometheusRule`/`AlertmanagerConfig` CRDs (monitoring.coreos.com), kube-prometheus-stack (already deployed), Loki (already deployed), Home Assistant (already running at `home-assistant.home-automation.svc.cluster.local:8080`) (068-nvr-monitoring)
- N/A — no new PVCs; metrics and logs flow into existing Prometheus/Loki stores (068-nvr-monitoring)

- YAML (Ansible 2.x) — follows existing project conventions + `smartmontools` (apt) — installed idempotently by the playbook as a (001-node-disk-health)

## Project Structure

```text
src/
tests/
```

## Commands

# Add commands for YAML (Ansible 2.x) — follows existing project conventions

## Code Style

YAML (Ansible 2.x) — follows existing project conventions: Follow standard conventions

## Recent Changes
- 068-nvr-monitoring: Added YAML (Ansible 2.x + Kubernetes manifests) — existing project conventions + `prometheus-node-exporter` (apt), Grafana Alloy (apt, Grafana repo), `ScrapeConfig`/`PrometheusRule`/`AlertmanagerConfig` CRDs (monitoring.coreos.com), kube-prometheus-stack (already deployed), Loki (already deployed), Home Assistant (already running at `home-assistant.home-automation.svc.cluster.local:8080`)
- 067-wifi-vlans: Added YAML (Ansible 2.x) — follows existing project conventions + `oxlorg.opnsense` REST API collection (already in use), OPNsense 26.1 (already deployed)
- 065-authentik-forward-auth: Added YAML (Kubernetes manifests + Traefik CRDs) + Authentik embedded outpost (spec 063), Traefik v3 (existing), kube-prometheus-stack (existing), Loki (existing), Node-RED (existing, ArgoCD-managed)

<!-- MANUAL ADDITIONS START -->

## File Editing

- Use `apply_patch` to edit existing files. Avoid shell substitutions and redirection for edits.
- If a patch fails, reread the relevant lines and retry with corrected context.
- Before editing any file, read the section you plan to change. Never edit from memory.

## Git Workflow

Gitea is authoritative. GitHub is a public copy of main. Treat everything merged to main, including the full commit history, as public.

1. With a clean worktree, run `make sync` when publication is authorized. It switches to main, fast-forwards from Gitea and publishes that commit to GitHub. Use `make mirror-check` for a read-only comparison. Create a feature branch named `NNN-short-description` from current main.
2. Commit only on the feature branch. Review every outgoing commit for secrets and private data.
3. With explicit approval, use `make pr` to push the branch to Gitea and open its PR.
4. With explicit merge and publication approval, run `make merge` on the reviewed branch. It merges on Gitea and runs `make sync`.
5. If publication fails after merge, retry `make sync` as described in docs/gitops.md. Never bypass hooks, force push, or publish feature branches to GitHub.
6. Delete merged local branches with `git branch -d`. Stop if safe deletion fails. Ask before deleting remote branches.

<!-- MANUAL ADDITIONS END -->
