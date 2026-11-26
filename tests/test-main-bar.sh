#!/usr/bin/env bash
set -euo pipefail
trap 'echo "Assertion or setup failed at line $LINENO" >&2' ERR

updater=$(cd -- "$(dirname -- "$0")/../home" && pwd)/set-main-bar.sh
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
export HOME="$scratch/home" XDG_CONFIG_HOME="$scratch/custom config"
export PATH="$scratch/bin:$PATH" BARS="$scratch/bars"
mkdir -p "$scratch/bin"
cat > "$scratch/bin/dms" <<'MOCK'
#!/usr/bin/env bash
set -eu
case "$*" in
  'ipc call settings get _hasLoaded')
    if [[ -e $BARS.loading ]]; then
      rm -- "$BARS.loading"
      echo false
    else
      echo "${LOADED:-true}"
    fi ;;
  'ipc call settings get _parseError') echo "${PARSE_ERROR:-false}" ;;
  'ipc call settings get barConfigs') cat "$BARS" ;;
  *) exit 2 ;;
esac
[[ $5 != "${FAILED_GETTER:-}" ]]
MOCK
printf '#!/bin/sh\nexit 0\n' > "$scratch/bin/sleep"
chmod +x "$scratch/bin/"{dms,sleep}

file="$XDG_CONFIG_HOME/dms/config.d/dolly-battery.json"
update() {
  bash "$updater"
}

reject_update() {
  if update 2>"$scratch/error"; then
    echo "Unexpectedly accepted $1" >&2
    exit 1
  fi
  cmp "$scratch/before" "$file"
  [[ -z $(find "$(dirname "$file")" -name '.battery.*' -print -quit) ]]
}

echo '[{"id":"dock","rightWidgets":["battery"]}]' > "$BARS"
update
[[ ! -e $file ]]
echo '[{"id":"default","rightWidgets":["clock"]}]' > "$BARS"
update
jq -e --slurpfile before "$BARS" \
  '.barConfigs == ($before[0] | .[0].surfaceColor = "default")' "$file" >/dev/null
echo '[{"id":"default","surfaceColor":"default","rightWidgets":["battery"]}]' > "$BARS"
touch "$BARS.loading"
update
jq -e '.barConfigs[0] | keys == ["id","rightWidgets","surfaceColor"] and .rightWidgets[0].id == "battery"' "$file" >/dev/null
[[ -w $file ]]

cat > "$BARS" <<'JSON'
[
  {
    "id": "default", "visible": false, "surfaceColor": "inverseSurface",
    "leftWidgets": ["apps", "battery"],
    "centerWidgets": [{"id":"battery","widgetId":"volume","label":"Battery","showBatteryPercent":false}, "clock"],
    "rightWidgets": ["cpu", {"widgetId":"battery","options":{"color":"blue"}}, {"id":"","widgetId":"battery"}, {"id":"volume","widgetId":"battery"}]
  },
  {"id":"dock","surfaceColor":"surfaceContainerHigh","rightWidgets":["battery",{"id":"volume","size":2}]}
]
JSON
echo '{"launcherEnterAction":"focus","barConfigs":[]}' > "$file"
update
jq -e --slurpfile before "$BARS" '
  def settings: {showBatteryPercent, showBatteryPercentOnlyOnBattery,
                 showBatteryPowerCharging, showBatteryPowerDischarging};
  (.barConfigs[0] | [.leftWidgets[1], .centerWidgets[0], .rightWidgets[1], .rightWidgets[2]]) as $targets
  | .launcherEnterAction == "focus"
  and (.barConfigs | del(.[0].leftWidgets[1], .[0].centerWidgets[0], .[0].rightWidgets[1], .[0].rightWidgets[2]))
    == ($before[0] | .[0].surfaceColor = "default"
        | del(.[0].leftWidgets[1], .[0].centerWidgets[0], .[0].rightWidgets[1], .[0].rightWidgets[2]))
  and ($targets | map(del(.showBatteryPercent, .showBatteryPercentOnlyOnBattery,
                              .showBatteryPowerCharging, .showBatteryPowerDischarging))
           == [{id:"battery"}, {id:"battery",widgetId:"volume",label:"Battery"}, {widgetId:"battery",options:{color:"blue"}}, {id:"",widgetId:"battery"}])
      and all($targets[]; settings == {showBatteryPercent:true, showBatteryPercentOnlyOnBattery:false,
                                       showBatteryPowerCharging:true, showBatteryPowerDischarging:true})
' "$file" >/dev/null

cp "$BARS" "$scratch/actionable"
jq '.barConfigs[0].surfaceColor = "inverseSurface"' "$file" > "$scratch/previous"
cp "$scratch/previous" "$file"
jq .barConfigs "$file" > "$BARS"
update
jq -e --slurpfile previous "$scratch/previous" \
  '. == ($previous[0] | .barConfigs[0].surfaceColor = "default")' "$file" >/dev/null

jq .barConfigs "$file" > "$BARS"
touch -d '2000-01-01 UTC' "$file"
cp "$file" "$scratch/before"
before=$(stat --format='%i:%y' "$file")
update
[[ $(stat --format='%i:%y' "$file") == "$before" ]]
cmp "$scratch/before" "$file"

cp "$scratch/actionable" "$BARS"
LOADED=false reject_update 'Dux still loading'
PARSE_ERROR=true reject_update 'Dux parse error'
grep -q 'parse' "$scratch/error"
later="$(dirname "$file")/user-bars.json"
jq '{barConfigs: .}' "$BARS" > "$later"
reject_update 'a later drop-in owns barConfigs'
grep -Fq "$later" "$scratch/error"
rm -- "$later"
for getter in _hasLoaded _parseError barConfigs; do
  FAILED_GETTER=$getter reject_update "failed $getter with valid stdout"
done
for invalid in '' '[' null '{}' '[] []'; do
  printf '%s' "$invalid" > "$BARS"
  reject_update "invalid barConfigs ($invalid)"
done

cp "$scratch/actionable" "$BARS"
for invalid in '' '{' null '[]' '{} {}'; do
  printf '%s' "$invalid" > "$file"
  cp "$file" "$scratch/before"
  reject_update "invalid existing drop-in ($invalid)"
done
echo '{"accentColor":"blue"}' > "$scratch/before"
cp "$scratch/before" "$file"
chmod 444 "$file"
if [[ ! -w $file ]]; then
  reject_update 'read-only drop-in'
fi
rm "$file"
cp "$scratch/before" "$scratch/target"
ln -s "$scratch/target" "$file"
reject_update 'symlinked drop-in'
[[ -L $file ]]

rm "$file"
mkfifo "$file"
status=0
timeout 2 bash "$updater" 2>"$scratch/error" || status=$?
[[ $status == 1 && -p $file ]]
