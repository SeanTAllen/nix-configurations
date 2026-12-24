{ lib, pkgs, ... }:
let
  disableCustomWallpaperBlur = file: ''
    chmod u+w ${builtins.dirOf file}
    substituteInPlace ${file} \
      --replace-fail 'blurEnabled: true' 'blurEnabled: !root.hasCustomWallpaper'
  '';
in
{
  imports = [
    ./trackpoint-scroll
    ./power.nix
    ./laptop.nix
    ./host-ssh.nix
    ./fonts.nix
    ./desktop.nix
    ./incus.nix
    ./apps.nix
    ./snapshots.nix
    ./secrets.nix
  ];

  dolly.zulip.enable = true;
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
      chmod u+w ../quickshell/Modals ../quickshell/Modals/DLauncherV2 ../quickshell/Services
      patch -d .. -p1 --fuzz=0 < ${./dux-shortcut-labels.patch}
      patch -d .. -p1 --fuzz=0 < ${./dux-charging-paused.patch}
      patch -d .. -p1 --fuzz=0 < ${./dux-launcher-files.patch}
      substituteInPlace ../quickshell/Services/ClipboardService.qml \
        --replace-fail 'readonly property var terminalAppIds: [' \
                       'readonly property var terminalAppIds: ["herdr-app", '
    '' + disableCustomWallpaperBlur
      "../quickshell/Modules/Lock/LockScreenBackground.qml";
  });

  services.displayManager.dux-greeter.package = pkgs.dux-greeter.overrideAttrs (old: {
    postPatch = (old.postPatch or "") + disableCustomWallpaperBlur
      "quickshell/Modules/Greetd/GreeterContent.qml";
  });

  users.users.sean = {
    isNormalUser = true;
    uid = 1000;
    shell = pkgs.fish;
    extraGroups = [ "wheel" ];
  };

  virtualisation.vmVariant = {
    dolly.zulip.enable = lib.mkForce false;
    virtualisation.memorySize = 8192;
    virtualisation.cores = 8;
    virtualisation.diskSize = 40960;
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
    services.xserver.videoDrivers = pkgs.lib.mkForce [ "modesetting" ];
  };
}
