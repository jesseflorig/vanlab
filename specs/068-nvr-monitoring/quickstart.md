# NVR monitoring rollout

This runbook replaces the original separate HA token, monitoring-nvr application
and Loki NodePort design. Each live change requires deployment approval.

## 1. Prepare metrics before publishing

Confirm UFW defaults to deny incoming and has no broad 9100 allow rule. Review
OPNsense rule 206 in `playbooks/network/network-deploy.yml`. Allow TCP 9100
from the cluster VLAN to 10.1.10.11 only. Scope the live change to this rule.
Skip the OPNsense change if Prometheus can already scrape the target.
The full network playbook also manages unrelated infrastructure.

Before a new package install, run `dpkg --audit` and simulate with
`apt-get -s --no-install-recommends install prometheus-node-exporter`.
Stop if apt would reconfigure the Hailo driver. See the
[deployment record](tasks.md#deployment-record--2026-12-28-eastern).
The monitoring role skips apt when the exporter is already installed.

```sh
ansible-playbook -i hosts.ini playbooks/nvr/nvr-provision.yml --tags monitoring --check
ansible-playbook -i hosts.ini playbooks/nvr/nvr-provision.yml --tags monitoring
```

The monitoring tag installs prometheus-node-exporter, samples Frigate locally every minute
with vanlab-nvr-health.timer and permits cluster scrapes
through UFW. It does not manage Frigate or install Alloy. Check from a cluster
node with `curl -fsS --max-time 10 http://10.1.10.11:9100/metrics | grep node_boot_time_seconds`.
Repeat the Ansible check and expect no changes.

## 2. Route and publish

Confirm the existing Home Assistant automation and vanlab-k3s-webhook secret
are present. Review and apply the shared mobile route before merging.
Do not create another receiver or commit credentials.

```sh
kubectl apply -f roles/kube-prometheus-stack/files/k3s-mobile-route.yaml
```

After an approved Gitea merge, monitoring-apps tracks manifests/monitoring/exporter.
A missing target will alert even before the first successful scrape.

```sh
kubectl -n argocd get application monitoring-apps
kubectl -n monitoring get scrapeconfig/nvr-node-exporter prometheusrule/nvr-host-alerts
```

## 3. Verify

- Check `up{job="nvr-node-exporter"} == 1` and `vanlab:nvr_root_available:gib`
  in Prometheus. Compare the latter with available bytes divided by 2^30
  on /, which currently backs local recordings. Revisit if the media mount moves.
- The scrape interval is 30 seconds. NvrHostDown fires after two minutes of
  failed or absent scrapes. An exporter failure alone can cause this alert.
- Root free space below 200 GiB for five minutes warns. Below 100 GiB for one minute
  is critical. At the historical 6.9 GiB/hour, this leaves roughly 29 and 14.5 hours
  respectively without expiration. The shared route inhibits warnings for the same critical instance.
- Check `vanlab_nvr_cameras_processing` and `vanlab_nvr_cameras_recording_15m`.
  Expect four active feeds. Motion-only retention can legitimately leave no recent
  recordings. Alert after three minutes of reduced processing or missing recent
  recordings alongside at least three unprocessed segment warnings in the last
  100 Frigate log lines. These signals do not prove every write succeeded.
- Missing health data and a Frigate trust certificate with fewer than 21 days
  remaining have separate alerts. The certificate check reads the NVR copy only.
- With approval, send a labeled synthetic NvrHostDown and recovery through
  Alertmanager with namespace monitoring, severity critical and a test instance.
  Confirm both on the phone. This tests delivery only. Use tests/nvr.test.yml
  for rule evaluation without disrupting recordings.
- In Grafana check Node Exporter Full (dashboard 1860) with Prometheus,
  job nvr-node-exporter and instance 10.1.10.11:9100. Verify CPU, RAM, disk
  and uptime. Import only if needed and approved.

## 4. Logs remain gated

Provision a trusted HTTPS endpoint that accepts only NVR POST requests to
/loki/api/v1/push. Verify certificate trust, reject other sources and paths,
and test reachability before setting nvr_loki_push_url. Do not expose the full
Loki API. The metrics rollout creates no log ingress or firewall exception.

After approval use the separate nvr-logs tag on the NVR playbook. Check mode
does not install Alloy or validate its configuration. Verify a journal marker
in Grafana Loki with `{job="nvr-host"}` within 60 seconds and check kernel
and systemd entries. Confirm Frigate remains healthy.

## Rollback

Revert the NVR rules and scrape together through Gitea before stopping the
exporter. Remove only the Nvr match group from the shared route and reapply it.
Retire the scoped UFW and OPNsense exceptions with approval.
