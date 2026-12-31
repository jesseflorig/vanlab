.PHONY: shutdown shutdown-dry-run sync mirror-check feature-push pr merge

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
