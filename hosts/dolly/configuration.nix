{
  imports = [
    ./hardware-configuration.nix
    ./disk.nix
    ../../modules/workstation.nix
  ];

  hardware.enableRedistributableFirmware = true;
  hardware.graphics.enable = true;
  boot.tmp.useTmpfs = false;
  networking.hostName = "dolly";
  system.stateVersion = "26.11";
  virtualisation.vmVariant.virtualisation.diskImage = "./dolly-btrfs.qcow2";
}
