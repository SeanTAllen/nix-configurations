#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "$0")/.."
exec nix --extra-experimental-features 'nix-command flakes' eval --json \
  .#nixosConfigurations.dolly --apply '
    dolly:
    let
      sentinel = "psmouse.synaptics_intertouch_test=1";
      host = (dolly.extendModules {
        modules = [ { boot.kernelParams = [ sentinel ]; } ];
      }).config;
      check = name: config:
        let
          params = config.boot.kernelParams;
          intertouch = builtins.filter (dolly.lib.hasPrefix "psmouse.synaptics_intertouch=") params;
        in
        if intertouch != [ "psmouse.synaptics_intertouch=1" ] then
          throw (name + ": unexpected InterTouch parameters: " + builtins.toJSON intertouch)
        else if !(builtins.elem sentinel params) then
          throw (name + ": unrelated kernel parameter lost")
        else true;
    in
    builtins.mapAttrs check {
      default = host;
      travel = host.specialisation.travel.configuration;
      vm = host.virtualisation.vmVariant;
    }
  '
