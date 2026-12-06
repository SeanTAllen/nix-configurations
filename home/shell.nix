{ pkgs, ... }:
{
  home.packages = [ pkgs.fzf ];
  home.sessionPath = [ "$HOME/bin" "$HOME/.local/bin" ];
  home.sessionVariables = {
    EDITOR = "helix";
    CLAUDE_CODE_DISABLE_ADAPTIVE_THINKING = "1";
    SESSION_ARCHIVE_REMOTE = "git@github.com:SeanTAllen/agent-sessions.git";
  };

  programs.fish = {
    enable = true;
    shellAbbrs = {
      add = "git add";
      amend = "git amend";
      amne = "git amne";
      branches = "git branches";
      ci = "git ci";
      co = "git co";
      di = "git diff";
      diw = "git diw";
      fetch = "git fetch";
      log = "git log";
      merge = "git merge";
      pn = "git push --set-upstream origin (git rev-parse --abbrev-ref HEAD)";
      pom = "git pom";
      pull = "git pull";
      push = "git push";
      pwl = "git pwl";
      remote = "git remote";
      remotes = "git remotes";
      reset = "git reset --hard";
      st = "git status";
      tag = "git tag";
      tags = "git tags";
      upstream = "git upstream";
      mkidr = "mkdir";
      ls = "ls -v --color";
      vi = "vim";
      hx = "helix";
    };
    interactiveShellInit = ''
      set -g fish_color_command blue
      set -g fish_color_search_match white --background=brblack
      set -g fish_pager_color_progress brwhite --background=cyan
      set -g fish_greeting
      if isatty stdin
        set -gx GPG_TTY (tty)
      end
      bind alt-shift-backspace backward-kill-word
      bind alt-backspace backward-kill-word
      bind ctrl-h backward-kill-word
      bind . expand-dot-to-parent-directory-path
      bind \x18 clear-commandline
      bind \cz 'fg 2>/dev/null; commandline -f repaint'
    '';
  };
  xdg.configFile."fish/functions/expand-dot-to-parent-directory-path.fish".source =
    ./shell/expand-dot-to-parent-directory-path.fish;

  programs.starship = {
    enable = true;
    settings = builtins.fromTOML (builtins.readFile ./shell/starship.toml);
    enableBashIntegration = false;
  };
  programs.atuin = {
    enable = true;
    enableBashIntegration = false;
    settings = {
      filter_mode = "session";
      workspaces = true;
      inline_height = 0;
      enter_accept = true;
      sync.records = true;
    };
  };
  programs.zoxide = {
    enable = true;
    enableBashIntegration = false;
  };
  programs.bash = {
    enable = true;
    historyControl = [ "ignoreboth" ];
    historySize = 1000;
    historyFileSize = 2000;
    initExtra = ''
      export VISUAL=vim EDITOR=vim
    '' + builtins.readFile ./shell/bash-aliases;
  };
}
