{
  home.stateVersion = "26.11";

  xdg.configFile."niri/config.kdl".source = ./niri/config.kdl;
  xdg.configFile."dms/config.d/launcher.json".text = builtins.toJSON {
    launcherEnterAction = "focus";
  };
  xdg.configFile."dms/config.d/theme.json".text = builtins.toJSON {
    currentThemeCategory = "generic";
    currentThemeName = "blue";
  };
  xdg.configFile."ghostty/config".source = ./ghostty/config;
}
