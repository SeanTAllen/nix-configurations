{ lib, pkgs, ... }:
let
  broker = pkgs.writeShellScript "zulip-enrollment-request" ''
    exec ${pkgs.python3}/bin/python3 -I ${./broker.py} "$@"
  '';
  wslKey = lib.removeSuffix "\n" (builtins.readFile ./wsl.pub);
in
{
  users.groups.zulip-enroll = {};
  users.users.zulip-enroll = {
    isSystemUser = true;
    group = "zulip-enroll";
    shell = pkgs.bash;
    openssh.authorizedKeys.keys = [
      ''restrict,command="${broker} wsl" ${wslKey}''
    ];
  };
  services.openssh.settings.AllowUsers = [ "zulip-enroll" ];
  services.openssh.extraConfig = ''
    Match User zulip-enroll
      DisableForwarding yes
      PermitTTY no
      PermitUserRC no
      PermitTunnel no
    Match all
  '';
}
