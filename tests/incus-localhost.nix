let
  dolly = (builtins.getFlake (toString ../.)).nixosConfigurations.dolly;
  inherit (dolly) pkgs;
  image = pkgs.runCommand "localhost-test-container.tar.gz" {} ''
    mkdir -p rootfs/{bin,sbin,etc,proc,sys,dev,tmp,run}
    cp ${pkgs.pkgsStatic.busybox}/bin/busybox rootfs/bin/
    for name in sh ip sleep; do ln -s busybox rootfs/bin/$name; done
    cat > rootfs/sbin/init <<'INIT'
    #!/bin/sh
    /bin/ip link set lo up
    exec /bin/sleep 86400
    INIT
    chmod 755 rootfs/sbin/init
    printf 'architecture: x86_64\ncreation_date: 1\n' >metadata.yaml
    tar -czf "$out" metadata.yaml rootfs
  '';
in
assert dolly.config.systemd.services ? incus-localhost;
pkgs.testers.runNixOSTest {
  name = "incus-localhost";
  globalTimeout = 180;
  nodes.machine = {
    imports = [ ../modules/incus-localhost.nix ];
    networking.nftables.enable = true;
    virtualisation = {
      cores = 2;
      memorySize = 2048;
      incus = {
        enable = true;
        preseed = {
          storage_pools = [ { name = "default"; driver = "dir"; } ];
          profiles = [ {
            name = "default";
            devices.root = { type = "disk"; pool = "default"; path = "/"; };
          } ];
        };
      };
    };
    environment.systemPackages = [ pkgs.python3 ];
  };
  testScript = ''
    from datetime import timedelta

    machine.wait_for_unit("multi-user.target")
    machine.wait_for_unit("incus-localhost.service")
    machine.succeed("incus image import ${image} --alias fixture")
    machine.succeed("python3 ${./check-incus-localhost.py} ${pkgs.docker.moby}/libexec/docker/docker-proxy", timeout=timedelta(seconds=120))
  '';
}
