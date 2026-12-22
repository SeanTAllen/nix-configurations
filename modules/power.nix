{ pkgs, ... }:
let
  # Changes charging and the CPU power limit while the system runs, to keep
  # the draw under what a plane outlet allows.
  laptopPower = pkgs.writeShellScriptBin "laptop-power" ''
    set -eu
    bat=/sys/class/power_supply/BAT0
    rapl=/sys/class/powercap/intel-rapl:0
    case "''${1:-status}" in
      status)
        echo "battery:      $(cat $bat/capacity)% ($(cat $bat/status))"
        echo "charge limit: $(cat $bat/charge_control_end_threshold)%"
        echo "charging:     $(cat $bat/charge_behaviour)"
        echo "cpu limit:    $(( $(cat $rapl/constraint_0_power_limit_uw) / 1000000 )) W"
        ;;
      charge-limit)
        new_end=$2
        new_start=$(( new_end > 5 ? new_end - 5 : 0 ))
        # The firmware requires start < end at every step, so lower the start
        # first when moving down and raise the end first when moving up.
        if [ "$new_end" -lt "$(cat $bat/charge_control_start_threshold)" ]; then
          echo "$new_start" > $bat/charge_control_start_threshold
          echo "$new_end" > $bat/charge_control_end_threshold
        else
          echo "$new_end" > $bat/charge_control_end_threshold
          echo "$new_start" > $bat/charge_control_start_threshold
        fi
        ;;
      charging)
        case "$2" in
          off) echo inhibit-charge > $bat/charge_behaviour ;;
          on) echo auto > $bat/charge_behaviour ;;
          discharge) echo force-discharge > $bat/charge_behaviour ;;
          toggle)
            # Reading charge_behaviour lists every mode, with the current one
            # in brackets.
            if grep -q '\[inhibit-charge\]' $bat/charge_behaviour; then
              echo auto > $bat/charge_behaviour
              echo "charging on"
            else
              echo inhibit-charge > $bat/charge_behaviour
              echo "charging off"
            fi
            ;;
          *) echo "usage: laptop-power charging off|on|discharge|toggle" >&2; exit 1 ;;
        esac
        ;;
      cpu-limit)
        # Watts. A reboot restores the firmware's default.
        echo $(( $2 * 1000000 )) > $rapl/constraint_0_power_limit_uw
        ;;
      *)
        echo "usage: laptop-power [status | charge-limit PERCENT | charging off|on|discharge|toggle | cpu-limit WATTS]" >&2
        exit 1
        ;;
    esac
  '';
in
{
  services.power-profiles-daemon = {
    enable = true;
    package = pkgs.power-profiles-daemon.overrideAttrs (old: {
      patches = (old.patches or [ ]) ++ [
        (pkgs.fetchpatch {
          name = "power-profiles-daemon-handle-firmware-mode-changes.patch";
          url = "https://gitlab.freedesktop.org/upower/power-profiles-daemon/-/commit/5e18fc9a199ff15b003a546bd0ca339ba24b4364.patch";
          hash = "sha256-MKRvsAbpjgxJMyZjiS4b8QeCYmAcpmsv1+1sBv0dJVs=";
        })
      ];
    });
  };
  services.upower.enable = true;
  services.logind.settings.Login.HandleLidSwitch = "ignore";
  services.logind.settings.Login.HandleLidSwitchExternalPower = "ignore";

  environment.systemPackages = [
    laptopPower
    pkgs.powertop
  ];

  security.sudo.extraRules = [
    {
      users = [ "sean" ];
      commands = [
        {
          command = "/run/current-system/sw/bin/laptop-power";
          options = [ "NOPASSWD" ];
        }
      ];
    }
  ];
}
