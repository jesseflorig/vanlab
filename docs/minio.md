# MinIO and Longhorn backups

Use this procedure for first installation or recovery. Check the current
Kubernetes context and existing buckets, policies, users and backup inventory
before making changes. A MinIO PVC on this cluster shares its failure domain.
Keep an independent recovery copy before destructive storage work.

## Bootstrap order

1. Prepare distinct root and Longhorn credentials in private inventory using
   [the example](../group_vars/example.all.yml). Keep credentials out of
   command arguments, shell history, logs and Git.
2. Run `ansible-playbook -i hosts.ini playbooks/utilities/seal-secrets.yml --tags minio`.
   Review the generated encrypted resources and publish through the
   [GitOps workflow](gitops.md#development-workflow). Register the MinIO
   prerequisites and application through Argo CD bootstrap if absent.
   Confirm both sync, the PVC binds and MinIO becomes ready.
3. Use an authenticated admin session on the private console or an existing
   protected `mc` alias. The console uses port 9001 behind Traefik. The S3
   API is cluster-local at `http://minio.minio.svc.cluster.local:9000`.
   For local administration forward only to loopback with
   `kubectl -n minio port-forward svc/minio 9000:9000`. Close it when done.
4. Create missing buckets `longhorn-backups` and `vanlab-archive`. With
   an admin alias named `vanlab-minio`, use the commands below. Inspect
   any existing policy before modifying it.

```sh
mc mb --ignore-existing vanlab-minio/longhorn-backups
mc mb --ignore-existing vanlab-minio/vanlab-archive
mc admin policy info vanlab-minio longhorn-backups-rw
```

5. Create the policy below if absent. Save the JSON locally and use
   `mc admin policy create vanlab-minio longhorn-backups-rw policy.json`.
   Provision the dedicated Longhorn identity with the scoped pair from
   inventory through the protected admin console. Attach only this policy.
   Never use the root pair for Longhorn.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {"Effect": "Allow", "Action": ["s3:ListBucket", "s3:GetBucketLocation"],
     "Resource": ["arn:aws:s3:::longhorn-backups"]},
    {"Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"],
     "Resource": ["arn:aws:s3:::longhorn-backups/*"]}
  ]
}
```

## Verify isolation before enabling backups

Using a separate scoped alias, list the backup bucket. With approval, write
and read back a uniquely named disposable object, then remove only that
object. Listing the archive bucket or all buckets must be denied. Stop on
unexpected access and review attached policies before proceeding.

Seal the scoped credentials again with `--tags longhorn-backup` for
`longhorn-system`. SealedSecrets are namespace-bound. Review and publish
the [backup target and recurring jobs](../manifests/longhorn-backup/)
through GitOps. Verify the default BackupTarget is available and uses
`s3://longhorn-backups@us-east-1/`. Check the PVC selection in
[label-pvcs.yml](../playbooks/utilities/label-pvcs.yml) before applying
the tier labels. Exclude MinIO's own volume to prevent recursive backups.

```sh
kubectl -n longhorn-system get backuptargets.longhorn.io,recurringjobs.longhorn.io
kubectl -n longhorn-system get backups.longhorn.io
```

Confirm a recent successful backup for each intended volume. Validate recovery
by restoring an approved test backup to a **new** volume and checking its
contents. A connected target alone cannot establish recoverability.
