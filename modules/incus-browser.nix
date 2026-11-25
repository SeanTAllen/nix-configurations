{ lib, pkgs, ... }:
let
  python = pkgs.python3.withPackages (ps: [ ps.pydantic-core ]);
  profiles = {
    pony = "Pony";
    antithesis = "Antithesis";
  };
in
{
  virtualisation.incus.preseed.profiles = lib.mapAttrsToList (name: _: {
    name = "${name}-browser";
    devices.browser = {
      type = "proxy";
      bind = "instance";
      listen = "unix:/run/host-browser.sock";
      connect = "unix:/run/user/1000/incus-browser-${name}.sock";
      uid = "1000";
      gid = "1000";
      mode = "0600";
      "security.uid" = "1000";
      "security.gid" = "1000";
    };
  }) profiles;

  home-manager.users.sean.systemd.user = {
    sockets = lib.mapAttrs' (name: _: lib.nameValuePair "incus-browser-${name}" {
      Unit = {
        Description = "Browser requests from ${name}-dolly";
        PartOf = [ "graphical-session.target" ];
      };
      Socket = {
        ListenStream = "%t/incus-browser-${name}.sock";
        Accept = true;
        SocketMode = "0600";
        MaxConnections = 8;
      };
      Install.WantedBy = [ "graphical-session.target" ];
    }) profiles;

    services = lib.mapAttrs' (name: profile: lib.nameValuePair "incus-browser-${name}@" {
      Unit = {
        Description = "Open a link in the ${profile} Brave profile";
        CollectMode = "inactive-or-failed";
      };
      Service = {
        ExecStart = "${python}/bin/python3 ${./open-container-url.py} ${profile} ${pkgs.niri}/bin/niri ${pkgs.brave}/bin/brave";
        StandardInput = "socket";
        StandardOutput = "socket";
        RuntimeMaxSec = 8;
      };
    }) profiles;
  };
}
