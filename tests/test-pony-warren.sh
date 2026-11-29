#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "$0")"
nix --extra-experimental-features 'nix-command flakes' shell --impure --expr \
  '(builtins.getFlake (toString ../.)).nixosConfigurations.pony-warren.pkgs.python3.withPackages (ps: [ ps.pyyaml ])' \
  -c python3 -m unittest discover -s warren
exec nix --extra-experimental-features 'nix-command flakes' build \
  --impure --file pony-warren.nix --no-link --max-jobs 1 --cores 1 -L
