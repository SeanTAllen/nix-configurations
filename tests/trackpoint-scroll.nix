let
  dolly = (builtins.getFlake (toString ../.)).nixosConfigurations.dolly;
  inherit (dolly) pkgs;
in
assert dolly.config.systemd.services ? "trackpoint-scroll@";
pkgs.testers.runNixOSTest {
  name = "trackpoint-scroll";
  nodes.machine = {
    imports = [ ../modules/trackpoint-scroll ];
    services.udev.packages = [
      (pkgs.writeTextDir "lib/udev/rules.d/98-test-stick.rules" ''
        SUBSYSTEM=="input", KERNEL=="event*", ATTRS{name}=="Test built-in keyboard", OPTIONS+="link_priority=100", SYMLINK+="input/by-path/platform-i8042-serio-0-event-kbd"
        SUBSYSTEM=="input", KERNEL=="event*", ATTRS{name}=="Test built-in stick", ENV{ID_INTEGRATION}="internal"
        SUBSYSTEM=="input", KERNEL=="event*", ATTRS{name}=="Test external stick", ENV{ID_INTEGRATION}="external"
      '')
    ];
    environment.systemPackages = [ (pkgs.python3.withPackages (ps: [ ps.evdev ])) ];
  };
  testScript = ''
    from datetime import timedelta

    machine.wait_for_unit("multi-user.target")
    machine.succeed("python3 ${./check-trackpoint-scroll.py}", timeout=timedelta(seconds=40))
  '';
}
