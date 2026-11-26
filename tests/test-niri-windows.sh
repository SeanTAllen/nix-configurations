#!/usr/bin/env bash
set -Eeuo pipefail
trap 'echo "Assertion or setup failed at line $LINENO" >&2' ERR

helper=$(cd -- "$(dirname -- "$0")/../home" && pwd)/enable-dux-plugin.sh
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
export HOME="$scratch/home"
unset XDG_CONFIG_HOME
manifest=$scratch/plugin.json
printf '%s\n' '{"id":"niriWindows"}' > "$manifest"

update() {
  bash "$helper" "$manifest"
}

reject_update() {
  local status=0
  timeout 3 bash "$helper" "$manifest" 2>"$scratch/error" || status=$?
  [[ $status -ne 0 && $status -ne 124 && -s $scratch/error ]]
}

update
jq -e '. == {"niriWindows":{"enabled":true}}' "$HOME/.config/dms/plugin_settings.json" >/dev/null

export XDG_CONFIG_HOME="$scratch/other config"
settings=$XDG_CONFIG_HOME/dms/plugin_settings.json
printf '%s\n' '{"id":"picker.test"}' > "$manifest"
mkdir -p -- "$XDG_CONFIG_HOME/dms"
for original in '{"other":{"enabled":false}}' \
  '{"picker.test":{"trigger":"@"}}' \
  '{"picker.test":{"enabled":false,"trigger":"@"},"other":{"nested":[1,2]}}'; do
  printf '%s\n' "$original" > "$settings"
  ln "$settings" "$scratch/before"
  update
  jq -e --argjson old "$original" '. == ($old | .["picker.test"].enabled = true)' "$settings" >/dev/null
  cmp "$scratch/before" <(printf '%s\n' "$original")
  unlink "$scratch/before"
done

touch -d '2000-01-01 UTC' "$settings"
before=$(stat --format='%i:%y' "$settings")
cp "$settings" "$scratch/expected"
update
[[ $(stat --format='%i:%y' "$settings") == "$before" ]]
cmp "$settings" "$scratch/expected"

for invalid in '' '{' 'null' '[]' '{} {}' '{"other":NaN}' '{"other":01}' '{"picker.test":null}' '{"picker.test":"disabled"}'; do
  printf '%s' "$invalid" > "$settings"
  reject_update
  cmp "$settings" <(printf '%s' "$invalid")
done

printf '%s\n' '{}' > "$settings"
chmod 444 "$settings"
if [[ ! -w $settings ]]; then
  reject_update
  cmp "$settings" <(printf '%s\n' '{}')
fi
rm -- "$settings"
for target in "$scratch/existing" "$scratch/missing"; do
  ln -s "$target" "$settings"
  printf '%s\n' '{}' > "$scratch/existing"
  reject_update
  [[ $(readlink "$settings") == "$target" && ! -e $scratch/missing ]]
  cmp "$scratch/existing" <(printf '%s\n' '{}')
  unlink "$settings"
done
mkfifo "$settings"
reject_update
[[ -p $settings ]]
unlink "$settings"

for invalid in '{}' '{"id":""}' '{"id":["picker"]}' '{"id":"one"} {"id":"two"}'; do
  printf '%s' "$invalid" > "$manifest"
  if update; then exit 1; fi
done
shopt -s nullglob dotglob
entries=("$XDG_CONFIG_HOME"/dms/*)
[[ ${#entries[@]} == 0 ]]
