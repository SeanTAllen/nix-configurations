{
  imports = [ ./incus-browser.nix ./incus-localhost.nix ];

  virtualisation.incus.enable = true;
  # The NixOS Incus module refuses to run on iptables.
  networking.nftables.enable = true;
  # Containers get their addresses over DHCP on this bridge.
  networking.firewall.trustedInterfaces = [ "incusbr0" ];
  users.users.sean.extraGroups = [ "incus-admin" ];

  virtualisation.incus.preseed = {
    networks = [
      {
        name = "incusbr0";
        type = "bridge";
        config = {
          "ipv4.address" = "10.0.100.1/24";
          "ipv4.nat" = "true";
        };
      }
    ];
    storage_pools = [
      {
        name = "default";
        driver = "btrfs";
        config.source = "/var/lib/incus/storage-pools/default";
      }
    ];
    profiles = [
      {
        name = "default";
        devices = {
          eth0 = {
            name = "eth0";
            network = "incusbr0";
            type = "nic";
          };
          root = {
            path = "/";
            pool = "default";
            type = "disk";
          };
        };
      }
    ];
  };

  # Fixed container addresses, set in scripts/incus-setup.sh.
  networking.hosts = {
    "10.0.100.10" = [ "pony-dolly" ];
    "10.0.100.11" = [ "antithesis-dolly" ];
  };

  # Containers share the host's kernel, so this decides what perf can do
  # inside them. 1 lets users profile their own processes, kernel side
  # included.
  boot.kernel.sysctl."kernel.perf_event_paranoid" = 1;
}
