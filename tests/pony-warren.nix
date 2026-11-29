let
  flake = builtins.getFlake (toString ../.);
  host = flake.nixosConfigurations.pony-warren;
  inherit (host) pkgs;
  inherit (pkgs) lib;
  mount = host.config.fileSystems."/var/lib/incus";
  image = pkgs.runCommand "warren-test-container.tar.gz" {} ''
    mkdir -p rootfs/{bin,sbin,etc,proc,sys,dev,tmp,run}
    cp ${pkgs.pkgsStatic.busybox}/bin/busybox rootfs/bin/
    for name in sh ip sleep udhcpc cat; do ln -s busybox rootfs/bin/$name; done
    cat > rootfs/sbin/init <<'INIT'
    #!/bin/sh
    export PATH=/bin
    ip link set eth0 up
    udhcpc -q -i eth0 -s /etc/lease
    exec sleep 86400
    INIT
    cat > rootfs/etc/lease <<'LEASE'
    #!/bin/sh
    case "$1" in
      bound|renew)
        ip addr add "$ip/$mask" dev "$interface"
        ip route replace default via "$router"
        echo "nameserver $dns" >/etc/resolv.conf ;;
    esac
    LEASE
    chmod 755 rootfs/sbin/init rootfs/etc/lease
    printf 'architecture: x86_64\ncreation_date: 1\n' >metadata.yaml
    tar -czf "$out" metadata.yaml rootfs
  '';
in
assert mount.fsType == "btrfs" && builtins.elem "subvol=/incus" mount.options;
pkgs.testers.runNixOSTest {
  name = "pony-warren";
  globalTimeout = 320;
  nodes.machine = { lib, ... }: {
    disabledModules = [ ../hosts/pony-warren/hardware-configuration.nix ];
    imports = [
      ../hosts/pony-warren/configuration.nix
      flake.inputs.disko.nixosModules.disko
    ];
    networking.hostName = lib.mkForce "pony-warren";
    virtualisation = {
      cores = 2;
      memorySize = 2048;
      emptyDiskImages = [ 2048 ];
      fileSystems."/var/lib/incus" = {
        device = "/dev/vdb";
        fsType = "btrfs";
        autoFormat = true;
      };
    };
    environment.systemPackages = [ pkgs.dig pkgs.netcat-openbsd pkgs.socat pkgs.jq ];
  };
  testScript = builtins.readFile ./pony-warren.py + ''
    check_warren("${image}", "${host.config.environment.etc."ssh/authorized_keys.d/sean".source}")
  '';
}
