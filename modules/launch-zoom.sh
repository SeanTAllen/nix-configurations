property() {
  "${bus[@]}" --json=short call "$1" "$2" org.freedesktop.DBus.Properties Get ss "$3" "$4" 2>/dev/null
}

if (( $# == 0 )) && timeout 1s niri msg -j windows | jq -e 'type == "array" and all(.[]; .app_id != "zoom")' >/dev/null; then
  bus=(busctl --user --timeout=1s --auto-start=no)
  watcher=org.kde.StatusNotifierWatcher
  interface=org.kde.StatusNotifierItem
  while IFS= read -r item; do
    service=${item%%/*}
    path=/StatusNotifierItem
    if [[ $item == */* ]]; then
      path=/${item#*/}
    fi
    if property "$service" "$path" "$interface" Id |
      jq -e '.data[0].data == "zoom"' >/dev/null &&
      "${bus[@]}" call "$service" "$path" "$interface" Activate ii 0 0 >/dev/null 2>&1; then
      exit 0
    fi
  done < <(property "$watcher" /StatusNotifierWatcher "$watcher" RegisteredStatusNotifierItems |
    jq -r '.data[0].data[]')
fi

exec zoom "$@"
