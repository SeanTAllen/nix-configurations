#!/usr/bin/env bash
set -euo pipefail

mode=$1
base=$HOME/.local/share/agent-sync
for path in "$base" "$base/llm-skills" "$base/agent-skills"; do
  if [[ -L $path || $(realpath -m "$path") != "$path" ]]; then
    echo "Expected a real managed directory at $path." >&2
    exit 1
  fi
done
if [[ ! -e $base/claude && ! -L $base/claude ]]; then exit 0; fi
cd "$base"

if [[ -e agent-skills || -L agent-skills ]]; then
  echo "Both claude and agent-skills exist in $base. Resolve the conflict first." >&2
  exit 1
fi
if [[ $(pwd -P) != "$base" || -L claude || ! -d claude/.git || -L claude/.git ]]; then
  echo "Expected a standalone Git checkout at $base/claude." >&2
  exit 1
fi

export GIT_OPTIONAL_LOCKS=0
old=https://github.com/SeanTAllen/claude.git
new=https://github.com/SeanTAllen/agent-skills.git
if ! origin=$(git -C claude config --local --get-all remote.origin.url); then
  echo "Cannot read remote.origin.url in $base/claude. Check the Git origin." >&2
  exit 1
fi
effective=$(git -C claude remote get-url --all origin)
branch=$(git -C claude branch --show-current)
head=$(git -C claude rev-parse HEAD)
upstream=$(git -C claude rev-parse refs/remotes/origin/main)
changes=$(git -C claude status --porcelain --untracked-files=all --ignore-submodules=none)
if [[ ($origin != "$old" && $origin != "$new") || $effective != "$origin" ||
      $branch != main || $head != "$upstream" || -n $changes ]]; then
  echo "Expected the managed agent-skills repository at $base/claude on clean main at origin/main." >&2
  exit 1
fi

if [[ $mode == apply ]]; then
  if [[ $origin == "$old" ]]; then git -C claude remote set-url origin "$new"; fi
  mv -Tn claude agent-skills
  test ! -e claude
fi
echo changed
