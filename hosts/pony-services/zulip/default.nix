{ config, pkgs, ... }:
let
  upstream = pkgs.fetchurl {
    url = "https://raw.githubusercontent.com/zulip/docker-zulip/d149be31f9b7249cb2ee81af25abadf304db040b/compose.yaml";
    sha256 = "b427dab1592410397d7a7ee0c71cca8a2c683d441c779a6ddf64edb098acaac9";
  };
  credentials = config.sops.secrets.zulip-compose-env.path;
  compose = pkgs.writeShellScriptBin "pony-zulip-compose" ''
    exec ${pkgs.docker-compose}/bin/docker-compose \
      --project-name pony-zulip --env-file ${credentials} \
      -f ${upstream} -f ${./compose.override.yaml} -f ${./funnel.yaml} "$@"
  '';
in
{
  virtualisation.docker.enable = true;
  sops.secrets.zulip-compose-env = {
    sopsFile = ../../../secrets/pony-services/zulip.yaml;
    key = "compose_env";
    restartUnits = [ "pony-zulip.service" ];
  };

  environment.systemPackages = [ compose pkgs.age ];
  environment.etc."pony-zulip/zulip.yaml".source = config.sops.secrets.zulip-compose-env.sopsFile;
  environment.etc."pony-zulip/compose.yaml".source = upstream;
  environment.etc."pony-zulip/compose.override.yaml".source = ./compose.override.yaml;
  environment.etc."pony-zulip/funnel.yaml".source = ./funnel.yaml;

  systemd.services.pony-zulip = {
    description = "Zulip for Pony development agents";
    wantedBy = [ "multi-user.target" ];
    requires = [ "docker.service" ];
    wants = [ "network-online.target" ];
    after = [ "docker.service" "network-online.target" "sops-install-secrets.service" ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
      ExecStart = "${compose}/bin/pony-zulip-compose up -d --no-build --wait --wait-timeout 600";
      ExecStop = "${compose}/bin/pony-zulip-compose down";
      TimeoutStartSec = "30min";
      TimeoutStopSec = "5min";
      Restart = "on-failure";
      RestartSec = "30s";
    };
  };
}
