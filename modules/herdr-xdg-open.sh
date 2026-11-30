#!/usr/bin/env bash
set -eu

opener='@xdgOpen@'
if [[ $# -eq 1 && -S ${NIRI_SOCKET:-} && ${1,,} =~ ^https?:// ]]; then
  if '@niri@' msg version >/dev/null 2>&1; then
    exec '@niri@' msg action spawn -- "$opener" "$1"
  fi
fi
exec "$opener" "$@"
