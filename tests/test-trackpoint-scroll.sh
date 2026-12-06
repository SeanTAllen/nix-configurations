#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "$0")"
exec nix --extra-experimental-features 'nix-command flakes' build \
  --impure --file trackpoint-scroll.nix --no-link --max-jobs 1 --cores 1 -L
