{ config, lib, pkgs, ... }:
let
  enabled = config.programs.dux-shell.plugins.tabsLauncher.enable;
  tabctl = pkgs.buildGoModule (finalAttrs: {
    pname = "tabctl";
    version = "2.3.1";
    src = pkgs.fetchFromGitHub {
      owner = "slastra";
      repo = "tabctl";
      rev = "e744e0659a3d4077c9e6f06260c76f79ea9d9b94";
      hash = "sha256-n5JASFzF3mnGAGSgxLKXmGSGuh29fK57UjdJK1DSTPE=";
    };
    vendorHash = "sha256-58hQdEBq+LZAs9JwV6UFy1QftTn8r9qhXGfDTfKnm1o=";
    subPackages = [ "cmd/tabctl" "cmd/tabctl-mediator" ];
    ldflags = [ "-X github.com/tabctl/tabctl/internal/config.Version=${finalAttrs.version}" ];
  });
  launcher = pkgs.fetchFromGitHub {
    owner = "kmf";
    repo = "dms-tabs-launcher";
    rev = "3e12fccbb576c61fbdd9dc877b4cda4c04b149a7";
    hash = "sha256-fbB9jHz4GiIX8oPaKe7EVPhrfc/kS7au1QgM4peMw4s=";
  };
in
{
  programs.dux-shell.plugins.tabsLauncher.src = pkgs.runCommand "dux-tabs-launcher" { } ''
    cp -R ${launcher}/. "$out"
    chmod u+w "$out" "$out/TabsLauncher.qml"
    substituteInPlace "$out/TabsLauncher.qml" \
      --replace-fail 'root.effectiveTabctlPath(), "activate", "--focused", item._tabId' \
        '"${pkgs.python3}/bin/python3", "${./focus-brave-tab.py}", root.effectiveTabctlPath(), "${pkgs.niri}/bin/niri", item._tabId'
  '';

  environment.systemPackages = lib.optional enabled tabctl;
  environment.etc."opt/chrome/native-messaging-hosts/tabctl_mediator.json" = lib.mkIf enabled {
    text = builtins.toJSON {
      name = "tabctl_mediator";
      description = "TabCtl native messaging host";
      path = "${tabctl}/bin/tabctl-mediator";
      type = "stdio";
      allowed_origins = [ "chrome-extension://baomblllgemcgbignhpbipgiofmjdhpn/" ];
    };
  };
}
