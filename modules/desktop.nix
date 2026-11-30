{ pkgs, ... }:
let
  appearance = import ../home/dms-appearance.nix { inherit pkgs; };
  greeterConfig = pkgs.writeTextDir "settings.json" (builtins.toJSON appearance);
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
