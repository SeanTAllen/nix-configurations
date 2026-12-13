#!/usr/bin/env bash
set -euo pipefail
mode=$1
shift
: "${1:?Missing skill repositories}"
base=$HOME/.local/share/agent-sync
if [[ $mode == check && ! -e $base ]]; then exit 0; fi
cd "$base"
repos=()

for source in "$@"; do
  repo=${source#*/}
  if [[ $mode == check && ! -e $repo ]]; then continue; fi
  repos+=("$repo")
  origin=$(git -C "$repo" remote get-url origin)
  branch=$(git -C "$repo" branch --show-current)
  changes=$(git -C "$repo" status --porcelain --untracked-files=all)
  if [[ $origin != "https://github.com/$source.git" || $branch != main || -n $changes ]] ||
      ! git -C "$repo" diff --quiet origin/main HEAD --; then
    echo "Expected a clean managed checkout of $source on main." >&2
    exit 1
  fi
done

for repo in "${repos[@]}"; do
  args=(--claude --codex --antigravity)
  if [[ $repo == claude ]]; then args+=(--profile pony); fi
  (
    cd "$repo"
    preview=$(python3 install.py --dry-run "${args[@]}")
    if grep -Eq '(^  |: )skip [(]|^  replace (settings|managed preferences):' <<< "$preview"; then
      echo "Resolve conflicting files reported by $repo/install.py --dry-run" >&2
      exit 1
    fi
    if grep -Ev "^(  up to date:|[^ ]|$)" <<< "$preview"; then
      echo changed
      if [[ $mode == apply ]]; then
        python3 install.py "${args[@]}"
      fi
    fi
  )
done
