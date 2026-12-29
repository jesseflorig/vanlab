# NVR journal ingestion

This directory is outside Argo CD discovery. Deployment needs separate approval.
The existing interactive Loki route and MQTT credentials stay unchanged.

The writer uses a dedicated three-year client certificate generated on the NVR.
Only its public certificate is pinned in the monitoring namespace. The private
key stays on the host, readable by root and the dedicated nvr-loki group.
Access depends on possession of the key. There is no source IP filter.
The route limits requests to one hostname, POST and the exact push path.
It does not inspect log contents or constrain the labels a compromised writer
could submit.

## Before rollout

1. Check for a conflicting hostname or TLSOption. Confirm the wildcard server
   certificate covers nvr-loki.fleet1.lan and the NVR resolves that name to the
   same Traefik address as the MQTT feed. Test port 30443 using the Fleet1 CA.
   Stop for review if a DNS or firewall change is needed.
2. Run `ansible-playbook -i hosts.ini playbooks/nvr/loki-identity.yml --check`
   then the same play without check mode. The play validates the existing public
   Fleet1 CA, generates a separate key pair and refuses to replace a differing pin.
   Check mode cannot verify a new key or the live pin.
3. Use `kubectl apply --dry-run=server -f deploy/nvr-loki/route.yaml`.
   After validation apply the same file without dry run. Confirm the controller
   loaded both objects without TLS conflicts.
4. From the NVR verify the TLS handshake fails without a certificate and with
   an unrelated test identity. With the writer identity verify GET on the push
   path and POST on a query path, a trailing slash and a suffix all fail.
   Reject redirects. Verify a valid synthetic POST returns 204. Confirm that
   interactive Loki still requires its existing login. Stop on any discrepancy.
5. Review the Alloy package source and check `dpkg --audit` before installation.
   Use the separate opt-in tag only.

```sh
ansible-playbook -i hosts.ini playbooks/nvr/nvr-provision.yml --tags nvr-logs \
  -e nvr_loki_push_url=https://nvr-loki.fleet1.lan:30443/loki/api/v1/push
```

The play sends a synthetic nvr-ingest-check entry before installing packages.
It validates the rendered configuration with Alloy before enabling the service.
Check for delivery errors and verify recent kernel and PID 1 messages in
Grafana with `{job="nvr-host"}`. Compare a known systemd event timestamp with
Loki within 60 seconds. An ordinary logger message is filtered out. Check
Frigate and NVR metrics again. The initial journal lookback is five minutes.

## Maintenance and rollback

Check expiry monthly with `openssl x509 -in /etc/vanlab-loki/writer.crt -noout -enddate`.
Start rotation at least 30 days before expiry. Use a second identity and a
separately named immutable public pin, temporarily trust both, verify the new
writer, then retire the old pin with approval. Rotation is manual.

For rollback stop and disable only the dedicated NVR Alloy service, then remove
the NVR IngressRoute before its TLSOption. Never remove the TLSOption first.
Retain the credentials for investigation unless compromised. Confirm the
interactive route, monitoring and Frigate remain healthy.
