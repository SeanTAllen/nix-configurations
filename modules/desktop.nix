{ config, pkgs, ... }:
let
  zoomPython = pkgs.python3.withPackages (ps: [ ps.python-xlib ]);
  lockScreen = import ../home/lock-screen.nix;
  greeterConfig = pkgs.writeTextDir "settings.json" (builtins.toJSON {
    currentThemeName = "blue";
    greeterEnableFprint = true;
    inherit (lockScreen) lockScreenWallpaperPath lockScreenWallpaperFillMode;
    greeterWidgetInstances = lockScreen.lockScreenWidgetInstances;
  });
in
{
  imports = [ ./brave-tabs.nix ];

  home-manager.users.sean.systemd.user.services.zoom-panel = {
    Unit = {
      Description = "Keep Zoom Audio Setup inside the meeting window";
      PartOf = [ "graphical-session.target" ];
      After = [ "graphical-session-pre.target" ];
    };
    Install.WantedBy = [ "graphical-session.target" ];
    Service = {
      ExecStart = "${zoomPython}/bin/python3 ${./zoom-panel}/watch.py";
      Restart = "on-failure";
      RestartSec = 5;
    };
  };

  programs.niri.enable = true;

  programs.dux-shell.enable = true;
  programs.dux-shell.plugins.niriWindows.src = pkgs.fetchFromGitHub {
    owner = "rochacbruno";
    repo = "DankNiriWindows";
    rev = "411d5ee9f7707029f4c12c824ec3b24ca6756a0d";
    hash = "sha256-+Ju8cbw1yWWW2K2Gpl7nTdkjINqXBD4ktl5g8OhuIEg=";
  };
  systemd.user.services.dms.environment.TERMINAL = "${pkgs.ghostty}/bin/ghostty";
  programs.dux-files = {
    enable = true;
    systemd.enable = true;
  };
  xdg.mime.defaultApplications."inode/directory" = "dev.duxlabs.files.desktop";
  programs.dux-search = {
    enable = true;
    systemd.target = "dms.service";
  };
  systemd.user.services.dsearch.serviceConfig.ExecStart = [
    ""
    "${config.programs.dux-search.package}/bin/dsearch serve --config ${../home/dsearch.toml}"
  ];
  services.displayManager.dux-greeter = {
    enable = true;
    compositor.name = "niri";
    configFiles = [ "${greeterConfig}/settings.json" ];
  };

  environment.systemPackages = with pkgs; [
    # niri runs X11-only programs, such as Steam, through this.
    xwayland-satellite
    nirius
    ghostty
    wl-clipboard
    libnotify
  ];
}
