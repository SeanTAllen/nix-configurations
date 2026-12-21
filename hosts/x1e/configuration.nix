{
  imports = [
    ./hardware-configuration.nix
    ./intertouch.nix
    ./disk.nix
    ../../modules/workstation.nix
    ../../modules/nvidia.nix
  ];

  networking.hostName = "x1e";
  system.stateVersion = "26.11";
  virtualisation.vmVariant.virtualisation.diskImage = "./x1e-btrfs.qcow2";
}
