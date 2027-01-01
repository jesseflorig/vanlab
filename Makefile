.PHONY: help shutdown shutdown-dry-run sync mirror-check feature-push pr merge

# Keep help first, so running make on its own never starts a shutdown.
help:
	@echo "make shutdown-dry-run  Check the rack shutdown without changing anything"
	@echo "make shutdown          Shut down the rack, after a typed confirmation"
	@echo "make pr                Push this branch and open a Gitea pull request"
	@echo "make merge             Merge the reviewed branch on Gitea, then sync"
	@echo "make sync              Update local main from Gitea and publish it to GitHub"
	@echo "make mirror-check      Compare main on this Mac, Gitea and GitHub"

shutdown:
	ansible-playbook -i hosts.ini playbooks/utilities/rack-shutdown.yml

shutdown-dry-run:
	ansible-playbook -i hosts.ini playbooks/utilities/rack-shutdown.yml --check

# Shared push, merge and sync commands.
MIRROR = public
REPO_TOOLS ?= ../repo-tools
ifeq ($(wildcard $(REPO_TOOLS)/workflow.mk),)
feature-push pr merge sync mirror-check:
	@echo "Clone gitadmin/repo-tools from Gitea beside this repository, or set REPO_TOOLS" >&2; exit 1
else
include $(REPO_TOOLS)/workflow.mk
endif
