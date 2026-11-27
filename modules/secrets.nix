{ config, lib, pkgs, ... }:
let
  names = [ "zuliprc" "zuliprc-seans-agent-bot" ];
  exportDir = "/run/pony-zulip/files";
  incus = lib.getExe config.virtualisation.incus.clientPackage;
  publish = pkgs.writeShellScript "publish-pony-zulip" ''
    set -eu
    install -d -m 0711 "${exportDir}"
    install -d -m 0700 "$RUNTIME_DIRECTORY/staging"
    tmp="$RUNTIME_DIRECTORY/staging/next"
    trap 'rm -f -- "$tmp"' EXIT
    for name in ${lib.escapeShellArgs names}; do
      install -o sean -m 0400 "/run/secrets/$name" "$tmp"
      mv -fT -- "$tmp" "${exportDir}/.$name"
    done
  '';
in
{
  options.dolly.zulip.enable = lib.mkEnableOption "Zulip credentials for Sean and the Pony container";

  config = lib.mkMerge [
    { sops.age.keyFile = "/var/lib/sops-nix/key.txt"; }
    (lib.mkIf config.dolly.zulip.enable {
      sops.defaultSopsFile = ../secrets/secrets.yaml;
      sops.secrets = lib.genAttrs names (_: {
        owner = "sean";
        mode = "0400";
        reloadUnits = [ "pony-zulip.service" ];
      });

      home-manager.users.sean = { lib, ... }: let
        matches = ''${pkgs.diffutils}/bin/cmp -s <(readlink -- "$HOME/.$name") <(printf '%s\n' "/run/secrets/$name")'';
      in {
        home.activation.checkZulipFiles = lib.hm.dag.entryBefore [ "writeBoundary" ] ''
          for name in ${lib.escapeShellArgs names}; do
            if [[ -e "$HOME/.$name" || -L "$HOME/.$name" ]] && ! ${matches}; then
              printf 'Move the existing %s before activating Home Manager.\n' "$HOME/.$name" >&2
              exit 1
            fi
          done
        '';
        home.activation.linkZulipFiles = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
          for name in ${lib.escapeShellArgs names}; do
            if ! ${matches}; then
              run ln -sT -- "/run/secrets/$name" "$HOME/.$name"
            fi
          done
        '';
      };

      systemd.services.pony-zulip = {
        description = "Publish Sean's Zulip files to the Pony container";
        wantedBy = [ "multi-user.target" ];
        before = [ "incus.service" "incus-preseed.service" "incus-startup.service" ];
        after = [ "sops-install-secrets.service" ];
        serviceConfig = {
          Type = "oneshot";
          RemainAfterExit = true;
          ExecStart = publish;
          ExecReload = publish;
          RuntimeDirectory = "pony-zulip";
          RuntimeDirectoryMode = "0711";
          RuntimeDirectoryPreserve = "yes";
          UMask = "0077";
        };
        postStop = ''
          rm -f -- "$RUNTIME_DIRECTORY/staging/next"
          for name in ${lib.escapeShellArgs names}; do
            rm -f -- "${exportDir}/.$name"
          done
        '';
      };

      virtualisation.incus.preseed.profiles = [{
        name = "pony-zulip";
        devices.zulip = {
          type = "disk";
          source = exportDir;
          path = "/mnt/pony-zulip";
          readonly = "true";
          required = "false";
          shift = "true";
        };
      }];

      systemd.services.incus-preseed.postStart = ''
        set -o pipefail
        needsProfile=$(${incus} list '^pony-dolly$' --format=json |
          ${lib.getExe pkgs.jq} -r '.[].profiles | index("pony-zulip") == null')
        if [[ "$needsProfile" == true ]]; then
          ${incus} profile add pony-dolly pony-zulip
        fi
      '';
    })
  ];
}
