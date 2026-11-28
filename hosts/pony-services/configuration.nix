{ lib, ... }:
{
  imports = [
    ./hardware-configuration.nix
    ./disk.nix
    ./zulip
    ./zulip/enrollment
    ./nightlies
    ../../modules/host-ssh.nix
  ];

  sops.age.sshKeyPaths = [ "/etc/ssh/ssh_host_ed25519_key" ];

  networking.hostName = "pony-services";
  networking.networkmanager.enable = true;
  networking.nftables.enable = true;
  services.tailscale.enable = true;

  boot.loader.systemd-boot.enable = true;
  boot.loader.efi.canTouchEfiVariables = true;
  nix.settings.experimental-features = [ "nix-command" "flakes" ];

  services.logind.settings.Login.HandleLidSwitchExternalPower = "ignore";
  services.logind.settings.Login.HandleLidSwitchDocked = "ignore";
  time.timeZone = "America/New_York";
  users.users.sean = {
    isNormalUser = true;
    openssh.authorizedKeys.keys = lib.splitString "\n"
      (lib.removeSuffix "\n" (builtins.readFile ./authorized_keys));
    uid = 1000;
    extraGroups = [ "wheel" "networkmanager" ];
  };

  system.stateVersion = "26.11";
}
