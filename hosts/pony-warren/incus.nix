{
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
          "ipv4.address" = "10.77.0.1/24";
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
          };
        };
      }];
    };
  };
}
