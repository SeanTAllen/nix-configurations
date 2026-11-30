#!/usr/bin/env bash
set -eu

if [[ /proc/$PPID/exe -ef @out@/bin/.herdr-app-wrapped ]]; then
  printf -v hour '%(%H)T' -1
  if (( 10#$hour >= 22 || 10#$hour < 8 )); then
    exit 0
  fi
fi

entries=$PATH:
player_path=()
while [[ -n $entries ]]; do
  dir=${entries%%:*}
  entries=${entries#*:}
  if [[ ! ${dir:-.}/paplay -ef "$0" ]]; then
    player_path+=("$dir")
  fi
done
(( ${#player_path[@]} )) || exit 127
IFS=:
export PATH="${player_path[*]}"
exec paplay "$@"
