set -euo pipefail

for ((attempt = 0; attempt < 25; attempt++)); do
  loaded=$(dms ipc call settings get _hasLoaded)
  [[ $loaded == false ]] || break
  sleep 0.2
done
parse_error=$(dms ipc call settings get _parseError)
if [[ $loaded != true || $parse_error != false ]]; then
  echo "Cannot configure Main Bar: Dux settings loaded=$loaded, parse error=$parse_error" >&2
  exit 1
fi

dir=${XDG_CONFIG_HOME:-$HOME/.config}/dms/config.d
file=$dir/dolly-battery.json
umask 077
mkdir -p -- "$dir"
if [[ -L $file || ( -e $file && ( ! -f $file || ! -w $file ) ) ]]; then
  echo "Cannot update $file" >&2
  exit 1
fi

updated=$(mktemp -- "$dir/.battery.XXXXXXXX")
trap 'rm -f -- "$updated"' EXIT
if [[ -e $file ]]; then
  exec 3< "$file"
else
  exec 3<<< '{}'
fi

dms ipc call settings get barConfigs | jq -s --slurpfile previous /dev/fd/3 '
  def battery:
    if type == "string" then {id: .} else . end
    | . + {showBatteryPercent: true, showBatteryPercentOnlyOnBattery: false,
           showBatteryPowerCharging: true, showBatteryPowerDischarging: true};

  if length != 1 or (.[0] | type != "array") then error("expected Dux barConfigs") end
  | if ($previous | length != 1 or (.[0] | type != "object")) then error("expected one Dux settings object") end
  | .[0] as $bars
  | ($bars | map(if .id == "default" then
        .surfaceColor = "inverseSurface"
        | (.leftWidgets[]?, .centerWidgets[]?, .rightWidgets[]?)
        |= (if . == "battery" or (type == "object" and (if (.id // "") == "" then .widgetId else .id end) == "battery")
            then battery else . end)
      else . end)) as $updated
  | if $bars != $updated then $previous[0] + {barConfigs: $updated} else empty end
' > "$updated"
if [[ -s $updated ]]; then
  export LC_ALL=C
  for override in "$dir"/*.json; do
    [[ $override > $file && -f $override ]] || continue
    owns_bars=$(jq 'has("barConfigs")' "$override")
    if [[ $owns_bars == true ]]; then
      echo "Cannot configure Main Bar: $override overrides barConfigs in $file" >&2
      exit 1
    fi
  done
  mv -T -- "$updated" "$file"
fi
