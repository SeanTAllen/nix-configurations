let
  passThroughCV = modifier: {
    c = "M-${modifier}-c";
    v = "M-${modifier}-v";
  };
  launcherKey = "overload(meta, search)";
  keyboardSettings = modifiers: {
    global.overload_tap_timeout = 250;
    main = modifiers // { capslock = "overload(control, esc)"; };
    meta = {
      c = "C-insert";
      v = "S-insert";
    };
    "meta+shift" = passThroughCV "S";
    "meta+control" = passThroughCV "C";
    "meta+alt" = passThroughCV "A";
    "meta+altgr" = passThroughCV "G";
  };
in
{
  networking.networkmanager.enable = true;
  users.users.sean.extraGroups = [ "networkmanager" ];

  services.keyd = {
    enable = true;
    keyboards.default.settings = keyboardSettings { meta = launcherKey; };
    keyboards.builtin = {
      ids = [ "0001:0001:09b4e68d" ];
      settings = keyboardSettings {
        leftalt = launcherKey;
        leftmeta = "layer(alt)";
        rightmeta = launcherKey;
      };
    };
  };

  services.pipewire = {
    enable = true;
    # For programs that expect PulseAudio, Zoom among them.
    pulse.enable = true;
    alsa.enable = true;
  };

  hardware.bluetooth.enable = true;

  # Lenovo ships BIOS and firmware updates through fwupd: fwupdmgr update.
  services.fwupd.enable = true;

  services.printing.enable = true;
  # Finds network printers.
  services.avahi = {
    enable = true;
    nssmdns4 = true;
    openFirewall = true;
  };

  services.fprintd.enable = true;
}
