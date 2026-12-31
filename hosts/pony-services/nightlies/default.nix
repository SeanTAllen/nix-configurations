{ config, lib, pkgs, ... }:
let
  schedules = {
    ponyc = "20:00";
    changelog-bot-action = "20:15";
    changelog-tool = "20:15";
    cloudsmith-uploader = "20:15";
    corral = "20:15";
    github-labeler = "20:15";
    ponyup = "20:15";
    release-notes-bot-action = "20:15";
    release-notes-reminder-bot-action = "20:15";
    repository-dispatch = "20:15";
  };
  dispatch = pkgs.writeShellScript "dispatch-pony-nightly" (builtins.readFile ./dispatch.sh);
in
{
  sops.secrets.nightly-authorization = {
    key = "authorization";
    sopsFile = ../../../secrets/pony-services/nightlies.yaml;
  };

  systemd.timers = lib.mapAttrs' (repo: time:
    lib.nameValuePair "nightly-${repo}" {
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnCalendar = "*-*-* ${time}:00 America/New_York";
        AccuracySec = "1s";
      };
    }
  ) schedules;

  systemd.services = lib.mapAttrs' (repo: _:
    lib.nameValuePair "nightly-${repo}" {
      description = "Dispatch the nightly workflow for ponylang/${repo}";
      wants = [ "network-online.target" ];
      after = [ "network-online.target" "sops-install-secrets.service" ];
      path = [ pkgs.curl ];
      serviceConfig = {
        Type = "oneshot";
        DynamicUser = true;
        LoadCredential = "authorization:${config.sops.secrets.nightly-authorization.path}";
        ExecStart = "${dispatch} ${repo}";
      };
    }
  ) schedules;
}
