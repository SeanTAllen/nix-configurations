{ pkgs, ... }:
{
  # Every unfree package this machine may install, by name.
  nixpkgs.config.allowUnfreePredicate =
    pkg:
    builtins.elem (pkgs.lib.getName pkg) [
      "1password"
      "1password-cli"
      "antigravity-cli"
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

  nixpkgs.overlays = [
    (_final: prev: {
      brave = prev.brave.overrideAttrs (old: {
        postInstall = (old.postInstall or "") + ''
          theme="$out/share/themes/DollyBrave/gtk-3.0"
          mkdir -p "$theme"
          for sheet in gtk gtk-dark; do
            printf '@import url("resource:///org/gtk/libgtk/theme/Adwaita/%s.css");\nlabel { font-size: 13px; }\n' \
              "$sheet" > "$theme/$sheet.css"
          done
        '';
        preFixup = (old.preFixup or "") + ''
          gappsWrapperArgs+=(--prefix XDG_DATA_DIRS : "$out/share" --set-default GTK_THEME DollyBrave)
        '';
      });
    })
  ];

  environment.systemPackages = with pkgs; [
    brave
    (callPackage ./zoom-launcher.nix { })
    signal-desktop
    zed-editor
    (callPackage ./herdr-desktop.nix { })
    vscode-fhs
    antigravity-cli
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
