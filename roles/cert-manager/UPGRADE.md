# Vanlab cert-manager maintenance

The dedicated playbook upgrades one minor release per invocation on node3.
The [upstream upgrade guide](https://cert-manager.io/docs/installation/upgrade/)
recommends this sequence. The [supported releases table](https://cert-manager.io/docs/releases/)
includes Kubernetes 1.34 for the 1.21 line. Earlier stages are transitional.
Successful chart rendering does not prove controller compatibility or image availability.

## Before deployment

- Verify an accessible etcd snapshot and recovery plan for issuer and CA secrets.
  Keep secrets out of terminal output and Git. Helm rollback does not revert CRDs.
- Check the active Kubernetes context on node3, the existing Helm release and its
  empty user values. The playbook assumes externally managed CRDs and Helm defaults.
- Verify MinIO is ready on node4 and its standalone Application has no automated
  sync policy. Do not reapply the Application manifest during this window.
  Inspect other self-healing apps for live changes before Git becomes reachable.
- Verify image access for ARM64 nodes and review each intermediate release's upgrade notes.
  Check the exact target with Ansible check mode before each live stage.

## Stages

Use playbooks/cluster/cert-manager-upgrade.yml with cm_target set to the next
entry in roles/cert-manager/defaults/main.yml, beginning with v1.15.5.
Keep the general services deployment out of this maintenance procedure.
Stop on any failure. Check Helm history, controller readiness, webhook admission,
ClusterIssuer status and renewal events before advancing. If a release fails,
review CRD compatibility before considering rollback to the last deployed revision.
Never uninstall the release or delete CRDs to recover.

Before v1.18.6, explicitly preserve the current key reuse policy on device-ca,
fleet1-lan-ca and home-automation-ca in cert-manager. Verify the public CA
fingerprints remain unchanged. The [1.18 defaults](https://cert-manager.io/docs/releases/upgrading/upgrading-1.17-1.18/)
change key rotation and CertificateRequest history retention. Review leaf rotation
and retention with the operator before crossing this boundary.

## Renewal and handoff

Monitor the existing DNS-01 order as soon as cleanup resumes. If it remains
stale, inspect the reason before requesting fresh issuance. Do not remove
unrelated TXT records. Verify the served wildcard certificate and trusted Git
access on the internal port 30443, then recheck all Argo CD comparisons.
Restore MinIO automated sync with prune and selfHeal only after the desired
manifest supports a working image and safe placement. Verify MinIO readiness
and Longhorn backup target availability again.
