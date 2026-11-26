#!/usr/bin/env bash
set -euo pipefail

plugin=$(jq -ser 'select(length == 1) | .[0].id | select(type == "string" and length > 0)' "$1")
config_dir=${XDG_CONFIG_HOME:-$HOME/.config}/dms
settings=$config_dir/plugin_settings.json
umask 077
mkdir -p -- "$config_dir"

if [[ -L $settings || ( -e $settings && ( ! -f $settings || ! -w $settings ) ) ]]; then
  echo "Cannot update Dux plugin settings at $settings" >&2
  exit 1
fi

if [[ -e $settings ]]; then
  json-glib-validate --strict -- "$settings"
  exec < "$settings"
else
  exec <<< '{}'
fi

updated=$(mktemp -- "$config_dir/.plugin-settings.XXXXXXXX")
trap 'rm -f -- "$updated"' EXIT
jq -s --arg plugin "$plugin" '
  if length == 1 and (.[0] | type == "object") then .[0]
  else error("expected one object in plugin_settings.json") end
  | if has($plugin) and (.[$plugin] | type != "object") then
      error("expected settings for " + $plugin + " to be an object")
    elif .[$plugin].enabled == true then empty
    else .[$plugin].enabled = true end
' > "$updated"
if [[ -s $updated ]]; then
  mv -T -- "$updated" "$settings"
fi
