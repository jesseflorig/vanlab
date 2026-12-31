# Home Automation

The `home-automation` namespace runs four integrated services managed by ArgoCD. Configuration lives in `manifests/home-automation/` — Git is the source of truth.

## Services

| Service | URL | Access |
|---------|-----|--------|
| Home Assistant | `https://hass.fleet1.cloud` | Public via Cloudflare Tunnel |
| Node-RED | `https://node-red.fleet1.cloud` | Public via Cloudflare Tunnel |
| InfluxDB | `https://influxdb.fleet1.cloud` | Public via Cloudflare Tunnel |
| Mosquitto | `mqtts://mqtt.fleet1.lan:30883` | LAN only |

## Architecture

The [prerequisites](../manifests/home-automation/prereqs/) include Mosquitto, the TCP route, certificates, packages and encrypted secrets. The [application definitions](../manifests/home-automation/apps/) use multi-source Helm charts and repository values for Home Assistant, InfluxDB and Node-RED.

## Home Assistant reverse proxy

Home Assistant migrated HTTP settings to its persistent configuration on
the PVC. Preserve the hidden `/config/.storage` directory during recovery.
Adding an `http:` package after migration raises a repair warning and does
not override the saved configuration.

On a new volume, use a local connection to configure proxy trust before
relying on Traefik. With the Vanlab context selected, run
`kubectl -n home-automation port-forward pod/home-assistant-0 18123:8123`
and open `http://127.0.0.1:18123`. In Home Assistant's HTTP settings,
enable forwarded headers and restore the trusted proxy network
`10.42.0.0/16` after verifying it still matches the cluster. Keep the
local connection open while testing and confirming the settings. Verify
that `https://hass.fleet1.lan` loads and that Repairs is clear of HTTP
configuration warnings before closing the port forward.

## Integration Wiring

| From | To | Protocol | Auth |
|------|----|----------|------|
| Home Assistant | Mosquitto | MQTTS (8883) | TLS and per-client password |
| Node-RED | Mosquitto | MQTTS (8883) | TLS and per-client password |
| Home Assistant | InfluxDB | HTTP (8086) | Bearer token (`INFLUXDB_TOKEN` env var) |
| IoT devices | Mosquitto | MQTTS (8883) | TLS and per-client password |

Internal clients use `mosquitto.home-automation.svc.cluster.local:8883`. The [TCP route](../manifests/home-automation/prereqs/mosquitto-tcp-route.yaml) matches `mqtt.fleet1.lan` using SNI. Traefik passes TLS through to Mosquitto.

The InfluxDB token and org ID are stored in the `home-assistant-influxdb` SealedSecret and injected as environment variables (`INFLUXDB_TOKEN`, `INFLUXDB_ORG_ID`). The `influxdb2.yaml` package reads them via `!env_var`.

## First-time Bootstrap

```bash
# 1. Fill in all home-automation secrets in group_vars/all.yml (see example.all.yml)

# 2. Deploy the full stack
ansible-playbook -i hosts.ini playbooks/cluster/services-deploy.yml

# 3. Get InfluxDB org ID — log in at https://influxdb.fleet1.cloud,
#    copy the hex UUID from the URL (/orgs/<hex-id>), set influxdb_org_id in group_vars/all.yml

# 4. Seal only this stack
ansible-playbook -i hosts.ini playbooks/utilities/seal-secrets.yml --tags home-automation
```

Review and publish the generated encrypted resources through the [GitOps workflow](gitops.md#development-workflow). Register the applications via `argocd-bootstrap` if missing. Verify prerequisites and applications sync before testing clients.

## Upgrades and configuration

For Helm workloads change the pinned chart revision in the relevant application and review its values file. For Mosquitto review the [broker manifest](../manifests/home-automation/prereqs/mosquitto.yaml) directly. Use the same PR workflow, then check readiness and client reconnects.

## Provision an MQTT client

1. Assign a unique client ID and broker account. Keep its password in private storage. Preserve existing password entries and use the broker's password-file format. The broker disables anonymous access and sets `require_certificate false`. A client certificate alone does not grant access.
2. Preserve the complete `mosquitto_password_entry` list in private inventory. The home automation sealing step generates `mosquitto-passwords`. Review the scope of all changes before publishing. Verify the resulting password file is loaded and recheck existing clients after a reload.
3. For VLAN 30 use the approved gateway DNS and NTP services and the broker endpoint `mqtt.fleet1.lan:30883`. Keep firewall access limited to the required destinations. Verify the [broker CA](mqtt-trust-renewal.md) and hostname, then test connection, discovery, state feedback and reconnect.
4. Confirm an invalid password fails. A distinct password does not establish per-topic isolation. Check authorization separately before relying on it.
