{ bridgeAddress, guestMemory, guestDisk }:
{ lib, pkgs, ... }:
let
  adminKey = lib.removeSuffix "\n" (builtins.readFile ./admin.pub);
  dollyKey = lib.removeSuffix "\n" (builtins.readFile ./dolly.pub);
in
{
  imports = [
    ./disk.nix
    ../host-ssh.nix
  ];

  networking.networkmanager.enable = true;
  networking.nftables.enable = true;
  services.tailscale.enable = true;
  boot.loader.systemd-boot.enable = true;
  boot.loader.efi.canTouchEfiVariables = true;
  nix.settings.experimental-features = [ "nix-command" "flakes" ];
  nix.gc = {
    automatic = true;
    dates = "weekly";
  };
  environment.systemPackages = [ pkgs.git pkgs.htop ];
  time.timeZone = "America/New_York";
  users.users.sean = {
    isNormalUser = true;
    uid = 1000;
    extraGroups = [ "wheel" "networkmanager" ];
    openssh.authorizedKeys.keys = [ adminKey dollyKey ];
  };

  networking.networkmanager.unmanaged = [ "interface-name:incusbr0" "interface-name:veth*" ];
  networking.firewall.interfaces.incusbr0 = {
    allowedUDPPorts = [ 53 67 ];
    allowedTCPPorts = [ 53 ];
  };

  virtualisation.incus = {
    enable = true;
    preseed = {
      networks = [{
        name = "incusbr0";
        type = "bridge";
        config = {
          "ipv4.address" = bridgeAddress;
          "ipv4.nat" = "true";
          "ipv6.address" = "none";
        };
      }];
      storage_pools = [{
        name = "default";
        driver = "btrfs";
        config.source = "/var/lib/incus/storage-pools/default";
      }];
      profiles = [{
        name = "default";
        config = {
          "boot.autostart" = "true";
          "limits.memory" = guestMemory;
          "cloud-init.user-data" = ''
            #cloud-config
            users:
              - name: sean
                uid: 1000
                shell: /bin/bash
                ssh_authorized_keys:
                  - ${adminKey}
            packages:
              - openssh-server
              - python3
            runcmd:
              - [systemctl, enable, --now, ssh]
          '';
        };
        devices = {
          eth0 = {
            type = "nic";
            network = "incusbr0";
            name = "eth0";
            "security.port_isolation" = "true";
          };
          root = {
            type = "disk";
            path = "/";
            pool = "default";
            size = guestDisk;
          };
        };
      }];
    };
  };
}
