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
| `redirects` | `manifests/redirects/` | Wildcard subdomain → apex redirect |
| `home-automation-prereqs` | `manifests/home-automation/prereqs/` | Namespace, certs, SealedSecrets, ConfigMaps |
| `home-automation-apps` | `manifests/home-automation/apps/` | ArgoCD Applications for each HA service |

Rule of thumb: if the cluster can't function or recover without it, it's infrastructure. If it runs *on top of* the cluster, it belongs in `manifests/` under ArgoCD.

## Development Workflow

Gitea is authoritative. GitHub is a public copy of main. Review all outgoing commits for sensitive material before merging. Use a branch named `NNN-short-description` from current main.

1. Configure the local `gitea` SSH remote and an HTTPS Git credential helper for gitea.fleet1.lan. The PR commands use Python 3 and curl with trusted TLS.
2. Run `make pr` to push the current branch and open a Gitea PR. Review and approve it on Gitea.
3. Run `make merge` from the reviewed commit to merge on Gitea and update local main. If merged through the web UI, run `make sync` in a clean checkout. This fast-forwards from Gitea and leaves branch cleanup separate.
4. Run `make mirror-check` to compare live main commits. A mismatch or network failure returns a nonzero status.

### Public mirror worker (proposed, disabled)

GitHub main remains locked between manual updates. No automatic publication is configured. A lock blocks the worker too. Before enabling it, restrict main updates to a dedicated GitHub App and retain separate deletion and force-push protections. Give the worker read-only Gitea SSH access and short-lived GitHub repository contents write access. Pin the Gitea host key and configure HTTPS credentials outside the repository.

Run a reviewed, separately installed copy of `bash /path/to/mirror-main.sh publish` in a dedicated bare repository with Git and Bash. Use one timer instance, retry after outages and alert on failures. The script fetches only Gitea main and verifies fast-forward ancestry before publishing. It never checks out repository code. If histories diverge, stop and inspect GitHub-only commits before any further publication. Verify with `make mirror-check`.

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
