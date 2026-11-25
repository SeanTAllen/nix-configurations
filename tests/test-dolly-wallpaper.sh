#!/usr/bin/env bash
set -euo pipefail
trap 'echo "Assertion or setup failed at line $LINENO" >&2' ERR

updater=$(cd -- "$(dirname -- "$0")/../home" && pwd)/set-dolly-wallpaper.sh
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
export HOME="$scratch/home"
unset XDG_STATE_HOME

update() {
  bash "$updater" '#001217'
}

reject_update() {
  if update 2>"$scratch/error"; then
    echo "Invalid session accepted at $session" >&2
    exit 1
  fi
  [[ -s $scratch/error ]]
}

update
jq -e '.wallpaperPath == "#001217"' "$HOME/.local/state/dms/session.json" >/dev/null

export XDG_STATE_HOME="$scratch/custom state"
session="$XDG_STATE_HOME/dms/session.json"
mkdir -p -- "$(dirname -- "$session")"
original='{"wallpaperPath":"previous","monitorWallpapers":{"HDMI-1":"photo"},"configVersion":7}'
printf '%s\n' "$original" > "$session"
ln "$session" "$scratch/before"
update
jq -e '.wallpaperPath == "#001217"' "$session" >/dev/null
jq -e --argjson original "$original" 'del(.wallpaperPath) == ($original | del(.wallpaperPath))' "$session" >/dev/null
cmp "$scratch/before" <(printf '%s\n' "$original")

touch -d '2000-01-01 UTC' "$session"
before=$(stat --format='%i:%y' "$session")
update
[[ $(stat --format='%i:%y' "$session") == "$before" ]]

for invalid in '' '{' null '{} {}'; do
  printf '%s' "$invalid" > "$session"
  reject_update
  cmp "$session" <(printf '%s' "$invalid")
done

printf '%s\n' "$original" > "$session"
chmod 444 "$session"
if [[ ! -w $session ]]; then
  reject_update
  [[ $(stat --format=%a "$session") == 444 ]]
  cmp "$session" <(printf '%s\n' "$original")
fi
chmod 200 "$session"
if [[ ! -r $session ]]; then
  reject_update
fi
chmod 600 "$session"
cmp "$session" <(printf '%s\n' "$original")

rm -- "$session"
ln -s "$scratch/before" "$session"
reject_update
[[ $(readlink "$session") == "$scratch/before" ]]
cmp "$scratch/before" <(printf '%s\n' "$original")

rm -- "$session"
ln -s "$scratch/missing" "$session"
reject_update
[[ $(readlink "$session") == "$scratch/missing" && ! -e $scratch/missing ]]

unlink "$session"
mkfifo "$session"
status=0
timeout 2 bash "$updater" '#001217' 2>"$scratch/error" || status=$?
[[ $status == 1 && -s $scratch/error && -p $session ]]

shopt -s dotglob
entries=("$XDG_STATE_HOME"/dms/*)
[[ ${#entries[@]} == 1 ]]
