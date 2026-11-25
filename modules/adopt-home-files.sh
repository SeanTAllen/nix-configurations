#!/usr/bin/env bash
set -euo pipefail

cd -P -- "$HOME"
find "$1/" \( -type f -o -type l \) -printf '%P\0' |
  while IFS= read -r -d '' relative; do
    target="$PWD/$relative"
    if [[ ! -f "$target" || -L "$target" ]]; then
      continue
    fi
    parent=${target%/*}
    if [[ "$(cd -P -- "$parent" && printf '%s/' "$PWD")" != "$parent/" ]]; then
      continue
    fi
    base="$relative.hm-backup"
    backup="$base"
    number=0
    while [[ -e "$backup" || -L "$backup" || -e "$1/$backup" || -L "$1/$backup" ]]; do
      number=$((number + 1))
      backup="$base.$number"
    done
    mv --update=none-fail -T -- "$target" "$backup"
  done
