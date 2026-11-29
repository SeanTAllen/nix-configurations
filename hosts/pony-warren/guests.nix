{ config, lib, pkgs, ... }:
let
  sources = pkgs.runCommand "pony-warren-lifecycle" {} ''
    mkdir -p "$out"
    cp ${./guests/lifecycle.py} "$out/lifecycle.py"
    cp ${./guests/install-keys.sh} "$out/install-keys.sh"
    cp ${./guests/prune_images.py} "$out/prune_images.py"
    cp ${./guests/tailnet.py} "$out/tailnet.py"
  '';
  manager = pkgs.writeShellScript "pony-warren-manager" ''
    export PATH=${lib.makeBinPath [ config.virtualisation.incus.package ]}
    exec ${pkgs.python3}/bin/python3 -Es ${sources}/lifecycle.py "$@"
  '';
  dispatch = pkgs.writeShellScript "pony-warren-command" ''
    exec /run/wrappers/bin/sudo -n -- ${manager} "$SSH_ORIGINAL_COMMAND"
  '';
  keys = lib.splitString "\n" (lib.removeSuffix "\n" (builtins.readFile ./guests/operators.pub));
in
{
  users.groups.warren-env = {};
  users.users.warren-env = {
    isSystemUser = true;
    group = "warren-env";
    shell = pkgs.bashInteractive;
    openssh.authorizedKeys.keys = map (key: "restrict ${key}") keys;
  };
  services.openssh.settings.AllowUsers = [ "warren-env" ];
  services.openssh.extraConfig = ''
    Match User warren-env
      ForceCommand ${dispatch}
      DisableForwarding yes
      PermitTTY no
      PermitUserRC no
    Match all
  '';
  security.sudo.extraRules = [{
    users = [ "warren-env" ];
    commands = [{ command = toString manager; options = [ "NOPASSWD" ]; }];
  }];
  systemd.services.pony-warren-registration-cleanup = {
    description = "Remove registrations left by interrupted guest enrollment";
    path = [ config.virtualisation.incus.package ];
    serviceConfig = {
      Type = "oneshot";
      UMask = "0077";
      WorkingDirectory = sources;
      ExecStart = ''${pkgs.python3}/bin/python3 -Es -c "import lifecycle; lifecycle.reconcile()"'';
    };
  };
  systemd.timers.pony-warren-registration-cleanup = {
    wantedBy = [ "timers.target" ];
    timerConfig = { OnBootSec = "5m"; OnUnitInactiveSec = "15m"; };
  };
  systemd.services.pony-warren-image-cleanup = {
    description = "Retire unused Pony development images";
    after = [ "incus.service" ];
    requires = [ "incus.service" ];
    path = [ config.virtualisation.incus.package ];
    serviceConfig = {
      Type = "oneshot";
      UMask = "0077";
      ExecStart = "${pkgs.python3}/bin/python3 -Es ${sources}/prune_images.py";
    };
  };
  systemd.timers.pony-warren-image-cleanup = {
    wantedBy = [ "timers.target" ];
    timerConfig = { OnCalendar = "daily"; Persistent = true; };
  };
  environment.etc."pony-warren/guest.keys".source = ./guests/operators.pub;
  systemd.tmpfiles.rules = [ "d /var/lib/pony-warren 0700 root root - -" ];
  sops.age.sshKeyPaths = [ "/etc/ssh/ssh_host_ed25519_key" ];
  sops.secrets = lib.genAttrs [ "pony-warren/client_id" "pony-warren/client_secret" ] (name: {
    key = lib.removePrefix "pony-warren/" name;
    sopsFile = ../../secrets/pony-warren/guest-lifecycle.yaml;
  });
}
