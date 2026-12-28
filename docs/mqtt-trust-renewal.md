# Always-on MQTT trust renewal

Proposed for Vanlab on 2026-12-28. No live renewal or distribution change yet.

## Failure and timing

The issuer renews every 60 days under its current 90-day lifetime. In December
the broker and client Secrets still carried the July CA. Home Assistant stored
an inline copy and Frigate used a local file. Renewing the issuer alone left
both clients disconnected. The current copies expire 2027-02-14 at 05:19 UTC.
The next scheduled issuer renewal is 2027-01-15 at 05:19 UTC.

Keep the current signing key and propose 26280h (three years) with 2160h
(90 days) of renewal lead time for home-automation-ca. Changing duration can
trigger immediate reissuance. Prepare clients first. Keep existing broker and
client leaf lifetimes, and track Frigate's separate client certificate, due
2027-04-26. Updating trust does not renew that client identity.

## Distribution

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
5. Serve only the public bundle through a private, NVR-source-restricted HTTPS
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
- Run in observation mode and compare both installed copies with the issuer.
  Track last successful poll and effective expiry per client. Alert after
  48 hours without a successful check, on a rejected revision and at 30 and
  7 days left. Reconcile the separate 068 NVR 21-day warning before rollout.
- Test Home Assistant reload and NVR rollback separately. Confirm all four
  recording switches and camera feeds. Never require motion on a quiet camera.
- Approve any new image, network rule, service account permissions, live
  reloads and CA lifetime change before rollout. If rollout slips past
  January 15, refresh both clients from the renewed public CA before February 14.
