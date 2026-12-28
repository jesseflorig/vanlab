#!/usr/bin/env bash
set -euo pipefail
export GIT_TERMINAL_PROMPT=0
source_url=ssh://git@gitea.fleet1.lan:30022/gitadmin/vanlab.git
destination=git@github.com:jesseflorig/vanlab.git
ref=refs/heads/main

tip() {
    git ls-remote --exit-code --refs "$1" "$ref" | cut -f1
}

verify() {
    local expected=$1 source_tip public_tip
    source_tip=$(tip "$source_url")
    public_tip=$(tip "$destination")
    if [[ "$source_tip" != "$expected" || "$public_tip" != "$expected" ||
          $(git rev-parse "$ref") != "$expected" ]]; then
        echo "Expected $expected, Gitea $source_tip, GitHub $public_tip" >&2
        return 1
    fi
    echo "Local, Gitea and GitHub main match $expected"
}

publish() {
    local expected=$1 public_tip cache
    public_tip=$(tip "$destination")
    if [[ "$public_tip" != "$expected" ]]; then
        # Only objects obtained directly from the authoritative remote enter this repository.
        cache="$(git rev-parse --path-format=absolute --git-common-dir)/vanlab-mirror.git"
        git init -q --bare "$cache"
        git -C "$cache" fetch --no-tags "$source_url" "$ref"
        if [[ $(git -C "$cache" rev-parse FETCH_HEAD) != "$expected" ]]; then
            echo "Gitea changed during sync" >&2
            return 1
        fi
        git -C "$cache" merge-base --is-ancestor "$public_tip" "$expected" || {
            echo "Cannot prove a fast-forward. Inspect GitHub-only commits." >&2
            return 1
        }
        git -C "$cache" push --no-follow-tags "$destination" "$expected:$ref"
    fi
    verify "$expected"
}

sync_main() {
    local changes target
    changes=$(git status --porcelain)
    [[ -z "$changes" ]] || { echo "Clean the working tree first" >&2; exit 1; }
    git fetch --no-tags gitea "$ref:refs/remotes/gitea/main"
    target=$(git rev-parse refs/remotes/gitea/main)
    [[ $(tip "$source_url") == "$target" ]] || { echo "Check the Gitea remote" >&2; exit 1; }
    git merge-base --is-ancestor "$ref" "$target" || {
        echo "Local main has independent commits. Stopping before publication." >&2
        exit 1
    }
    git switch main
    git merge --ff-only "$target"
    [[ $(git rev-parse HEAD) == "$target" ]]
    trap 'echo "Local main updated. Mirror unverified. Resolve any error and retry make sync." >&2' EXIT
    publish "$target"
    trap - EXIT
}

case "${1:-}" in
    check) verify "$(git rev-parse "$ref")" ;;
    sync) sync_main ;;
    *) echo "Usage: mirror-main.sh check|sync" >&2; exit 2 ;;
esac
