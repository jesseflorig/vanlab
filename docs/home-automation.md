# Home Automation

The `home-automation` namespace runs four integrated services managed by ArgoCD. Configuration lives in `manifests/home-automation/` — Git is the source of truth.

## Services

| Service | URL | Access |
|---------|-----|--------|
| Home Assistant | `https://hass.fleet1.lan` | LAN ingress |
| Node-RED | `https://node-red.fleet1.lan` | LAN ingress |
| InfluxDB | `https://influxdb.fleet1.lan` | LAN ingress |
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
| IoT devices | Mosquitto | MQTTS (30883 on VLAN 30) | TLS and per-client password |

Internal clients use `mosquitto.home-automation.svc.cluster.local:8883`. The [TCP route](../manifests/home-automation/prereqs/mosquitto-tcp-route.yaml) matches `mqtt.fleet1.lan` using SNI. Traefik passes TLS through to Mosquitto.

The InfluxDB token and org ID are stored in the `home-assistant-influxdb` SealedSecret and injected as environment variables (`INFLUXDB_TOKEN`, `INFLUXDB_ORG_ID`). The `influxdb2.yaml` package reads them via `!env_var`.

## First-time Bootstrap

```bash
# 1. Fill in all home-automation secrets in group_vars/all.yml (see example.all.yml)

# 2. Deploy the full stack
ansible-playbook -i hosts.ini playbooks/cluster/services-deploy.yml

# 3. For an existing InfluxDB deployment, log in at https://influxdb.fleet1.lan,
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

## Onboard or retire one Feather RGB device

Use the trusted sibling `fleet1-iot` checkout and review its generator,
device YAML and inventory record. Use a unique account and credential
reference per asset. Keep new hardware planned until hardware acceptance.
Run from the Vanlab root with the configured Ansible Vault key. Replace
`ASSET` with the inventory filename stem. Select one action.

```sh
ansible-playbook playbooks/utilities/mqtt-lifecycle.yml -e mqtt_asset=ASSET -e mqtt_action=onboard
ansible-playbook playbooks/utilities/mqtt-lifecycle.yml -e mqtt_asset=ASSET -e mqtt_action=retire
```

The default plan reads the cluster Secrets and public trust bundle. It
checks every password entry and the complete topic policy. An existing
matching login is preserved. Resolve drift privately before proceeding.
Finish each transition before starting another. Other planned devices
receive no grants. A retired record cannot be onboarded.

1. On a numbered feature branch with clean prerequisite manifests, repeat
   the chosen command with `-e mqtt_stage=true` to prepare changes locally.
   This seals and validates both values with the cluster controller. It
   updates the encrypted private inventory entry and only the password
   and ACL ciphertext in the two prerequisite manifests. Nothing is applied.
2. Keep `~/.vanlab/mqtt/ASSET/` private. It contains the previous encrypted
   inventory entry for recovery. Onboarding adds `device.vault`, an Ansible
   Vault encrypted JSON handoff containing the asset, runtime MQTT fields
   and public CA. An existing directory blocks overwrites. Archive it
   securely after verification. A pending change intentionally fails the
   baseline check until deployed or rolled back.
3. Review the two ciphertext changes together. Never commit the handoff
   or private inventory. Verify the generated login and negative cases on
   an isolated broker before approved GitOps rollout. A broker restart can
   briefly disconnect all clients. Check both mounted files, reconnects,
   Home Assistant availability and fresh camera recordings.
4. For onboarding, the firmware operator must verify the asset and CA
   fingerprint and securely merge only the runtime fields into ignored
   device settings. Follow the firmware project's USB and PoE procedure.
   Never display decrypted settings or include them in logs. After hardware
   checks, mark the record deployed and repeat the plan to verify no change.
5. For retirement, power down the device first. After rollout verify its
   session ended and its old login is denied. Clear only its three retained
   topics with separate approval. Preserve the retired record and history.
6. If staging is interrupted, inspect both files and the private entry
   before retrying. Restore both prior manifest values and the matching
   private entry from the backup. For published changes use an approved
   Git revert and verify the broker again. Reverting retirement restores
   access, so obtain approval before doing so.

## MQTT topic ownership

Use this table to review unexpected publications. The owner is the expected
publisher. Home Assistant and Node-RED still have broad application access.

| Topic | Expected publisher |
| --- | --- |
| `$SYS/#` | Mosquitto |
| `frigate/available`, events, reviews, stats, camera state and snapshots under `frigate/#` | Frigate |
| Frigate camera controls ending in `/set`, PTZ, restart and onConnect | Authorized controllers |
| Device availability, module state and the exact discovery record | The owning Fleet1 device |
| Device commands advertised in discovery | Home Assistant and authorized automations |
| `homeassistant/status` | Home Assistant |
| `nodered/#` | Node-RED flows |
| `test/#` | Development clients using disposable, non-retained messages |

The Vanlab renderer reserves the top-level roots `homeassistant`, `frigate`,
`nodered` and `test` against RGB device roots. Discovery under
`homeassistant/light/…` remains separate. Use `test/<flow>/<case>` for
synthetic events. Check wildcard automations first. Use an isolated broker
for control, discovery and retained-message tests.

### Read-only retained audit

Run `ansible-playbook -i hosts.ini playbooks/utilities/audit-mqtt-retained.yml`
with the trusted Fleet1 checkout. A temporary TLS client inside Home Assistant
uses its existing MQTT settings and a separate clean session. It subscribes
to `#` for eight seconds, ignores live traffic and returns aggregate counts.
No payloads, topic names or credentials are printed. The sample excludes
broker statistics and may be incomplete during reconnects or heavy traffic.

Review missing Fleet1 records, retained commands, unexpected discovery,
unclassified topics and retained test records. Compare against deployed
inventory and camera configuration before investigating individual records.
MQTT retained delivery does not establish age or publisher identity.
Never clear records solely on these counts. Obtain approval for deletion.

### Local denial monitor prototype

The production logging levels on Mosquitto 2.0.22 omitted denied publishes
in a controlled test. Absence of denials in current logs is inconclusive.
Run the isolated test from the repository root.

```sh
docker run --rm --network none --user 1883:1883 \
  -v "$PWD/scripts/mqtt-denial-monitor.sh:/monitor.sh:ro" \
  -v "$PWD/tests/mqtt_denial_monitor.sh:/test.sh:ro" \
  --entrypoint /bin/sh eclipse-mosquitto:2.0.22 /test.sh
```

The wrapper enables verbose logging only in the test container. A private
pipe filters both streams before stdout. Each matching rejected publish emits
`mqtt_publish_denied`. Connection and disconnection markers contain no
identities. The filter also reports readiness, warnings and errors. It
cannot identify permitted writes by the wrong controller.

Run the persistence and failure checks and the synthetic load comparison
in separate disposable containers. Add `--cpuset-cpus 0` to the Docker
options to pin all participants to one CPU.

```sh
for scenario in failure load; do
  docker run --rm --network none --user 1883:1883 \
    -v "$PWD/scripts/mqtt-denial-monitor.sh:/monitor.sh:ro" \
    -v "$PWD/tests/mqtt_monitor_load.sh:/test.sh:ro" \
    --entrypoint /bin/sh eclipse-mosquitto:2.0.22 \
    -c "timeout 90 sh /test.sh $scenario" || exit 1
done
```

Each trial sends 20,000 one-KiB states and 256 128-KiB snapshots across
four synthetic camera paths at QoS 1. The subscriber checks counts by size.
Compare the median of three trials per mode. CPU ticks cover the broker and,
when enabled, the wrapper and filter. Elapsed time includes local clients.
There is no TLS or external storage in this benchmark.

Keep this prototype isolated. A dead or suspended filter now triggers
`mqtt_monitor_failed`, broker shutdown and a nonzero exit. This couples
broker availability to the monitor. A blocked downstream log sink can still
stall a running filter. The prototype also increases CPU use under load.
No production deployment or alert is configured. An alternative must
isolate failures and verify log collection before rollout. A candidate
five-minute LogQL count after deployment is
`sum(count_over_time({namespace="home-automation",container="mosquitto"} |~ "^mqtt_publish_denied$" [5m]))`.
Check monitor health separately before interpreting an empty result.

### Independent MQTT observation experiment

Run the synthetic comparison only inside the disposable container. It
enables debug logging for ground truth and reloads a fixture ACL.

```sh
docker run --rm --network none --user 1883:1883 \
  -v "$PWD/tests/mqtt_independent_observer.sh:/test.sh:ro" \
  --entrypoint sh eclipse-mosquitto:2.0.22 -c 'timeout 22 sh /test.sh'
```

The test compares an allowed publish and three denials against a separate
subscriber, topic logs, the dropped-message counter and publisher responses.
It suspends and kills the subscriber, then deliberately grants the blocked
topic to confirm the MQTT 5 publisher can detect policy drift.

The [2.0.22 publish handler](https://github.com/eclipse-mosquitto/mosquitto/blob/v2.0.22/src/handle_publish.c#L224-L239)
logs ACL denials at debug level. The [topic logger](https://github.com/eclipse-mosquitto/mosquitto/blob/v2.0.22/src/logging.c#L323)
excludes debug messages. Do not infer successful authorization from an
empty subscriber log or a steady dropped-message counter.

A periodic MQTT 5 QoS 1 check can verify its own permissions. Require a
successful acknowledgement and matching delivery for an allowed message,
and reason code 135 for a forbidden write. An acknowledgement of 16 means
the broker accepted a message with no matching subscribers. Treat that as
a failure for a forbidden write. Connection errors and timeouts never
count as a successful denial. No production probe account exists for this
experiment. Keep synthetic commands away from device and discovery paths.

## Feather topic policy

The broker loads a required ACL from the separate `mosquitto-acl` Secret.
The pilot can receive its RGB command and publish its own availability
(including Last Will), state and Home Assistant discovery record. Topic
ACLs control delivery and publication. They do not require the retain flag,
validate discovery payloads or bind a login to a particular client ID.
Home Assistant and Node-RED retain broad application access and broker
statistics. Frigate writes within `frigate/#`, including availability,
events, snapshots and state. This also permits writes to its own command
topics. Its wildcard subscription receives only the camera controls, PTZ,
notifications, restart and onConnect paths in `scripts/mqtt_acl.py`.
Reserve the entire Frigate prefix for the NVR. Review the installed
Frigate MQTT callbacks before changing the prefix or upgrading Frigate.
Other accounts receive no grants.

Use a trusted sibling `fleet1-iot` checkout. Review its inventory generator
and deployed device record before running it. The standalone ACL sealer
is limited to the original pilot and requires a matching password inventory.
Use the lifecycle workflow for account changes or planned device trials.
Never commit rendered topics or private inventory here.

```sh
ansible-playbook -i hosts.ini playbooks/utilities/seal-mqtt-acl.yml
```

Inspect the encrypted manifest and verify it with the intended controller.
Compare the broker's account list to the intended identities privately.
Do not reseal the password file from an incomplete inventory. ACL updates
do not require password regeneration.

### Isolated checks

Run the generated-login and retirement scenario with Ansible's Python.
It uses synthetic credentials and a disposable broker with no network.

```sh
set -o pipefail
python3 -B -c 'import runpy; runpy.run_path("tests/mqtt_lifecycle_broker.py", run_name="__main__")' |
  docker run --rm -i --network none --user 1883:1883 --entrypoint /bin/sh eclipse-mosquitto:2.0.22
```

With a local Docker daemon, run from the repository root. This uses only
fixture topics and disposable accounts. The broker listens on loopback.

```sh
python3 -B -c 'import runpy; t=runpy.run_path("tests/test_mqtt_acl.py"); print(t["render"](t["PROFILE"]))' |
  docker run --rm -i --network none --user 1883:1883 \
    -v "$PWD/tests/mqtt_acl_broker.sh:/tmp/test.sh:ro" \
    --entrypoint /bin/sh eclipse-mosquitto:2.0.22 /tmp/test.sh
```

Before rollout require a passing isolated test and verify the current
broker image matches the test. Publish the sealed ACL at wave 5 and
the broker at wave 6 through the [GitOps workflow](gitops.md). The
single replica recreates and clients briefly disconnect. Verify the
loaded ACL, all four sessions, Feather availability and discovery,
Home Assistant recording switches and fresh camera segments. Use an
approved device test for physical light changes. On regression revert
the broker manifest through GitOps first, keeping the password Secret,
data volume and previously working credentials intact. Confirm recovery
before removing any unused ACL resource.
