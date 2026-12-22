set -euo pipefail

if (( $# )); then
  echo 'Usage: rebuild-dolly' >&2
  exit 2
fi

repo="$HOME/code/seantallen/nix-configurations"
if [[ ! -e "$repo/.git" ]]; then
  echo "Missing Git checkout: $repo" >&2
  exit 1
fi
cd "$repo"

local_vars=$(git rev-parse --local-env-vars)
while read -r key; do
  unset "$key"
done <<< "$local_vars"

require_clean_main() {
  local branch changes
  branch=$(git branch --show-current)
  changes=$(git status --porcelain --untracked-files=all --ignore-submodules=none)
  if [[ $branch != main || -n $changes ]]; then
    echo "Rebuild requires a clean main checkout: $repo" >&2
    exit 1
  fi
}

require_clean_main
git fetch origin refs/heads/main
target=$(git rev-parse --verify FETCH_HEAD)
git merge-base --is-ancestor HEAD "$target" || {
  status=$?
  if (( status == 1 )); then
    echo "Local main has commits outside origin/main in $repo. Check git status." >&2
  fi
  exit "$status"
}
git merge --ff-only --no-overwrite-ignore "$target"
require_clean_main
if [[ $(git rev-parse HEAD) != "$target" ]]; then
  echo "The checkout no longer matches the fetched commit in $repo." >&2
  exit 1
fi

exec sudo nixos-rebuild switch --flake .#dolly
