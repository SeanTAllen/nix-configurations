{ pkgs, ... }:
let
  clickService = {
    description = "Set the built-in Sensel touchpad to a firm click";
    serviceConfig = {
      Type = "oneshot";
      ExecStart = "${pkgs.python3}/bin/python3 -ISB ${./touchpad/click_force.py}";
      TimeoutStartSec = "5s";
      NoNewPrivileges = true;
      ProtectHome = true;
      ProtectSystem = "strict";
    };
  };
in
{
  imports = [
    ./hardware-configuration.nix
    ./disk.nix
    ../../modules/workstation.nix
  ];

  hardware.enableRedistributableFirmware = true;
  hardware.graphics.enable = true;
  programs.niri.package = pkgs.callPackage ./touchpad { };

  # A new pad needs its own start even if the previous check is still running.
  services.udev.extraRules = ''
    ACTION=="add", SUBSYSTEM=="hidraw", KERNELS=="0018:2C2F:002D.*", TAG+="systemd", ENV{SYSTEMD_WANTS}+="dolly-touchpad-click@.service"
    SUBSYSTEM=="input", KERNEL=="event*", KERNELS=="0018:056A:53DD.*", ENV{ID_INPUT_TOUCHSCREEN}=="1", ENV{LIBINPUT_IGNORE_DEVICE}="1"
  '';
  systemd.services."dolly-touchpad-click@" = clickService;
  systemd.services.dolly-touchpad-click = clickService // {
    wantedBy = [ "multi-user.target" ];
  };
  powerManagement.resumeCommands = ''
    ${pkgs.systemd}/bin/systemctl --no-block start dolly-touchpad-click.service
  '';

  # Without a matching SoundWire machine driver, Dolly has only HDMI audio.
  boot.kernelPackages = pkgs.linuxPackages_7_3;
  boot.tmp.useTmpfs = false;
  environment.systemPackages = [ pkgs.htop ];
  networking.hostName = "dolly";
  system.stateVersion = "26.11";
  virtualisation.vmVariant.virtualisation.diskImage = "./dolly-btrfs.qcow2";
}
