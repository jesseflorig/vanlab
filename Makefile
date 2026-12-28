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
	bash scripts/mirror-main.sh sync

mirror-check:
	bash scripts/mirror-main.sh check
