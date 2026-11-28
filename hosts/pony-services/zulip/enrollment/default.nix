{ config, pkgs, ... }:
let
  secret = config.sops.secrets.zulip-enrollment-key;
  bootstrap = pkgs.writeShellScriptBin "pony-zulip-initialize-enrollment" ''
    set -eu
    exec /run/current-system/sw/bin/pony-zulip-compose exec -T -u zulip zulip \
      /home/zulip/deployments/current/manage.py shell -c "$(<${./bootstrap.py})" \
      < ${secret.path}
  '';
in
{
  imports = [ ./ssh.nix ];
  sops.secrets.zulip-enrollment-key = {
    sopsFile = ../../../../secrets/pony-services/enrollment.yaml;
    key = "issuer_key";
    owner = "zulip-enroll";
  };
  environment.systemPackages = [ bootstrap ];
}
