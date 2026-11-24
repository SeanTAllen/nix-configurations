{
  networking.networkmanager.enable = true;
  users.users.sean.extraGroups = [ "networkmanager" ];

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
