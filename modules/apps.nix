{ pkgs, ... }:
{
  # Every unfree package this machine may install, by name.
  nixpkgs.config.allowUnfreePredicate =
    pkg:
    builtins.elem (pkgs.lib.getName pkg) [
      "1password"
      "1password-cli"
      "claude-code"
      # VS Code needs both: vscode-fhs is named "code" and wraps "vscode".
      "code"
      "vscode"
      "nvidia-settings"
      "nvidia-x11"
      "steam"
      "steam-unwrapped"
      "zoom"
    ];

  environment.systemPackages = with pkgs; [
    brave
    zoom-us
    signal-desktop
    zed-editor
    (callPackage ./herdr-desktop.nix { })
    vscode-fhs
    claude-code
    codex
    pinta
    bazecor
    papers
    loupe
    git
    gh
    helix
    nil
    nixd
    sops
    age
    gitleaks
    distrobuilder
  ];

  programs._1password-gui = {
    enable = true;
    polkitPolicyOwners = [ "sean" ];
  };
  programs._1password.enable = true;

  programs.steam.enable = true;
  services.tailscale.enable = true;

  # Lets Bazecor reach the Dygma keyboard without root.
  services.udev.packages = [ pkgs.bazecor ];
}
