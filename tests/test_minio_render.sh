#!/usr/bin/env bash
# Run from the repository root, or pipe the values to this script with "-".
set -euo pipefail
deployment=$(helm template minio minio --repo https://charts.min.io/ \
  --version 5.4.0 --namespace minio --show-only templates/deployment.yaml \
  -f "${1:-manifests/minio/minio-values.yaml}")
check() {
  grep -Eq "$1" <<<"$deployment" || { echo "Missing deployment setting $1" >&2; exit 1; }
}
check '^  replicas: 1$'
check '^    type: Recreate$'
check '^ +claimName: minio$'
check '^ +kubernetes\.io/arch: arm64 *$'
grep -Fq 'image: "docker.io/josenoriega/minio-minio:RELEASE.2024-12-18T13-15-44Z@sha256:dca4c608031e569387ebb9dbc5738542a4ddd68f57464c1f7ad5a2d31cefcb8d"' <<<"$deployment"
if grep -Eq 'kubernetes.io/hostname|rollingUpdate:' <<<"$deployment"; then
  echo "Unexpected hostname constraint or rolling update" >&2
  exit 1
fi
