#!/usr/bin/env bash
set -euo pipefail

setting() {
  local value
  if value=$(git config --global --includes --get "$1"); then
    [[ $value == "$2" ]] && return 0
    echo "Existing $1 differs. Check your global Git configuration." >&2
    exit 1
  elif [[ $? != 1 ]]; then
    exit 1
  fi
  echo changed
  if [[ $mode == apply ]]; then
    git config --global "$1" "$2"
  fi
}
mode=$1
setting user.name 'Sean T. Allen'
setting user.email sean@seantallen.com
setting init.defaultBranch main
