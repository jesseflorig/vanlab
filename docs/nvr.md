# NVR — Frigate + Hailo-8

Dedicated NVR host at `10.1.10.11` running Frigate with Hailo-8 PCIe object detection. Event clips are stored on a Longhorn RWX volume (50Gi, NFS-mounted). Detection events are published to the MQTT broker for Home Assistant consumption.

## Integration Wiring

| From | To | Protocol | Auth |
|------|----|----------|------|
| Frigate | Mosquitto | MQTTS (30883) | TLS and per-client password |
| Traefik | Frigate | HTTP (5000) | n/a — Traefik terminates TLS externally |
| Home Assistant | Frigate | HTTPS (frigate.fleet1.lan) | Frigate integration |

## First-time Provisioning (Two-Phase)

Before installation verify SSH and sudo access, Hailo-8 PCIe presence and the matching vendor packages described in [hailo.yml](../roles/nvr/tasks/hailo.yml). Populate the private NVR and camera variables. Check Longhorn and Argo CD health.

**Phase A** installs host software and the Hailo driver.

```bash
ansible-playbook -i hosts.ini playbooks/nvr/nvr-provision.yml \
  --tags host-setup,hailo
```

## Discover the clips export

Publish the [Frigate manifests](../manifests/frigate/) through [GitOps](gitops.md). Wait for Argo CD sync, certificate readiness and a bound PVC. Check the share manager and its actual endpoint.

```sh
kubectl -n frigate get certificate frigate-mqtt-client
kubectl -n frigate get pvc frigate-clips
kubectl -n longhorn-system get pods -l longhorn.io/component=share-manager
pv=$(kubectl -n frigate get pvc frigate-clips -o jsonpath='{.spec.volumeName}')
kubectl -n longhorn-system get volumes.longhorn.io "$pv" -o jsonpath='{.status.shareEndpoint}'
kubectl -n longhorn-system get svc "share-manager-$pv"
```

Match the NFS export to the share-manager Service. Set `nvr_longhorn_nfs_ip` and `nvr_longhorn_nfs_path` in private inventory. Stop if the endpoint is empty or unreachable from the NVR. The Frigate configuration task retrieves client certificate material from the cluster.

## Phase B

Render Frigate configuration, mount the share and start the service.

```bash
ansible-playbook -i hosts.ini playbooks/nvr/nvr-provision.yml \
  --tags frigate-config,nfs-mount,frigate-service
```

## Re-provisioning

After both phases, verify `mountpoint /mnt/frigate-clips` on the NVR, check the Hailo detector and live camera feeds, and confirm an event reaches Home Assistant. For a full approved rerun with the prerequisites in place use

```bash
ansible-playbook -i hosts.ini playbooks/nvr/nvr-provision.yml
```

## Cameras

Camera RTSP URLs are defined in `group_vars/all.yml` under `nvr_cameras`. Each camera has a main stream (record) and sub stream (detect). Object detection runs on the sub stream at 640×480 @ 5fps via the Hailo-8 accelerator.

Tracked objects: `person`, `car`, `truck`, `bicycle`, `dog`, `cat`.

## Storage

| Location | Purpose | Retention |
|----------|---------|-----------|
| `/var/lib/frigate/media` (local NVMe) | Continuous recordings | 7 days (motion mode) |
| Longhorn RWX PVC `frigate-clips` (50Gi) | Event clips + snapshots | 30 days (active objects) |

## Frigate Config

Managed by Ansible at `roles/nvr/templates/frigate-config.yml.j2`. Do not edit the config directly on the host — changes are overwritten on re-provision.

Key variables in `group_vars/all.yml`:

| Variable | Purpose |
|----------|---------|
| `nvr_mqtt_broker_host` | MQTT broker hostname |
| `nvr_mqtt_username` | Frigate MQTT username |
| `nvr_mqtt_password` | Frigate MQTT password |
| `nvr_recording_retain_days` | Continuous recording retention |
| `nvr_clips_retain_days` | Event clip retention |
| `nvr_longhorn_nfs_ip` | Longhorn NFS share IP |
| `nvr_longhorn_nfs_path` | Longhorn NFS share path |
