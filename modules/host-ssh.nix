{ config, lib, pkgs, ... }:
let
  nm = config.networking.networkmanager.package;
  ports = lib.concatMapStringsSep ", " toString config.services.openssh.ports;
  python = pkgs.python3.withPackages (ps: [ ps.pygobject3 ]);
  syncHome = pkgs.writeShellScript "sync-home-ssh" ''
    export GI_TYPELIB_PATH="${nm}/lib/girepository-1.0:${pkgs.glib.out}/lib/girepository-1.0"
    export PATH=${lib.makeBinPath [ pkgs.nftables pkgs.systemd ]}
    exec ${python}/bin/python3 ${./home-ssh.py} "$@"
  '';
  dispatcher = pkgs.writeShellScript "home-ssh-dispatcher" ''
    case "$2" in
      pre-up|pre-down|down) exec ${syncHome} --dispatch "$1" ;;
      up|dhcp4-change|dhcp6-change|reapply) exec ${syncHome} --dispatch ;;
    esac
  '';
in
{
  services.tailscale.extraSetFlags = [ "--ssh=false" ];

  services.openssh = {
    enable = true;
    openFirewall = true;
    authorizedKeysInHomedir = false;
    settings = {
      AllowUsers = [ "sean" ];
      AuthenticationMethods = "publickey";
      PasswordAuthentication = false;
      KbdInteractiveAuthentication = false;
      PermitRootLogin = "no";
    };
  };
  users.users.sean.openssh.authorizedKeys.keys = lib.mkDefault [
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIB2E+pWZ2/serxuN42LtQOcOjTs3htWP3+Whs3gPYfno sean@seantallen.com"
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGcBg9T9Z68mRF57xGDQ/L0KG830Lu/kNjJFgJAojXn0 sean@pony-dolly"
  ];

  networking.nftables.tables.dolly_ssh = {
    family = "inet";
    content = ''
      chain home {}
      chain ssh {
        iifname { "lo", "${config.services.tailscale.interfaceName}" } accept
        jump home
        drop
      }
      # Filter SSH separately because the firewall trusts the Incus bridge.
      chain input {
        type filter hook input priority filter - 5; policy accept;
        tcp dport { ${ports} } jump ssh
      }
    '';
  };

  systemd.services.sshd = {
    wantedBy = [ "nftables.service" ];
    bindsTo = [ "nftables.service" ];
    after = [ "nftables.service" ];
  };
  systemd.services.nftables.unitConfig.PropagatesReloadTo = "home-ssh-lan.service";
  systemd.services.home-ssh-lan = {
    description = "Update SSH access for the home LAN";
    wantedBy = [ "NetworkManager.service" "nftables.service" ];
    bindsTo = [ "NetworkManager.service" "nftables.service" ];
    after = [ "NetworkManager.service" "nftables.service" ];
    partOf = [ "NetworkManager.service" "nftables.service" ];
    serviceConfig = {
      ExecStart = "${syncHome} --watch";
      ExecReload = syncHome;
      ExecStopPost = "${syncHome} --clear";
      Restart = "on-failure";
    };
  };
  networking.networkmanager.dispatcherScripts = map (type: {
    inherit type;
    source = dispatcher;
  }) [ "basic" "pre-up" "pre-down" ];
}
