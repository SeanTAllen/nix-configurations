#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "$0")/.."
exec nix --extra-experimental-features 'nix-command flakes' eval --json \
  .#nixosConfigurations --apply '
    hosts:
    let
      inherit (hosts) dolly x1e;
      c = dolly.config;
      x = x1e.config;
      disk = cfg: cfg.disko.devices.disk.main.device;
      image = cfg: cfg.virtualisation.vmVariant.virtualisation.diskImage;
    in
    assert c.networking.hostName == "dolly" && x.networking.hostName == "x1e";
    assert disk c == "/dev/disk/by-id/nvme-eui.ace42e006564da6a";
    assert disk x == disk hosts.agent-host-2.config;
    assert disk c != disk x;
    assert image c == "./dolly-btrfs.qcow2";
    assert image x == "./x1e-btrfs.qcow2";
    assert x.hardware.nvidia.prime.offload.enable;
    assert !x.specialisation.travel.configuration.hardware.nvidia.prime.offload.enable;
    assert !x.virtualisation.vmVariant.hardware.nvidia.prime.offload.enable;
    assert c.disko.devices.disk.main.content.partitions.root.content.type == "btrfs";
    assert builtins.all (path: (builtins.getAttr path c.fileSystems).fsType == "btrfs")
      [ "/" "/home" "/nix" "/var/lib/incus" ];
    assert !c.boot.tmp.useTmpfs && !(c.fileSystems ? "/tmp");
    assert c.hardware.graphics.enable;
    assert !(builtins.elem "nvidia" c.services.xserver.videoDrivers);
    assert !(c.specialisation ? travel);
    assert !(builtins.any (dolly.lib.hasPrefix "psmouse.synaptics_intertouch=") c.boot.kernelParams);
    true
  '
