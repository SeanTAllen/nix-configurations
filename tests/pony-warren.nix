let
  flake = builtins.getFlake (toString ../.);
  host = flake.nixosConfigurations.pony-warren;
  inherit (host) pkgs;
  inherit (pkgs) lib;
  mount = host.config.fileSystems."/var/lib/incus";
  credentials = pkgs.runCommand "warren-test-credentials" {
    nativeBuildInputs = [ pkgs.age pkgs.sops ];
  } ''
    mkdir "$out"
    age-keygen -o "$out/key" 2>/dev/null
    printf '{"client_id":"test-client","client_secret":"test-secret"}' |
      sops encrypt --age "$(age-keygen -y "$out/key")" --input-type json --output-type yaml /dev/stdin > "$out/secrets.yaml"
  '';
  image = pkgs.runCommand "warren-test-container.tar.gz" {} ''
    mkdir -p rootfs/{bin,sbin,etc/ssh,usr/sbin,proc,sys,dev,tmp,run,home/pony}
    cp ${pkgs.pkgsStatic.busybox}/bin/busybox rootfs/bin/
    for name in sh ip sleep udhcpc cat mkdir chown seq mktemp rm mv chmod touch grep; do ln -s busybox rootfs/bin/$name; done
    printf 'root:x:0:0:root:/root:/bin/sh\npony:x:1000:1000::/home/pony:/bin/sh\n' > rootfs/etc/passwd
    printf 'root:x:0:\npony:x:1000:\n' > rootfs/etc/group
    printf '#!/bin/sh\ncat /etc/ssh/sshd_config\n' > rootfs/usr/sbin/sshd
    cat > rootfs/bin/rc-service <<'RELOAD'
    #!/bin/sh
    set -eu
    test "$1 $2" = "sshd reload"
    if [ ! -e /first-reload ]; then touch /first-reload; exit 1; fi
    cat /etc/ssh/sshd_config >/run/active-sshd-config
    RELOAD
    chmod +x rootfs/usr/sbin/sshd rootfs/bin/rc-service
    touch rootfs/etc/ssh/sshd_config
    cp ${../hosts/pony-warren/admin.pub} rootfs/etc/ssh/ssh_host_ed25519_key.pub
    cp ${./warren/vm-tailscale.sh} rootfs/bin/tailscale
    chmod +x rootfs/bin/tailscale
    cat > rootfs/sbin/init <<'INIT'
    #!/bin/sh
    export PATH=/bin
    chown 1000:1000 /home/pony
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
      flake.inputs.sops-nix.nixosModules.sops
      flake.inputs.disko.nixosModules.disko
    ];
    environment.etc."warren-test-key".source = "${credentials}/key";
    sops.age.keyFile = "/etc/warren-test-key";
    sops.secrets = lib.genAttrs [ "pony-warren/client_id" "pony-warren/client_secret" ]
      (_: { sopsFile = lib.mkForce "${credentials}/secrets.yaml"; });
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
    check_warren("${image}", "${./warren/vm_tailnet.py}", "${host.config.environment.etc."ssh/authorized_keys.d/sean".source}")
  '';
}
