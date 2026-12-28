#!/usr/bin/env bash
# Run publication in a dedicated bare repository with read-only source access.
set -euo pipefail
export GIT_TERMINAL_PROMPT=0
source_url=ssh://git@gitea.fleet1.lan:30022/gitadmin/vanlab.git
destination=https://github.com/jesseflorig/vanlab.git
ref=refs/heads/main

tip() {
    git ls-remote --exit-code --refs "$1" "$ref" | cut -f1
}

case "${1:-}" in
    check) ;;
    publish)
        [[ $(git rev-parse --is-bare-repository) == true ]] || {
            echo "Publication requires a dedicated bare mirror worker" >&2
            exit 2
        }
        ;;
    *) echo "Usage: mirror-main.sh check|publish" >&2; exit 2 ;;
esac

source_tip=$(tip "$source_url")
public_tip=$(tip "$destination")
if [[ "$public_tip" != "$source_tip" ]]; then
    echo "GitHub $public_tip differs from Gitea $source_tip" >&2
    [[ $1 == publish ]] || exit 1
    git fetch --no-tags "$source_url" "$ref"
    [[ $(git rev-parse FETCH_HEAD) == "$source_tip" ]] || exit 1
    git merge-base --is-ancestor "$public_tip" "$source_tip" || {
        echo "Cannot prove fast-forward. Inspect both histories." >&2
        exit 1
    }
    git -c push.followTags=false push --no-follow-tags "$destination" "$source_tip:$ref"
    [[ $(tip "$destination") == "$source_tip" && $(tip "$source_url") == "$source_tip" ]] || exit 1
fi
echo "Both main refs match $source_tip"
