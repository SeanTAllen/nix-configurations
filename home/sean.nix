{ lib, pkgs, ... }:
let
  duxSettings = settings: {
    text = builtins.toJSON settings;
    onChange = "duxSettingsChanged=1";
  };
in
{
  imports = [ ./shell.nix ./editors.nix ./git.nix ];

  home.stateVersion = "26.11";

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

  home.activation.restartDux = lib.hm.dag.entryAfter [ "onFilesChange" ] ''
    if [[ -n "''${duxSettingsChanged:-}" ]]; then
      runtimeDir="''${XDG_RUNTIME_DIR:-/run/user/$UID}"
      if [[ -S "$runtimeDir/systemd/private" ]]; then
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
