{ lib, osConfig, pkgs, ... }:
let
  dms = "${osConfig.programs.dux-shell.package}/bin/dms";
  setBatteryWidget = pkgs.writeShellApplication {
    name = "set-battery-widget";
    runtimeInputs = [ pkgs.coreutils osConfig.programs.dux-shell.package pkgs.jq ];
    text = builtins.readFile ./set-battery-widget.sh;
  };
  setDollyWallpaper = pkgs.writeShellApplication {
    name = "set-dolly-wallpaper";
    runtimeInputs = [ pkgs.coreutils pkgs.jq ];
    text = builtins.readFile ./set-dolly-wallpaper.sh;
  };
  duxSettings = settings: {
    text = builtins.toJSON settings;
    onChange = "duxSettingsChanged=1";
  };
in
{
  imports = [ ./shell.nix ./editors.nix ./git.nix ];

  home.stateVersion = "26.11";
  home.file.".ssh/config".source = ./ssh/config;

  xdg.configFile."niri/config.kdl".source = ./niri/config.kdl;
  xdg.configFile."dms/config.d/launcher.json" = duxSettings {
    launcherEnterAction = "focus";
  };
  xdg.configFile."dms/config.d/theme.json" = duxSettings {
    currentThemeCategory = "generic";
    currentThemeName = "blue";
  };
  xdg.configFile."dms/config.d/touchpad.json" = duxSettings {
    touchpadClickMethod = "clickfinger";
    touchpadDisableWhileTyping = false;
    touchpadNaturalScroll = false;
    touchpadTapToClick = false;
  };
  xdg.configFile."ghostty/config".source = ./ghostty/config;

  xdg.configFile."systemd/user/dms.service.d/bar.conf" = {
    text = ''
      [Service]
      ExecStartPost=-${dms} ipc call bar manualHide id default
      ExecStartPost=-${dms} ipc call bar hide id default
      ExecStartPost=-${lib.getExe setBatteryWidget}
    '';
    onChange = "duxUnitChanged=1";
  };

  xdg.configFile."systemd/user/dms.service.d/wallpaper.conf" = {
    text = ''
      [Service]
      ExecStartPre=-${lib.getExe setDollyWallpaper} "#001217"
    '';
    onChange = "duxUnitChanged=1";
  };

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
