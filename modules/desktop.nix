{ pkgs, ... }:
let
  greeterConfig = pkgs.writeTextDir "settings.json" (builtins.toJSON {
    currentThemeName = "blue";
    greeterEnableFprint = true;
    lockScreenWallpaperPath = pkgs.writeText "dolly-login.svg" ''
      <svg xmlns="http://www.w3.org/2000/svg" width="1" height="1">
        <rect width="1" height="1" fill="#001217"/>
      </svg>
    '';
    greeterWidgetInstances = [
      {
        id = "lock_auth";
        widgetType = "lockAuth";
        enabled = true;
        config = {
          style = "expressive";
          profileVisibility = "always";
          passwordVisibility = "always";
        };
      }
    ];
  });
in
{
  imports = [ ./brave-tabs.nix ];

  programs.niri.enable = true;

  # Dux: the shell (bar, launcher, notifications, lock screen), its file
  # manager, and its login screen.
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
