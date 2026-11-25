{ lib, pkgs, ... }:
{
  xdg.configFile."git/config".source = ./git/config;
  xdg.configFile."git/ignore".source = ./git/ignore;
  # Git writes --global changes to the XDG config when ~/.gitconfig is absent.
  home.activation.ensureUserGitConfig = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
    if [[ ! -e "$HOME/.gitconfig" && ! -L "$HOME/.gitconfig" ]]; then
      run ${pkgs.coreutils}/bin/touch "$HOME/.gitconfig"
    fi
  '';

  home.packages = with pkgs; [
    delta
    git-lfs
    diffstat
    less
    (writeShellScriptBin "git-divergence" (builtins.readFile ./git/git-divergence))
    (writeShellScriptBin "git-outgoing" (builtins.readFile ./git/git-outgoing))
  ];
}
