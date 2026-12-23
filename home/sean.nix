{ lib, osConfig, pkgs, ... }:
let
  dms = "${osConfig.programs.dux-shell.package}/bin/dms";
  devContainerCommand = name: pkgs.writeShellApplication {
    inherit name;
    runtimeInputs = [ osConfig.virtualisation.incus.clientPackage ];
    text = builtins.readFile ./dev-container.sh;
  };
  braveTabShortcuts = pkgs.writeShellScriptBin "brave-tab-shortcuts" ''
    exec ${lib.getExe pkgs.python3} ${./brave-tab-shortcuts.py}
  '';
  copyScreenText = pkgs.writeShellApplication {
    name = "copy-screen-text";
    runtimeInputs = [
      osConfig.programs.dux-shell.package
      pkgs.moreutils
      (pkgs.tesseract.override { enableLanguages = [ "eng" ]; })
      pkgs.wl-clipboard
    ];
    text = builtins.readFile ./copy-screen-text.sh;
  };
  updateAgentConfig = pkgs.writeShellApplication {
    name = "update-agent-config";
    runtimeInputs = [ pkgs.git pkgs.python3 pkgs.util-linux ];
    text = builtins.readFile ./update-agent-config.sh;
  };
  rebuildDolly = pkgs.writeShellApplication {
    name = "rebuild-dolly";
    runtimeInputs = [ pkgs.git ];
    text = builtins.readFile ./rebuild-dolly.sh;
  };
  setMainBar = pkgs.writeShellApplication {
    name = "set-main-bar";
    runtimeInputs = [ pkgs.coreutils osConfig.programs.dux-shell.package pkgs.jq ];
    text = builtins.readFile ./set-main-bar.sh;
  };
  setDollyAppearance = pkgs.writeShellApplication {
    name = "set-dolly-appearance";
    runtimeInputs = [ pkgs.coreutils pkgs.jq ];
    text = builtins.readFile ./set-dolly-appearance.sh;
  };
  enableDuxPlugin = pkgs.writeShellApplication {
    name = "enable-dux-plugin";
    runtimeInputs = [ pkgs.coreutils pkgs.jq pkgs.json-glib ];
    text = builtins.readFile ./enable-dux-plugin.sh;
  };
  enableLauncherPlugin = name:
    lib.mkIf (osConfig.programs.dux-shell.plugins.${name}.enable or false) {
      text = ''
        [Service]
        ExecStartPre=-${lib.getExe enableDuxPlugin} ${osConfig.programs.dux-shell.plugins.${name}.src}/plugin.json
      '';
      onChange = "duxUnitChanged=1";
    };
  duxSettings = settings: {
    text = builtins.toJSON settings;
    onChange = "duxSettingsChanged=1";
  };
in
{
  imports = [ ./shell.nix ./editors.nix ./git.nix ];

  home.packages = [
    braveTabShortcuts
    copyScreenText
    rebuildDolly
    updateAgentConfig
    pkgs.python3
    (pkgs.callPackage ./zulip-mention-listener.nix { })
  ] ++ map devContainerCommand [
    "dev-start" "dev-stop" "dev-container-shell"
  ];
  home.stateVersion = "26.11";
  home.file.".ssh/config".source = ./ssh/config;

  xdg.configFile."niri/config.kdl".source = ./niri/config.kdl;
  xdg.configFile."dms/config.d/clipboard.json" = duxSettings {
    clipboardEnterToPaste = true;
  };
  xdg.configFile."dms/config.d/launcher.json" = duxSettings {
    launcherEnterAction = "focus";
    dankLauncherV2IncludeFilesInAll = false;
    dankLauncherV2IncludeFoldersInAll = false;
  };
  xdg.configFile."dsearch/config.toml".source = ./dsearch.toml;
  xdg.configFile."dms/config.d/lock-screen.json" = duxSettings
    (import ./lock-screen.nix { inherit pkgs; });
  xdg.configFile."dms/config.d/notifications.json" = duxSettings {
    notificationRules = [
      {
        field = "appName";
        matchType = "regex";
        pattern = ".*";
        action = "ignore";
      }
    ];
  };
  xdg.configFile."dms/config.d/power.json" = duxSettings {
    acProfileName = "1";
    batteryProfileName = "0";
  };
  xdg.configFile."dms/config.d/theme.json" = duxSettings {
    currentThemeCategory = "generic";
    currentThemeName = "blue";
    syncModeWithPortal = false;
  };
  xdg.configFile."dms/config.d/touchpad.json" = duxSettings {
    touchpadAccelSpeed = 0.3;
    touchpadClickMethod = "clickfinger";
    touchpadDisableWhileTyping = false;
    touchpadNaturalScroll = false;
    touchpadScrollFactor = 0.8;
    touchpadTapToClick = false;
  };
  xdg.configFile."ghostty/config".source = ./ghostty/config;

  xdg.configFile."systemd/user/dms.service.d/bar.conf" = {
    text = ''
      [Service]
      ExecStartPost=-${dms} ipc call bar manualHide id default
      ExecStartPost=-${dms} ipc call bar hide id default
      ExecStartPost=-${lib.getExe setMainBar}
    '';
    onChange = "duxUnitChanged=1";
  };

  xdg.configFile."systemd/user/dms.service.d/appearance.conf" = {
    text = ''
      [Service]
      Environment=DMS_DISABLE_MATUGEN=1
      ExecStartPre=-${lib.getExe setDollyAppearance} "#001217"
    '';
    onChange = "duxUnitChanged=1";
  };

  xdg.configFile."systemd/user/dms.service.d/niri-windows.conf" = enableLauncherPlugin "niriWindows";
  xdg.configFile."systemd/user/dms.service.d/brave-tabs.conf" = enableLauncherPlugin "tabsLauncher";

  home.activation.restartDux = lib.hm.dag.entryAfter [ "onFilesChange" ] ''
    if [[ -n "''${duxSettingsChanged:-}''${duxUnitChanged:-}" ]]; then
      runtimeDir="''${XDG_RUNTIME_DIR:-/run/user/$UID}"
      if [[ -S "$runtimeDir/systemd/private" ]]; then
        if [[ -n "''${duxUnitChanged:-}" ]]; then
          XDG_RUNTIME_DIR="$runtimeDir" \
            ${pkgs.systemd}/bin/systemctl --user daemon-reload
        fi
        XDG_RUNTIME_DIR="$runtimeDir" \
          ${pkgs.systemd}/bin/systemctl --user try-restart dms.service
      fi
    fi
  '';

  home.sessionVariables.BROWSER = lib.getExe (pkgs.writeShellScriptBin "open-brave" ''
    if [[ -S "''${NIRI_SOCKET:-}" ]]; then
      exec ${pkgs.niri}/bin/niri msg action spawn -- ${pkgs.brave}/bin/brave -- "$@"
    fi
    exec ${pkgs.brave}/bin/brave -- "$@"
  '');
}
