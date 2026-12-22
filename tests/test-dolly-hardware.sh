#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "$0")/.."
exec nix --extra-experimental-features 'nix-command flakes' eval --json \
  .#nixosConfigurations --apply '
    hosts:
    let
      inherit (hosts) dolly;
      c = dolly.config;
      touchpad = builtins.fromJSON c.home-manager.users.sean.xdg.configFile."dms/config.d/touchpad.json".text;
      disk = c.disko.devices.disk.main.device;
    in
    assert c.networking.hostName == "dolly";
    assert dolly.lib.versions.majorMinor c.boot.kernelPackages.kernel.version == "7.3";
    assert dolly.lib.versions.majorMinor c.virtualisation.vmVariant.boot.kernelPackages.kernel.version == "7.3";
    assert disk == "/dev/disk/by-id/nvme-eui.ace42e006564da6a";
    assert disk != hosts.agent-host-2.config.disko.devices.disk.main.device;
    assert c.virtualisation.vmVariant.virtualisation.diskImage == "./dolly-btrfs.qcow2";
    assert c.disko.devices.disk.main.content.partitions.root.content.type == "btrfs";
    assert builtins.all (path: (builtins.getAttr path c.fileSystems).fsType == "btrfs")
      [ "/" "/home" "/nix" "/var/lib/incus" ];
    assert !c.boot.tmp.useTmpfs && !(c.fileSystems ? "/tmp");
    assert c.hardware.graphics.enable;
    assert touchpad.touchpadClickMethod == "clickfinger";
    assert !touchpad.touchpadTapToClick;
    assert touchpad.touchpadScrollFactor == 0.8;
    assert !(builtins.elem "nvidia" c.services.xserver.videoDrivers);
    assert !(c.specialisation ? travel);
    assert !(builtins.any (dolly.lib.hasPrefix "psmouse.synaptics_intertouch=") c.boot.kernelParams);
    true
  '
