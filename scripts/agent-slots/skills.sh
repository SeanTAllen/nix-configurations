#!/usr/bin/env bash
set -euo pipefail
mode=$1
shift
policy=$1
required=$2
shift 2
[[ $mode == check || $mode == update ]]
[[ $policy == repair || $policy == protect ]]
[[ $required =~ ^[0-9a-f]{40}$ ]]
: "${1:?Missing skill repositories}"
base=$HOME/.local/share/agent-sync
if [[ $mode == check ]]; then
  export GIT_OPTIONAL_LOCKS=0
  if [[ ! -e $base ]]; then exit 0; fi
fi
cd "$base"
repos=()
declare -A targets

clean_main() {
  local repo=$1 branch changes
  local flags=(--porcelain --untracked-files=all --ignore-submodules=none)
  # The installers remove skills absent from their source checkout.
  local entries
  entries=$(git -C "$repo" ls-files -v)
  if [[ $entries =~ (^|$'\n')[^H] ]] ||
      [[ $(git -C "$repo" config --bool core.sparseCheckout) == true ]]; then
    echo "Expected a complete checkout with no hidden changes at $base/$repo." >&2
    exit 1
  fi
  branch=$(git -C "$repo" branch --show-current)
  changes=$(git -C "$repo" status "${flags[@]}")
  if [[ $branch != main || -n $changes ]]; then
    echo "Expected a clean managed checkout of $repo on main." >&2
    exit 1
  fi
}

require_missing() {
  local line dest
  while IFS= read -r line; do
    case "$line" in
      "  up to date:"*|[![:space:]]*|"") continue ;;
      "  copy: "*" -> "*|"  copy if available: "*" -> "*) dest=${line#* -> } ;;
      "  mkdir: "*|"  create settings: "*|"  create managed preferences: "*) dest=${line#*: } ;;
      *) dest= ;;
    esac
    if [[ $dest != "$HOME/"* || -e $dest || -L $dest ]]; then
      echo "Check local changes before applying skills: $line" >&2
      exit 1
    fi
  done
}

install_skills() (
  local repo=$1 action=$2 preview
  local args=(--claude --codex --antigravity)
  if [[ $repo == agent-skills ]]; then args+=(--profile pony); fi
  cd "$repo"
  preview=$(python3 install.py --dry-run "${args[@]}")
  if grep -E '(^  |: )skip [(]' <<< "$preview" >&2; then
    echo "Resolve conflicting files reported by $repo/install.py --dry-run" >&2
    exit 1
  elif (( $? != 1 )); then
    exit 1
  fi
  if [[ ( $preview != 'DRY RUN (no changes will be made)'$'\n'* ||
      $preview != *$'\n  '* ) ]]; then
    echo "Missing file report from $repo/install.py --dry-run" >&2
    exit 1
  fi
  if grep -Ev "^(  up to date:|[^ ]|$)" <<< "$preview"; then
    case $action in
      check)
        if [[ $policy == protect ]]; then require_missing <<< "$preview"; fi
        echo changed ;;
      protect) require_missing <<< "$preview" ;;
      update) echo changed; python3 install.py "${args[@]}" >/dev/null ;;
      verify) echo "$repo still has pending changes." >&2; exit 1 ;;
    esac
  elif (( $? != 1 )); then
    exit 1
  fi
)

if [[ $mode == update ]]; then
  if [[ $(pwd -P) != "$base" || -e claude || -L claude ]]; then
    echo "Check $base and complete guest provisioning before updating." >&2
    exit 1
  fi
  exec 9<.
  flock -n 9 || { echo "Another skill update is running." >&2; exit 1; }
fi
export GIT_TERMINAL_PROMPT=0 GIT_NO_REPLACE_OBJECTS=1

for spec in "$@"; do
  source=${spec%%=*}
  repo=${source#*/}
  if [[ $mode == check && ! -e $repo ]]; then continue; fi
  repos+=("$repo")
  targets[$repo]=${spec#*=}
  [[ ${targets[$repo]} =~ ^[0-9a-f]{40}$ ]]
  if [[ -L $repo || ! -d $repo/.git || -L $repo/.git ||
        $(git -C "$repo" rev-parse --show-toplevel) != "$base/$repo" ||
        $(git -C "$repo" config --local --get-all remote.origin.url) != "https://github.com/$source.git" ]]; then
    echo "Expected a standalone managed checkout of $source at $base/$repo with origin https://github.com/$source.git." >&2
    exit 1
  fi
  origin=$(git -C "$repo" remote get-url --all origin)
  if [[ $(git -C "$repo" rev-parse HEAD) != "${targets[$repo]}" ]]; then echo changed; fi
  clean_main "$repo"
  if [[ $mode == check ]] && ! git -C "$repo" diff --quiet origin/main HEAD --; then
    echo "Expected $base/$repo to match origin/main before preview." >&2
    exit 1
  fi
  if [[ $origin != "https://github.com/$source.git" ]]; then
    echo "Expected origin https://github.com/$source.git at $base/$repo." >&2
    exit 1
  fi
done

if [[ $mode == update ]]; then
  for repo in "${repos[@]}"; do
    git -C "$repo" fetch --quiet --no-tags --no-recurse-submodules --refmap= \
      origin refs/heads/main
    tip=${targets[$repo]}
    if [[ $(git -C "$repo" rev-parse FETCH_HEAD) != "$tip" ]]; then
      echo "$repo main changed during the update. Retry." >&2
      exit 1
    fi
    if ! git -C "$repo" merge-base --is-ancestor HEAD "$tip"; then
      echo "Cannot fast-forward $repo to $tip. Check for local commits." >&2
      exit 1
    fi
  done
  git -C agent-skills merge-base --is-ancestor "$required" "${targets[agent-skills]}" ||
    { echo "Cannot verify agent-skills history includes $required." >&2; exit 1; }
  if [[ $policy == protect ]]; then
    for repo in "${repos[@]}"; do install_skills "$repo" protect; done
  fi
  for repo in "${repos[@]}"; do
    git -C "$repo" merge --quiet --ff-only --no-overwrite-ignore "${targets[$repo]}"
    clean_main "$repo"
    if [[ $(git -C "$repo" rev-parse HEAD) != "${targets[$repo]}" ]]; then
      echo "Check $repo after the fast-forward." >&2
      exit 1
    fi
    git -C "$repo" update-ref refs/remotes/origin/main "${targets[$repo]}"
  done
fi

for repo in "${repos[@]}"; do install_skills "$repo" "$mode"; done
if [[ $mode == update ]]; then
  for repo in "${repos[@]}"; do install_skills "$repo" verify; done
fi
