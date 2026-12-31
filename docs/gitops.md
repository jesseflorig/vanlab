# GitOps

ArgoCD backed by a self-hosted Gitea instance for fully declarative application delivery.

## Infrastructure vs Application Workloads

Not everything is ArgoCD-managed. The boundary is defined by bootstrap ordering — ArgoCD needs certain services running before it can sync anything.

**Ansible/Helm-managed (infrastructure) — never migrate to ArgoCD:**

| Service | Reason |
|---------|--------|
| Traefik | Ingress controller — must exist before any service is reachable |
| cert-manager | PKI — TLS certs must exist before services can come up |
| Longhorn | Storage — PVCs must exist before stateful workloads can start |
| Sealed Secrets | Secret controller — must exist before ArgoCD syncs encrypted secrets |
| Gitea | ArgoCD's source-of-truth — can't sync from Gitea if Gitea isn't running |
| ArgoCD | The GitOps controller itself |
| kube-prometheus-stack | Cluster observability infrastructure |

**ArgoCD-managed (application workloads) — all new apps go here:**

| ArgoCD App | Manifests | Description |
|------------|-----------|-------------|
| `static-site` | `manifests/static-site/` | fleet1.cloud landing page |
| `fvs-dashboard` | Gitea `gitadmin/fvs-dashboard.git`, root of `deploy` | Internal dashboard for fleet1.lan |
| `redirects` | `manifests/redirects/` | Wildcard subdomain → apex redirect |
| `home-automation-prereqs` | `manifests/home-automation/prereqs/` | Namespace, certs, SealedSecrets, ConfigMaps |
| `home-automation-apps` | `manifests/home-automation/apps/` | ArgoCD Applications for each HA service |

Rule of thumb: if the cluster can't function or recover without it, it's infrastructure. If it runs *on top of* the cluster, it belongs in `manifests/` under ArgoCD.

## Development Workflow

Gitea is authoritative. GitHub is a public copy of main. Review all outgoing commits for sensitive material before merging. Use a branch named `NNN-short-description` from current main.

1. Configure the local `gitea` SSH remote and an HTTPS Git credential helper for gitea.fleet1.lan. The PR commands use Python 3 and curl with trusted TLS. Clone the shared scripts beside this repository with `git clone -o gitea ssh://git@gitea.fleet1.lan:30022/gitadmin/repo-tools.git`. Change the push, merge and sync commands there.
2. Run `make pr` to push the current branch and open a Gitea PR. Review and approve it on Gitea.
3. Run `make merge` on the reviewed branch to merge on Gitea and run `make sync`. After a web merge, run `make sync` yourself from a clean checkout. Plain Git pulls have no publication side effects.
4. Run `make mirror-check` for a read-only comparison of local main and both live main commits. A mismatch or network failure returns a nonzero status.

Gitea checks new PRs for conflicts in the background. `make merge` polls
for readiness for up to 30 seconds and sends at most one merge request.
If the PR changes while waiting, review it again. If readiness times out,
check for conflicts with main before retrying.

After an HTTP refusal or connection failure, run `git fetch gitea` and
`git merge-base --is-ancestor <reviewed-commit> gitea/main`. If the commit
is already on main, run `make sync`. Otherwise inspect the PR and the
reported error before retrying. If the fetch failed, verify the PR on
Gitea before taking further action.

### Publishing main from your Mac

Use your existing SSH access to Gitea on port 30022 and the owner account on github.com. The GitHub publisher ruleset limits main updates to the owner. A separate history ruleset blocks force pushes and branch deletion for everyone. GitHub recognizes the account, so the owner must still avoid editing main through the web UI.

`make sync` verifies the configured Gitea tip against the canonical repository, switches to local main and fast-forwards it. If GitHub is behind, the command invokes the bare publisher on demand. It caches only objects fetched directly from Gitea main in the Git common directory under `vanlab-mirror.git`. It rejects a changed source tip or unproven ancestry, publishes only the verified commit to GitHub main and checks all three tips. The development checkout's direct-push guard stays in place.

If GitHub is unavailable, local main stays updated. Retry `make sync` after reconnecting, even if there is nothing new on Gitea. If either main has independent commits, inspect them before proceeding. Never force a sync. No timer, background runner or pull hook is involved.

### Dashboard releases

From a clean fvs-dashboard checkout, run `make sync` after a Gitea web merge.
`make merge` includes that step. The dashboard's Makefile tests and builds
main and publishes the generated site and Kubernetes resources to Gitea's
`deploy` branch. Argo CD watches that branch. GitHub mirrors main only.
Vanlab's own `make sync` does not publish dashboard assets.

Compare the Gitea deploy tip with the revision reported by
`kubectl -n argocd get application fvs-dashboard` using `-o yaml`.
Check for two available replicas on separate nodes and verify the page,
its hashed assets and live Prometheus queries over HTTPS. During staging
keep both hosts on static-site until the new service passes direct checks.
For cutover remove only fleet1.lan from the static-site Ingress.

To restore the placeholder, restore that host in the Vanlab manifest through
Gitea. For a dashboard regression, revert the source change in fvs-dashboard
and publish a fresh build. Keep generated history intact.

## First-time Bootstrap

```bash
# 1. Fill in Gitea and ArgoCD values in group_vars/all.yml
#    gitea_admin_username, gitea_admin_password, gitea_argocd_token,
#    argocd_admin_password_bcrypt

# 2. Deploy the full stack
ansible-playbook -i hosts.ini playbooks/cluster/services-deploy.yml

# 3. Access dashboards
#    https://gitea.fleet1.cloud  /  https://argocd.fleet1.cloud
```

## Registering a New Application

Add an entry to `argocd_apps` in `group_vars/all.yml`:

```yaml
argocd_apps:
  - name: my-service
    repo: gitadmin/vanlab.git
    path: manifests/my-service
    namespace: my-service
    revision: main
```

Then re-run the bootstrap role:

```bash
ansible-playbook -i hosts.ini playbooks/cluster/services-deploy.yml --tags argocd-bootstrap
```

## Rollback

ArgoCD continuously reconciles the cluster to match the desired state in Gitea. To roll back:

1. Revert the commit in Gitea (web UI or `git revert` + push)
2. ArgoCD detects the change and re-syncs within 3 minutes
3. Verify: `kubectl get applications -n argocd`

No direct `kubectl` intervention required — Git history is the source of truth.

## Smoke Test

```bash
ansible-playbook -i hosts.ini playbooks/cluster/argocd-smoke-test.yml
```
