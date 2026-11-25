{ pkgs, ... }:
{
  programs.niri.enable = true;

  # Dux: the shell (bar, launcher, notifications, lock screen), its file
  # manager, and its login screen.
  programs.dux-shell.enable = true;
  systemd.user.services.dms.environment.TERMINAL = "${pkgs.ghostty}/bin/ghostty";
  programs.dux-files = {
    enable = true;
    systemd.enable = true;
  };
  services.displayManager.dux-greeter = {
    enable = true;
    compositor.name = "niri";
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
