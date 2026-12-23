#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "$0")/.."
exec nix --extra-experimental-features 'nix-command flakes' eval --json \
  .#nixosConfigurations --apply '
    hosts:
    let
      inherit (hosts) dolly;
      c = dolly.config;
      power = builtins.fromJSON c.home-manager.users.sean.xdg.configFile."dms/config.d/power.json".text;
      touchpad = builtins.fromJSON c.home-manager.users.sean.xdg.configFile."dms/config.d/touchpad.json".text;
      click = c.systemd.services.dolly-touchpad-click;
      checksClick = unit:
        let svc = unit.serviceConfig; in
        svc.Type == "oneshot" && svc.TimeoutStartSec == "5s" && !(svc.RemainAfterExit or false)
        && svc.NoNewPrivileges && svc.ProtectHome && svc.ProtectSystem == "strict"
        && dolly.lib.hasPrefix (toString dolly.pkgs.python3 + "/bin/python3 -ISB /nix/store/") svc.ExecStart
        && dolly.lib.hasSuffix "-click_force.py" svc.ExecStart;
      lines = dolly.lib.splitString "\n";
      clickRule = line: builtins.replaceStrings [ " " "\t" ] [ "" "" ] line ==
        "ACTION==\"add\",SUBSYSTEM==\"hidraw\",KERNELS==\"0018:2C2F:002D.*\",TAG+=\"systemd\",ENV{SYSTEMD_WANTS}+=\"dolly-touchpad-click@.service\"";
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
    assert c.services.power-profiles-daemon.enable;
    assert power.acProfileName == "1";
    assert power.batteryProfileName == "0";
    assert c.services.power-profiles-daemon.package.outPath != dolly.pkgs.power-profiles-daemon.outPath;
    assert builtins.elem "multi-user.target" click.wantedBy;
    assert checksClick click;
    assert checksClick c.systemd.services."dolly-touchpad-click@";
    assert builtins.elem (toString dolly.pkgs.systemd + "/bin/systemctl --no-block start dolly-touchpad-click.service")
      (lines c.powerManagement.resumeCommands);
    assert builtins.any clickRule (lines c.services.udev.extraRules);
    assert touchpad.touchpadClickMethod == "clickfinger";
    assert !touchpad.touchpadTapToClick;
    assert touchpad.touchpadScrollFactor == 0.8;
    assert !(builtins.elem "nvidia" c.services.xserver.videoDrivers);
    assert !(c.specialisation ? travel);
    assert !(builtins.any (dolly.lib.hasPrefix "psmouse.synaptics_intertouch=") c.boot.kernelParams);
    true
  '
