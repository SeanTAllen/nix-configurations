{ lib, pkgs, ... }:
{
  imports = [
    ./hardware-configuration.nix
    ./disk.nix
    ./incus.nix
    ./guests.nix
    ../../modules/host-ssh.nix
  ];

  networking.hostName = "pony-warren";
  networking.networkmanager.enable = true;
  networking.nftables.enable = true;
  services.tailscale.enable = true;

  boot.loader.systemd-boot.enable = true;
  boot.loader.efi.canTouchEfiVariables = true;
  nix.settings.experimental-features = [ "nix-command" "flakes" ];
  environment.systemPackages = [ pkgs.git ];
  time.timeZone = "America/New_York";
  users.users.sean = {
    isNormalUser = true;
    uid = 1000;
    extraGroups = [ "wheel" "networkmanager" ];
    openssh.authorizedKeys.keys = [ (lib.removeSuffix "\n" (builtins.readFile ./admin.pub)) ];
  };

  system.stateVersion = "26.11";
}
