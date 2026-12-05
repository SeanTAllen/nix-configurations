{ lib, pkgs, ... }:
let
  broker = pkgs.writeShellScript "zulip-enrollment-request" ''
    exec ${pkgs.python3}/bin/python3 -I ${./broker.py} "$@"
  '';
  register = pkgs.writeShellScriptBin "pony-zulip-register-environment" ''
    exec ${pkgs.python3}/bin/python3 -I ${./environment.py} register ${./wsl.pub}
  '';
  lookup = pkgs.writeShellScript "lookup-zulip-enrollment-key" ''
    exec ${pkgs.python3}/bin/python3 -I ${./environment.py} lookup ${./wsl.pub} ${broker} "$@"
  '';
  wslKey = lib.removeSuffix "\n" (builtins.readFile ./wsl.pub);
in
{
  environment.systemPackages = [ register ];
  environment.etc."ssh/lookup-zulip-enrollment-key" = {
    source = lookup;
    mode = "0555";
  };
  systemd.tmpfiles.rules = [
    "d /var/lib/zulip-enrollment 0711 sean users -"
    "d /run/zulip-enrollment 0700 zulip-enroll zulip-enroll -"
  ];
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
      AuthorizedKeysCommand /etc/ssh/lookup-zulip-enrollment-key %t %k
      AuthorizedKeysCommandUser nobody
      DisableForwarding yes
      PermitTTY no
      PermitUserRC no
      PermitTunnel no
    Match all
  '';
}
