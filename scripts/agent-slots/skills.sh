#!/usr/bin/env bash
set -euo pipefail
mode=$1
shift
listener=
if [[ $mode == update && $1 == --with-listener ]]; then
  listener=${2:?Missing listener script}
  shift 2
fi
: "${1:?Missing skill repositories}"
base=$HOME/.local/share/agent-sync
if [[ $mode == check && ! -e $base ]]; then exit 0; fi
cd "$base"
repos=()
declare -A targets

clean_main() {
  local repo=$1 branch changes
  local flags=(--porcelain --untracked-files=all)
  if [[ $mode == update ]]; then
    flags+=(--ignore-submodules=none)
    # The installers remove skills absent from their source checkout.
    local entries
    entries=$(git -C "$repo" ls-files -v)
    if [[ $entries =~ (^|$'\n')[^H] ]] ||
        [[ $(git -C "$repo" config --bool core.sparseCheckout) == true ]]; then
      echo "Expected a complete checkout with no hidden changes at $base/$repo." >&2
      exit 1
    fi
  fi
  branch=$(git -C "$repo" branch --show-current)
  changes=$(git -C "$repo" status "${flags[@]}")
  if [[ $branch != main || -n $changes ]]; then
    echo "Expected a clean managed checkout of $repo on main." >&2
    exit 1
  fi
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
  if [[ $mode == update && ( $preview != 'DRY RUN (no changes will be made)'$'\n'* ||
      $preview != *$'\n  '* ) ]]; then
    echo "Missing file report from $repo/install.py --dry-run" >&2
    exit 1
  fi
  if grep -Ev "^(  up to date:|[^ ]|$)" <<< "$preview"; then
    case $action in
      check) echo changed ;;
      apply) echo changed; python3 install.py "${args[@]}" ;;
      update) python3 install.py "${args[@]}" >/dev/null ;;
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
  if [[ $listener ]]; then
    previous=$(python3 -c "$listener" start) || {
      status=$?
      echo "$previous"
      exit "$status"
    }
    changed=
  fi
  export GIT_TERMINAL_PROMPT=0 GIT_NO_REPLACE_OBJECTS=1
fi

for spec in "$@"; do
  source=${spec%%=*}
  repo=${source#*/}
  if [[ $mode == check && ! -e $repo ]]; then continue; fi
  repos+=("$repo")
  if [[ $mode == update ]]; then
    targets[$repo]=${spec#*=}
    if [[ -L $repo || ! -d $repo/.git || -L $repo/.git ||
          $(git -C "$repo" rev-parse --show-toplevel) != "$base/$repo" ||
          $(git -C "$repo" config --local --get-all remote.origin.url) != "https://github.com/$source.git" ]]; then
      echo "Expected a standalone managed checkout of $source at $base/$repo with origin https://github.com/$source.git." >&2
      exit 1
    fi
    origin=$(git -C "$repo" remote get-url --all origin)
  else
    origin=$(git -C "$repo" remote get-url origin)
    if ! git -C "$repo" diff --quiet origin/main HEAD --; then
      echo "Expected a clean managed checkout of $source on main." >&2
      exit 1
    fi
  fi
  clean_main "$repo"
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
  if [[ $listener ]]; then
    required=706dd6801ff78b8c8f2e98a778b419691a50de27
    git -C agent-skills merge-base --is-ancestor "$required" "${targets[agent-skills]}" ||
      { echo "Cannot verify agent-skills history includes $required." >&2; exit 1; }
    for repo in "${repos[@]}"; do
      install_skills "$repo" verify >&2
      head=$(git -C "$repo" rev-parse HEAD)
      if [[ $head != "${targets[$repo]}" ]]; then changed=yes; fi
    done
    python3 -c "$listener" prepare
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

if [[ $listener ]]; then
  python3 -c "$listener" activate "$previous" "$changed"
fi
