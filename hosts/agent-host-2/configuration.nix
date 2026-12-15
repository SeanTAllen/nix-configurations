{
  imports = [
    ../x1e/hardware-configuration.nix
    (import ../../modules/agent-host {
      bridgeAddress = "10.82.0.1/24";
      guestMemory = "24GiB";
      guestDisk = "400GiB";
    })
  ];

  networking.hostName = "agent-host-2";
  disko.devices.disk.main.device = "/dev/disk/by-id/nvme-eui.8ce38e05004989c0";
  system.stateVersion = "26.11";

  services.logind.settings.Login = {
    HandleLidSwitch = "ignore";
    HandleLidSwitchExternalPower = "ignore";
    HandleLidSwitchDocked = "ignore";
  };

  boot.kernelModules = [ "thinkpad_acpi" ];
  systemd.services.battery-thresholds = {
    description = "Set the ThinkPad battery charge thresholds to 60% and 80%";
    wantedBy = [ "multi-user.target" ];
    after = [ "systemd-modules-load.service" ];
    # BAT0 can appear after the ThinkPad driver loads.
    startLimitIntervalSec = 60;
    startLimitBurst = 10;
    serviceConfig = {
      Type = "oneshot";
      WorkingDirectory = "/sys/class/power_supply/BAT0";
      Restart = "on-failure";
      RestartSec = 2;
    };
    script = ''
      # Keep the start threshold below the end threshold after each write.
      if (( $(<charge_control_start_threshold) >= 80 )); then
        echo 60 > charge_control_start_threshold
        echo 80 > charge_control_end_threshold
      else
        echo 80 > charge_control_end_threshold
        echo 60 > charge_control_start_threshold
      fi
      # The desktop power controls can leave charging disabled.
      echo auto > charge_behaviour
    '';
  };
}
