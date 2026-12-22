{ pkgs, ... }:
{
  home.packages = [
    (pkgs.writeShellApplication {
      name = "edit-resume";
      runtimeInputs = [ pkgs.nix ];
      text = ''
        if (( $# != 0 )); then
          echo "edit-resume takes no arguments" >&2
          exit 2
        fi
        file="$HOME/Documents/resume/resume.typ"
        if [[ ! -f "$file" ]]; then
          echo "edit-resume: cannot find $file" >&2
          exit 1
        fi
        exec nix run "path:${../typst}#edit" -- "$file"
      '';
    })
  ];

  xdg.configFile."helix" = {
    source = ./editors/helix;
    recursive = true;
  };
  home.file.".local/bin/helix".source = "${pkgs.helix}/bin/hx";
  programs.vim = {
    enable = true;
    extraConfig = builtins.readFile ./editors/vimrc;
    plugins = [
      pkgs.vimPlugins.pony-vim-syntax
      (pkgs.vimUtils.buildVimPlugin {
        pname = "numbers.vim";
        version = "unstable-ef9df5a";
        src = pkgs.fetchFromGitHub {
          owner = "b3niup";
          repo = "numbers.vim";
          rev = "ef9df5ab2516fec10426fcb2907dab4e0ac95223";
          hash = "sha256-w+RkkXM5CaAsS7PbuhV+uavjpL5qON3PkicW2wLr1SU=";
        };
      })
    ];
  };
}
