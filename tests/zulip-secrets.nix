let
  flake = builtins.getFlake (toString ../.);
  inherit (flake.nixosConfigurations) dolly x1e;
  inherit (dolly) pkgs;
  excludesSecrets = vm:
    !vm.dolly.zulip.enable && !(vm.sops.secrets ? zuliprc)
    && !(vm.sops.secrets ? zuliprc-seans-agent-bot)
    && !(vm.home-manager.users.sean.home.activation ? linkZulipFiles)
    && !(vm.home-manager.users.sean.home.activation ? checkZulipFiles)
    && !(vm.systemd.services ? pony-zulip)
    && !(builtins.any (profile: profile.name == "pony-zulip") vm.virtualisation.incus.preseed.profiles);
  enabled = cfg: cfg.dolly.zulip.enable && cfg.sops.secrets ? zuliprc
    && cfg.sops.secrets ? zuliprc-seans-agent-bot;
  incusFixture = pkgs.writeShellScriptBin "incus" ''
    echo "$*" >> /run/incus-calls
    case "$1 $2" in
      'profile list') cat /run/incus-profiles ;;
      'list ^pony-dolly$') cat /run/incus-pony ;;
    esac
  '';
  productionProfile = pkgs.lib.findFirst (p: p.name == "pony-zulip") null
    dolly.config.virtualisation.incus.preseed.profiles;
  fixtures = pkgs.runCommand "zulip-test-fixtures" {
    nativeBuildInputs = [ pkgs.age pkgs.sops ];
  } ''
    mkdir "$out"
    age-keygen -o "$out/key" 2>/dev/null
    public=$(age-keygen -y "$out/key")
    for version in first second third; do
      personal=$version; bot=bot
      if [ "$version" = third ]; then personal=second; bot=rotated-bot; fi
      printf '{"zuliprc":"%s","zuliprc-seans-agent-bot":"%s\\n\\n","extra":"other"}' "$personal" "$bot" |
        sops encrypt --filename-override "$version.json" --age "$public" --input-type json --output-type yaml > "$out/$version.yaml"
    done
  '';
in
assert enabled dolly.config;
assert productionProfile.devices.zulip == {
  type = "disk";
  source = "/run/pony-zulip/files";
  path = "/mnt/pony-zulip";
  readonly = "true";
  required = "false";
  shift = "true";
};
assert enabled x1e.config;
assert enabled x1e.config.specialisation.travel.configuration;
assert excludesSecrets dolly.config.virtualisation.vmVariant;
assert excludesSecrets x1e.config.virtualisation.vmVariant;
pkgs.testers.runNixOSTest {
  name = "zulip-secrets";
  nodes.machine = { config, lib, ... }: {
    imports = [
      flake.inputs.sops-nix.nixosModules.sops
      flake.inputs.home-manager.nixosModules.home-manager
      ../modules/secrets.nix
    ];
    users.users.sean = { isNormalUser = true; uid = 1000; };
    home-manager.users.sean.home.stateVersion = "26.11";
    home-manager.useGlobalPkgs = true;
    systemd.services.home-manager-sean.preStart = ''
      ${pkgs.bash}/bin/bash ${../modules/adopt-home-files.sh} \
        ${config.home-manager.users.sean.home.activationPackage}/home-files
    '';
    dolly.zulip.enable = true;
    virtualisation.incus.clientPackage = incusFixture;
    environment.etc."zulip-test-key".source = "${fixtures}/key";
    sops.age.keyFile = lib.mkForce "/etc/zulip-test-key";
    sops.defaultSopsFile = lib.mkOverride 90 "${fixtures}/first.yaml";
    sops.secrets.extra = { };
    specialisation.rotated-bot.configuration.sops.defaultSopsFile = lib.mkForce "${fixtures}/third.yaml";
    specialisation.rotated.configuration.sops.defaultSopsFile = lib.mkForce "${fixtures}/second.yaml";
  };

  testScript = { nodes, ... }: let
    reconcile = pkgs.writeShellScript "test-incus-preseed-post-start"
      nodes.machine.systemd.services.incus-preseed.postStart;
  in ''
    import json
    import shlex

    machine.wait_for_unit("pony-zulip.service")
    machine.wait_for_unit("home-manager-sean.service")
    attach = "profile add pony-dolly pony-zulip"
    for profiles, needs_attach in [(None, False), (["dev"], True), (["dev", "pony-zulip"], False)]:
        guests = [] if profiles is None else [{"profiles": profiles}]
        machine.succeed(f"echo {shlex.quote(json.dumps(guests))} > /run/incus-pony")
        machine.succeed(": > /run/incus-calls", "${reconcile}")
        calls = machine.succeed("cat /run/incus-calls").splitlines()
        assert calls == ["list ^pony-dolly$ --format=json"] + ([attach] if needs_attach else []), calls

    for available in [False, True]:
        profile = "pony-zulip" if available else "dev"
        machine.succeed(f"echo {profile} > /run/incus-profiles", ": > /run/incus-calls")
        machine.succeed("PATH=${incusFixture}/bin:$PATH bash ${../scripts/incus-setup.sh}")
        calls = machine.succeed("cat /run/incus-calls").splitlines()
        assert [c for c in calls if c.startswith("profile add ")] == ([attach] if available else []), calls
        if available:
            assert calls.index(attach) < calls.index("start pony-dolly")
        assert all("pony-zulip" not in c for c in calls if "antithesis-dolly" in c)

    export = "/run/pony-zulip/files"
    staged = "/run/pony-zulip/staging/next"
    machine.succeed(f"test \"$(ls -A {export})\" = \"$(printf '%s\\n' .zuliprc .zuliprc-seans-agent-bot)\"")
    for name in ["zuliprc", "zuliprc-seans-agent-bot"]:
        home = f"/home/sean/.{name}"
        projected = f"{export}/.{name}"
        assert machine.succeed(f"readlink {home}") == f"/run/secrets/{name}\n"
        assert machine.succeed(f"stat -Lc '%U:%a' {home}").strip() == "sean:400"
        machine.fail(f"runuser -u nobody -- cat /run/secrets/{name}")
        machine.fail(f"runuser -u nobody -- cat {home}")
        machine.succeed(f"runuser -u sean -- cmp {home} {projected}")
        machine.fail(f"runuser -u nobody -- cat {projected}")
        machine.succeed(f"test \"$(stat -c '%U:%a' {projected})\" = sean:400")
    machine.succeed(f"printf 'bot\\n\\n' | cmp - {export}/.zuliprc-seans-agent-bot")
    machine.succeed("printf decoy >/tmp/decoy", "ln -sfnT /tmp/decoy /home/sean/.zuliprc")
    machine.succeed(f"unlink {export}/.zuliprc", "systemctl reload pony-zulip")
    machine.succeed(f"printf first | cmp - {export}/.zuliprc")
    machine.succeed("ln -sfnT /run/secrets/zuliprc /home/sean/.zuliprc")
    boot = machine.succeed("readlink -f /run/current-system").strip()
    directory = machine.succeed(f"stat -c '%d:%i' {export}")
    machine.succeed(f"ln {export}/.zuliprc /run/first-zuliprc")
    machine.succeed(f"{boot}/specialisation/rotated/bin/switch-to-configuration test")
    machine.succeed(f"printf second | cmp - {export}/.zuliprc")
    machine.succeed("printf first | cmp - /run/first-zuliprc")
    assert machine.succeed(f"stat -c '%d:%i' {export}") == directory
    machine.succeed(f"{boot}/specialisation/rotated-bot/bin/switch-to-configuration test")
    machine.succeed(f"printf 'rotated-bot\\n\\n' | cmp - {export}/.zuliprc-seans-agent-bot")
    machine.succeed(f"install -o sean -m 0400 {export}/.zuliprc {staged}")
    machine.fail(f"runuser -u sean -- cat {staged}")
    machine.succeed("systemctl stop pony-zulip")
    machine.succeed(f"test ! -e {staged}")
    machine.succeed(f"test -z \"$(ls -A {export})\"")
    machine.succeed("systemctl start pony-zulip")
    machine.succeed(f"printf second | cmp - {export}/.zuliprc")
    machine.succeed(f"printf 'rotated-bot\\n\\n' | cmp - {export}/.zuliprc-seans-agent-bot")
    assert machine.succeed(f"stat -c '%d:%i' {export}") == directory
    machine.succeed("systemctl restart home-manager-sean")
    machine.succeed("cd /home/sean && unlink .zuliprc && unlink .zuliprc-seans-agent-bot && touch .zuliprc-seans-agent-bot")
    machine.succeed("systemctl reset-failed home-manager-sean")
    machine.fail("systemctl restart home-manager-sean")
    machine.succeed("test ! -L /home/sean/.zuliprc", "test ! -e /home/sean/.zuliprc")
    machine.succeed("unlink /home/sean/.zuliprc-seans-agent-bot", "systemctl reset-failed home-manager-sean", "systemctl start home-manager-sean")
    for name in [".zuliprc", ".zuliprc-seans-agent-bot"]:
        path = f"/home/sean/{name}"
        machine.succeed(f"unlink {path}; printf existing > {path}")
        machine.succeed("systemctl reset-failed home-manager-sean")
        machine.fail("systemctl restart home-manager-sean")
        machine.succeed(f"printf existing | cmp - {path}", f"test ! -e {path}.hm-backup")
        machine.succeed(f"unlink {path}; ln -s $'/run/secrets/{name[1:]}\\n' {path}")
        machine.succeed("systemctl reset-failed home-manager-sean")
        machine.fail("systemctl restart home-manager-sean")
        machine.succeed(f"unlink {path}; systemctl reset-failed home-manager-sean && systemctl restart home-manager-sean")
  '';
}
