{ pkgs, ... }:
{
  imports = [
    ./hardware-configuration.nix
    ./disk.nix
    ../../modules/workstation.nix
  ];

  hardware.enableRedistributableFirmware = true;
  hardware.graphics.enable = true;
  programs.niri.package = pkgs.callPackage ./touchpad { };
  boot.tmp.useTmpfs = false;
  environment.systemPackages = [ pkgs.htop ];
  networking.hostName = "dolly";
  system.stateVersion = "26.11";
  virtualisation.vmVariant.virtualisation.diskImage = "./dolly-btrfs.qcow2";
}
