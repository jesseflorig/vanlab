.PHONY: shutdown shutdown-dry-run sync mirror-check feature-push pr merge

shutdown:
	ansible-playbook -i hosts.ini playbooks/utilities/rack-shutdown.yml

shutdown-dry-run:
	ansible-playbook -i hosts.ini playbooks/utilities/rack-shutdown.yml --check

feature-push:
	@branch=$$(git symbolic-ref --short HEAD) && test "$$branch" != main && git push -u gitea "HEAD:refs/heads/$$branch"

pr: feature-push
	python3 scripts/gitea_pr.py create

merge:
	python3 scripts/gitea_pr.py merge
	$(MAKE) sync

sync:
	@test -z "$$(git status --porcelain)" || { echo "Clean the working tree first"; exit 1; }
	git fetch --no-tags gitea refs/heads/main:refs/remotes/gitea/main
	git merge-base --is-ancestor refs/heads/main refs/remotes/gitea/main
	git switch main
	git merge --ff-only refs/remotes/gitea/main
	@test "$$(git rev-parse HEAD)" = "$$(git rev-parse refs/remotes/gitea/main)"

mirror-check:
	bash scripts/mirror-main.sh check
