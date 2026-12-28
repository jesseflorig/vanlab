# Always-on MQTT trust renewal

Observation, scheduled distribution and the three-year issuer policy were
deployed on 2026-12-28. The broker serves a revision 5 leaf. Home Assistant,
Node-RED and Frigate use revision 5 alone for active broker trust.
The observer cannot update clients or restart services.

## Running the observer

The [Kustomize bundle](../deploy/mqtt-trust-observer/) is applied separately
from the Argo applications. Use the approved cluster context. The job runs at
06:15 UTC daily and allows six hours for a missed start. It uses the existing
Home Assistant image by digest with its entrypoint replaced by Python. It does
not mount Home Assistant data. The read-only role is confined to cert-manager.

```sh
kubectl apply --dry-run=server -k deploy/mqtt-trust-observer
kubectl apply -k deploy/mqtt-trust-observer
kubectl -n home-automation get cronjob mqtt-trust-observer
kubectl -n home-automation get jobs --sort-by=.metadata.creationTimestamp
kubectl -n home-automation logs job/<job-name>
```

The initial verification Job was `mqtt-trust-observer-check-1`. The scheduled
job compares the public request to a **fixed baseline**. Verify installed
files separately on Home Assistant, Node-RED and Frigate.
It checks broker TLS, without authenticating to MQTT or publishing messages.

- `baseline` means the validated issuer still matches revision 5.
- `renewal_pending` means a newer expiry with the same key passed validation.
  This is a successful observation. Review and refresh all three clients before the
  baseline expiry, verify the installed copies and update the baseline digest
  and expiry in observe.py and the matching epoch in alerts.yaml. Rebuild
  and apply both the bundle and the rules after review.
- `failed` returns nonzero. Inspect the reported stage for API access,
  an invalid certificate or a failed broker connection. Investigate any key
  change independently. Never update the public key pin automatically.

## Mobile alerts

These opt-in resources are separate from the observer's Kustomize bundle.
Apply the ServiceMonitor first and confirm that exactly one MQTT issuer series
is present before enabling rules. Review the live shared mobile matcher before
applying it to avoid removing other opt-in alerts.

```sh
kubectl apply -f deploy/mqtt-trust-observer/issuer-monitor.yaml
# PromQL: certmanager_certificate_not_after_timestamp_seconds{vanlab_monitor="mqtt-trust"}
kubectl apply -f deploy/mqtt-trust-observer/alerts.yaml
kubectl apply -f roles/kube-prometheus-stack/files/k3s-mobile-route.yaml
```

| Alert | Condition | Hold |
| --- | --- | --- |
| VanlabMqttObserverFailed | Failed attempt newer than the most recent success, with no successful retry | 5 min |
| VanlabMqttObserverMissed | CronJob metadata missing or 48 hours without success, starting from creation | 10 min |
| VanlabMqttIssuerMissing | No issuer expiry sample | 20 min |
| VanlabMqttRenewalPending | Issuer expiry advanced or client baseline within 30 days | 10 min |
| VanlabMqttTrustCritical | Client baseline within 7 days or expired | 10 min |

Missed checks and critical expiry use immediate critical routing. Warnings
use the existing two-minute group wait. The critical expiry replaces the
renewal warning. Its warning recovery alone does not prove client updates.
Expiry comparisons use cert-manager metrics independently of the observer.
They cannot confirm the new certificate passed the observer checks. Check
the Job log before any refresh. Both delivery and evaluation depend on K3s.

To pause future jobs, set the CronJob's spec.suspend to true. Running jobs
finish independently. To resume, reapply the bundle with suspend set to false.

## Failure and timing

The issuer originally renewed every 60 days under a 90-day lifetime. In December
the broker and client Secrets still carried the July CA. Home Assistant stored
an inline copy and Frigate used a local file. Renewing the issuer alone left
both clients disconnected. Revision 4 expires 2027-02-14 at 05:19 UTC.

The issuer policy keeps the current signing key and sets 26280h (three years) with 2160h
(90 days) of renewal lead time for home-automation-ca. Changing duration can
trigger immediate reissuance. Prepare clients first. Keep existing broker and
client leaf lifetimes, and track Frigate's separate client certificate, due
2027-04-26. Updating trust does not renew that client identity.

## Revision 4 to 5 transition

On 2026-12-28 the duration change reconciled without immediate issuance.
Manual renewal issued revision 5, expiring 2029-12-27 21:09:12 UTC. The
public key stayed the same but the Subject Key Identifier changed. The
previous broker leaf referenced the old identifier. Both HA and the NVR
verified TLS with revision 4 or the ordered pair, and rejected revision 5
alone. The publisher Job `mqtt-trust-revision-5` started at 21:09:31 UTC
on December 28. Both attempts failed with SSLCertVerificationError before
publication. Its public ConfigMap and the monitoring baseline stayed on
revision 4. The subsequent `mqtt-trust-bridge-4-5` Job successfully
published the paired roots before broker renewal.

On 2026-12-28 the operator confirmed that no IoT devices had been
provisioned. There were no offline devices to migrate. Home Assistant,
Node-RED and Frigate were the complete MQTT client inventory. Provision
future devices with the current verified CA, not the retired revision 4.

The transition completed on 2026-12-28. The renewed Mosquitto certificate expires
2027-12-28 21:33:53 UTC. All three clients reauthenticated after the broker
restart. In-memory TLS checks using revision 5 alone passed on all three
clients and covered every DNS name in the server certificate.

The `mqtt-trust-finalize-5` Job published revision 5 alone and retained
the paired roots in previous.crt. All three active files matched the issued
CA. The broker accepted all three connections, and each camera produced
fresh recording segments. The monitoring baseline is 2029-12-27 21:09:12 UTC.

### Historical cutover sequence

The revision 4 to 5 bridge is disabled. Do not replay its one-off commands
for future renewals. If another issuer identifier changes, review the new
certificates and client inventory before designing the transition.

1. Before any broker change, inventory every TLS consumer, including
   Node-RED, embedded devices and offline clients. Verify a recovery path
   for the broker and each client. Do not assume automatic CA updates.
2. With deployment approval, update observer and publisher code, the HA
   helper ConfigMap and the targeted NVR helpers. Check the mounted code
   before running a one-off publisher Job with --bridge replacing --apply.
   Leave the scheduled command unchanged. Confirm ca.crt contains both
   roots and previous.crt retains revision 4. The revision field alone
   cannot distinguish the bridge from a finalized revision 5.
3. Check Node-RED after its automatic restart on publication. Run HA and
   NVR updates separately. Verify all three files, fresh TLS,
   recording switches, all feeds and segment processing. Migrate remaining
   consumers before proceeding. If a client rejects the pair, keep the
   broker unchanged and inspect its pending and rejected markers.
4. With separate approval renew mosquitto-tls. Its Secret triggers a broker
   restart. Verify each hostname and client with revision 5 alone and check
   reconnects. Stop if any fail. Keep the paired trust during recovery.
5. Only after verification run a one-off publisher with --finalize.
   Recheck all three clients after they adopt revision 5 alone. Finish before
   the old root expires. Update the observer baseline and expiry alert
   only after confirming all installed copies. Retire the temporary bridge
   code and rerun the observer and normal publisher.

### Node-RED recovery and verification

The enabled MQTT flow used an expired July 2026 CA from the client Secret.
Strict TLS from Node-RED passed with revision 4 and the paired roots but
failed with revision 5 alone. Before deploying the Node-RED values, confirm
mqtt-trust-public contains a working ca.crt. The projected mount requires
that key and preserves the existing client certificate and key paths.
No flow edits or credential changes are required to replace the CA.

Node-RED recovered on revision 4 before publication of the pair. The Recreate
strategy briefly stops all flows. The named ConfigMap watch requests a
restart on each publication because the MQTT connection caches TLS options.
Check that exactly one new pod becomes ready, that the mounted ca.crt matches
the published bytes, and that Mosquitto accepts a persistent Node-RED session.
Check for recurring reconnect errors after several retry intervals. Repeat
after bridge publication and finalization. A successful TLS probe alone
does not verify MQTT authentication. If a restart or reconnect fails, stop
the cutover and retain the last working trust bundle. Reverting to the
original Secret mount would restore the expired CA.

## Distribution implementation and rollout gates

The [staged distribution bundle](../deploy/mqtt-trust-distribution/) includes
the observer. Use that bundle instead of applying both variants. The publisher
is suspended by default. The feed, client installations and three-year CA
change are excluded. Obtain deployment approval separately for each stage.

### Publisher

Run these from the repository root after checking the Kubernetes context.
The new service account reuses the public read role and may get and patch
only the named public ConfigMap. The observer remains read-only.

```sh
kubectl apply --dry-run=server -k deploy/mqtt-trust-distribution
kubectl apply -k deploy/mqtt-trust-distribution
kubectl -n home-automation create job --from=cronjob/mqtt-trust-publisher mqtt-trust-bootstrap
kubectl -n home-automation logs job/mqtt-trust-bootstrap
```

Require a verified baseline on first publish. A different first revision
requires manual comparison with all three clients. Check the result against the
public CertificateRequest. Repeat with a distinct Job name and expect
`unchanged`. Recheck both service accounts, including negative checks for
Secret access, patching other ConfigMaps and changing workloads. A concurrent
ConfigMap edit must fail the resourceVersion check. The previous CA is retained
as previous.crt. Keep the CronJob suspended until the end-to-end test passes.

### Home Assistant

Create a separate read-only code mount. Do not let the publisher write to it.

```sh
kubectl -n home-automation create configmap mqtt-client-tools \
  --from-file=deploy/mqtt-trust-observer/observe.py \
  --from-file=deploy/mqtt-trust-distribution/client.py --dry-run=client -o yaml | kubectl apply -f -
```

The Helm values and source template include both read-only mounts from
home-assistant-values.patch.yaml. Create the helper ConfigMap and verify the
publisher's baseline before syncing the Home Assistant app. Both containers
use the same pinned 2026.12.3 digest. Schedule pod replacement separately.
Before reconfiguring the integration,
verify the public CA against the inline certificate. Copy the verified baseline
to /config/mqtt-trust/ca.crt on persistent storage. Select this absolute CA
file in MQTT, retain hostname verification and check the four switches. Run
`python3 -I -B /opt/vanlab-mqtt/client.py check` inside the pod.

The config-extra package loads an optional private directory on the PVC.
From deploy/mqtt-trust-distribution, validate the single file-backed entry
without exporting its ID. After activation approval, repeat with --install
after the quoted script argument and reload HA packages by restarting HA.

```sh
kubectl -n home-automation exec -i home-assistant-0 -c home-assistant -- \
  python3 -I -B -c "$(cat install-package.py)" < home-assistant-package.yaml
```

The installer removes the staging disable flag and refuses to overwrite a
different package. Disable the automation through HA to suspend it. Test
an unchanged baseline first and exercise success and rollback separately.
Confirmation checks the four switch states, an established broker socket and
a fresh TLS handshake. A leftover pending marker triggers restoration on the
next run. Check HA logs for failures. Traces are disabled to keep the entry
ID private. The observer cannot detect
all client failures.

### NVR

The NVR verified HTTPS to mqtt.fleet1.lan on 30443 using the independent
fleet1-lan-ca revision 1. Port 443 refused the connection. The optional
nvr-feed.yaml serves only the public CA. An HTTPS probe from the NVR reached
Traefik with a translated cluster address. An IP allowlist cannot distinguish
the NVR at this entry point. Require a dedicated client certificate for the
HTTPS hostname. The MQTT TCP listener remains on its own entry point.
See [Traefik client authentication](https://doc.traefik.io/traefik/reference/routing-configuration/http/tls/tls-options/).

Stage with `ansible-playbook -i hosts.ini playbooks/nvr/mqtt-trust.yml --check`
first. After approval, run without check mode to install the validation tools,
generate a three-year non-CA certificate on the NVR and enroll just its public
certificate in the immutable mqtt-feed-nvr-public Secret. Keep the key on the
NVR, separate from Frigate's MQTT credentials. The playbook refuses conflicting
identities. Review and schedule replacement before expiry. Rotation requires
a separately authorized trust change.

Apply `deploy/mqtt-trust-distribution/nvr-feed.yaml` after enrollment. Verify
the NVR GET returns the exact published revision. Test denial with no client
identity and with a different one. Check other paths, methods, direct service
access from a non-Traefik pod and a Host header that differs from TLS SNI.
Confirm the original MQTT port is still reachable and recording continues.
If any isolation check fails, leave the timer off and disable the feed route.

Use an isolated temporary copy to test restoration of an interrupted update.
Run the verifier without --apply and require an unchanged result.
Set mqtt_trust_timer_enabled=true
explicitly for validation at 04:15 NVR local time. Check the service journal.
Set mqtt_trust_apply_enabled=true on the targeted playbook only after
approval. Set it to false to return to validation. Omitting it preserves the
existing mode. Inspect any .rejected marker before retrying that revision.
After all three clients are ready, apply `kubectl apply -k deploy/mqtt-trust-enabled`
to enable daily publishing. Reapply the base mqtt-trust-distribution to
suspend publication. Suspension does not withdraw an already published CA.
On branch 068, preserve the issuer-based Ansible fix when merging branches.
Do not run the legacy full provisioning role against a refreshed client.

### Operational design

1. Run a daily K3s CronJob with overlap forbidden and a bounded timeout. Use
   a dedicated service account. Grant get on the named Certificate and get
   on CertificateRequests in cert-manager. No Secret, pod exec, deployment
   or node access. Resolve the current revision, check ownership against the
   Certificate UID and require Ready and Approved. Revision 4's public
   status.certificate matched the live issuer on December 28.
2. Accept exactly one currently valid self-signed CA with the expected subject,
   a pinned public key and a later expiry. Verify the signature and a fresh
   hostname-checked TLS handshake to Mosquitto. Identical content is a no-op.
   Reject key changes for separate manual rotation. Never disable TLS checks.
3. Patch only a dedicated pre-created ConfigMap in home-automation. Give the
   job get and patch on that name only. Exclude its generated data field from
   Argo reconciliation. Keep the previous good copy for rollback.
4. Home Assistant mounts the public bundle read-only as a directory. Configure
   MQTT once to use its absolute certificate file path. Test file support on
   the installed version. A local automation should reload only the MQTT entry
   after a validated file change and verify broker connectivity. Avoid any
   external HA admin token. Keep Helm values and their Ansible template aligned.
5. Serve only the public bundle through a private, client-authenticated HTTPS
   route using existing Traefik and a read-only static file server. Verify
   VLAN reachability and an independent HTTPS trust chain before enabling it.
   Do not rely on MQTT, NFS, the Mac or a public port for recovery.
6. An NVR systemd timer checks daily. Independently validate the candidate,
   including the pinned key, expiry and broker hostname. Stage on the same
   filesystem, atomically replace the CA only on change and restart Frigate
   once in a maintenance window. Check all four feeds, MQTT and segment
   processing. On failure restore the last working copy, retry the service
   once and alert. Suppress repeated restarts for a rejected revision.

## Rollout gates

- Test identical, malformed, stale, wrong-key and renewed certificates with
  fixtures. Prove read-only privileges using Kubernetes authorization checks.
- Run in observation mode and compare all three installed copies with the issuer.
  Track last successful poll and effective expiry per client. Alert after
  48 hours without a successful check, on a rejected revision and at 30 and
  7 days left. Reconcile the separate 068 NVR 21-day warning before rollout.
- Test Home Assistant reload and NVR rollback separately. Confirm all four
  recording switches and camera feeds. Never require motion on a quiet camera.
- Approve any new image, network rule, service account permissions, live
  reloads and CA lifetime change before rollout.
