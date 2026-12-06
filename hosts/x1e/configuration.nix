{ lib, pkgs, ... }:
{
  imports = [
    ./hardware-configuration.nix
    ./intertouch.nix
    ../../modules/trackpoint-scroll
    ./disk.nix
    ../../modules/nvidia.nix
    ../../modules/power.nix
    ../../modules/laptop.nix
    ../../modules/host-ssh.nix
    ../../modules/fonts.nix
    ../../modules/desktop.nix
    ../../modules/incus.nix
    ../../modules/apps.nix
    ../../modules/snapshots.nix
    ../../modules/secrets.nix
  ];

  dolly.zulip.enable = true;
  networking.hostName = "dolly";
  time.timeZone = "America/New_York";
  i18n.defaultLocale = "en_US.UTF-8";

  boot.loader.systemd-boot.enable = true;
  boot.loader.efi.canTouchEfiVariables = true;

  nix.settings.experimental-features = [
    "nix-command"
    "flakes"
  ];

  programs.fish.enable = true;

  programs.dux-shell.package = pkgs.dux-shell.overrideAttrs (old: {
    postPatch = (old.postPatch or "") + ''
      chmod u+w ../quickshell/Modals
      patch -d .. -p1 --fuzz=0 < ${./dux-shortcut-labels.patch}
    '';
  });

  users.users.sean = {
    isNormalUser = true;
    uid = 1000;
    shell = pkgs.fish;
    extraGroups = [ "wheel" ];
  };

  # The NixOS release this machine was first installed with. It controls
  # defaults for stateful data such as database formats, so it stays at the
  # install-time value when the system is upgraded.
  system.stateVersion = "26.11";

  # The desktop VM used for testing on another machine (nixos-rebuild
  # build-vm). It has no NVIDIA card, so the VM drops the NVIDIA driver.
  virtualisation.vmVariant = {
    dolly.zulip.enable = lib.mkForce false;
    virtualisation.memorySize = 8192;
    virtualisation.cores = 8;
    virtualisation.diskSize = 40960;
    virtualisation.diskImage = "./x1e-btrfs.qcow2";
    virtualisation.useDefaultFilesystems = false;
    virtualisation.fileSystems."/" = {
      device = "/dev/disk/by-id/virtio-root";
      fsType = "btrfs";
      autoFormat = true;
    };
    virtualisation.qemu.options = [
      "-vga none"
      "-device virtio-vga-gl"
      "-display gtk,gl=on"
    ];
    hardware.nvidia.prime.offload.enable = pkgs.lib.mkForce false;
    services.xserver.videoDrivers = pkgs.lib.mkForce [ "modesetting" ];
  };
}
