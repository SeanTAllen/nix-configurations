{ pkgs, ... }:
let
  python = pkgs.python3.withPackages (ps: [ ps.evdev ]);
in
{
  hardware.uinput.enable = true;
  services.udev.extraRules = ''
    SUBSYSTEM=="input", KERNEL=="event*", ENV{ID_INPUT_POINTINGSTICK}=="1", ENV{ID_INTEGRATION}=="internal", ENV{ID_INPUT_TOUCHPAD}!="1", ENV{ID_INPUT_KEYBOARD}!="1", ENV{LIBINPUT_IGNORE_DEVICE}="1", TAG+="systemd", ENV{SYSTEMD_WANTS}+="trackpoint-scroll@%k.service"
  '';

  systemd.services."trackpoint-scroll@" = {
    description = "Scroll with the built-in pointing stick (%I)";
    bindsTo = [ "dev-input-%i.device" ];
    after = [ "dev-input-%i.device" ];
    serviceConfig = {
      ExecStart = "${python}/bin/python3 ${./scroll.py} /dev/input/%i";
      Restart = "on-failure";
      RestartSec = "3s";
      DynamicUser = true;
      User = "trackpoint-scroll";
      SupplementaryGroups = [ "input" "uinput" ];
      DevicePolicy = "closed";
      DeviceAllow = [ "/dev/input/%i r" "/dev/uinput rw" ];
      ProtectHome = true;
      RestrictAddressFamilies = [ "AF_UNIX" ];
    };
  };
}
