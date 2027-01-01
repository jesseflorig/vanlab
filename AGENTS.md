# Vanlab development guidelines

## Planning and documentation

- Read the relevant project notes in the shared Vault under `Projects/Vanlab/` when available. Start with `Spec.md` for scope and `Architecture.md` for design constraints. The repository must remain usable without Vault access.
- For substantial changes, agree on requirements and acceptance checks in the Vault. Record significant choices and alternatives in `Decision Log.md`. Routine maintenance can use the PR and tests directly.
- Keep implementation instructions and deployment checks beside the code or in `docs/`. After rollout, update the Vault baseline with dated evidence. Follow the Vault's project instructions. Keep private notes and credentials out of public commits.
- Choose the next unused three-digit branch number from Git history and current branches. No feature directory or generator is required.

## Implementation and validation

- Keep host and bootstrap changes reproducible and idempotent in Ansible. Use Argo CD for managed applications. See [GitOps](docs/gitops.md) for ownership and deployment order.
- Use private inventory and generated SealedSecrets. Follow [secret handling](docs/sealed-secrets.md). Preserve least privilege, TLS, internal service routing and explicit storage requirements.
- Check the relevant playbooks, rendered manifests and tests before publication. See [local checks](README.md#local-checks). Record what remains unverified. Obtain approval before live changes.

## File Editing

- Use `apply_patch` to edit existing files. Avoid shell substitutions and redirection for edits.
- If a patch fails, reread the relevant lines and retry with corrected context.
- Before editing any file, read the section you plan to change. Never edit from memory.

## Git Workflow

Gitea is authoritative. GitHub is a public copy of main. Treat everything merged to main, including the full commit history, as public. The `make` commands below come from the private `repo-tools` repository on Gitea. Clone it beside this one.

1. With a clean worktree, run `make sync` when publication is authorized. It switches to main, fast-forwards from Gitea and publishes that commit to GitHub. Use `make mirror-check` for a read-only comparison. Create a feature branch named `NNN-short-description` from current main.
2. Commit only on the feature branch. Review every outgoing commit for secrets and private data.
3. With explicit approval, use `make pr` to push the branch to Gitea and open its PR.
4. With explicit merge and publication approval, run `make merge` on the reviewed branch. It merges on Gitea and runs `make sync`.
5. If publication fails after merge, retry `make sync` as described in docs/gitops.md. Never bypass hooks, force push, or publish feature branches to GitHub.
6. After verifying a merge, delete its branch locally with `git branch -d` and on Gitea. No separate approval is needed. Stop if safe deletion fails or the branch has newer commits. Never delete `main`.
