let
  flake = builtins.getFlake (toString ../..);
  dolly = flake.nixosConfigurations.dolly;
  inherit (dolly) pkgs;
  inherit (pkgs) lib;
  serverHost = flake.nixosConfigurations.pony-services;
  server = serverHost.config;
  isNightly = lib.hasPrefix "nightly-";
  nightlyHost = serverHost.extendModules {
    modules = [{
      systemd.units = lib.mkForce (lib.filterAttrs
        (name: unit: isNightly name || lib.any isNightly unit.aliases)
        server.systemd.units);
    }];
  };
  fileHash = builtins.hashFile "sha256";
  unitInputs = unit: {
    inherit (unit) enable wantedBy requiredBy upheldBy aliases overrideStrategy;
    definition = unit.unit.drvPath;
  };
  etcInputs = host: matches:
    let
      installed = lib.filter (entry: entry.enable && matches entry.target)
        (lib.attrValues host.config.environment.etc);
    in map (entry: {
      inherit (entry) target mode;
      source = if lib.isDerivation entry.source then entry.source.drvPath
               else if builtins.isPath entry.source then builtins.path { path = entry.source; }
               else entry.source;
    }) (lib.sort (a: b: a.target < b.target) installed);
  migration = ../../scripts/brave-migration;
in
{
  trackpoint-scroll = {
    vm = (import ../../tests/trackpoint-scroll.nix).drvPath;
    runner = fileHash ../../tests/test-trackpoint-scroll.sh;
  };
  incus-localhost = {
    vm = (import ../../tests/incus-localhost.nix).drvPath;
    runner = fileHash ../../tests/test-incus-localhost.sh;
  };
  host-ssh = {
    vm = (import ../../tests/host-ssh.nix).drvPath;
    runner = fileHash ../../tests/test-host-ssh.sh;
  };
  pony-warren = {
    vm = (import ../../tests/pony-warren.nix).drvPath;
    host = flake.nixosConfigurations.pony-warren.config.system.build.toplevel.drvPath;
    runner = fileHash ../../tests/test-pony-warren.sh;
    imageCleanupTests = fileHash ../../tests/warren/test_prune_images.py;
    lifecycleTests = fileHash ../../tests/warren/test_lifecycle.py;
    recipientTests = fileHash ../../tests/warren/test_recipients.py;
    recipients = fileHash ../../.sops.yaml;
  };
  zulip-secrets = {
    vm = (import ../../tests/zulip-secrets.nix).drvPath;
    runner = fileHash ../../tests/test-zulip-secrets.sh;
    recipients = fileHash ../../.sops.yaml;
    ciphertext = map (name: fileHash dolly.config.sops.secrets.${name}.sopsFile)
      [ "zuliprc" "zuliprc-seans-agent-bot" ];
  };
  nightly-workflows = {
    units = etcInputs nightlyHost (target:
      builtins.elem target [ "systemd" "systemd/system" "systemd/system/timers.target.wants" ]
      || lib.hasPrefix "systemd/system/nightly-" target
      || lib.hasPrefix "systemd/system/timers.target.wants/nightly-" target);
    runner = fileHash ../../tests/test-nightly-workflows.py;
    recipients = fileHash ../../.sops.yaml;
    ciphertext = fileHash server.sops.secrets.nightly-authorization.sopsFile;
  };
  zulip-compose = {
    unit = unitInputs server.systemd.units."pony-zulip.service";
    configured =
      let
        unit = server.systemd.services.pony-zulip;
        secret = server.sops.secrets.zulip-compose-env;
      in server.virtualisation.docker.enable
        && builtins.elem "multi-user.target" unit.wantedBy
        && builtins.elem "docker.service" unit.requires
        && builtins.elem "docker.service" unit.after
        && secret.key == "compose_env"
        && builtins.elem "pony-zulip.service" secret.restartUnits;
    compose = etcInputs serverHost (target: builtins.elem target [
      "pony-zulip" "pony-zulip/compose.yaml" "pony-zulip/compose.override.yaml" "pony-zulip/funnel.yaml"
    ]);
    tools = map (p: p.drvPath) [ pkgs.docker-compose pkgs.age ];
    enrollment = lib.fileset.toSource {
      root = ../..;
      fileset = lib.fileset.unions [
        ../../hosts/pony-services/zulip/enrollment/bootstrap.py
        ../../hosts/pony-services/zulip/enrollment/broker.py
        ../../tests/check-zulip-enrollment.py
      ];
    };
    runner = fileHash ../../tests/test-zulip-compose.sh;
    recipients = fileHash ../../.sops.yaml;
    ciphertext = fileHash server.sops.secrets.zulip-compose-env.sopsFile;
  };
  brave-migration = {
    tools = map (p: p.drvPath) [ pkgs.makeDBusConf pkgs.brave pkgs.age pkgs.python3 ];
    runtime = (import ../../scripts/brave-migration/settings-runtime.nix { inherit pkgs; }).drvPath;
    scripts = lib.fileset.toSource {
      root = migration;
      fileset = lib.fileset.unions [
        (lib.fileset.difference
          (lib.fileset.fileFilter (file: file.hasExt "py" || file.hasExt "nix") migration)
          (migration + "/tests"))
        (migration + "/tests/transfer.py")
      ];
    };
  };
}
