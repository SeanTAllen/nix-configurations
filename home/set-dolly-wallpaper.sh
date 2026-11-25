#!/usr/bin/env bash
set -euo pipefail

color=$1
state_dir=${XDG_STATE_HOME:-$HOME/.local/state}/dms
session=$state_dir/session.json
umask 077
mkdir -p -- "$state_dir"

if [[ -L $session || ( -e $session && ! -f $session ) ]]; then
  echo "Cannot update Dux wallpaper: $session is not a regular file" >&2
  exit 1
fi

if [[ -e $session ]]; then
  if [[ ! -w $session ]]; then
    echo "Cannot update Dux wallpaper: $session is read-only" >&2
    exit 1
  fi
  exec < "$session"
else
  exec <<< '{}'
fi
updated=$(mktemp -- "$state_dir/.wallpaper.XXXXXXXX")
trap 'rm -f -- "$updated"' EXIT
jq -s --arg color "$color" '
  if length == 1 and (.[0] | type == "object") then .[0]
  else error("expected one object in Dux session.json")
  end
  | if .wallpaperPath == $color then empty else .wallpaperPath = $color end
' > "$updated"
if [[ -s $updated ]]; then
  mv -T -- "$updated" "$session"
fi
