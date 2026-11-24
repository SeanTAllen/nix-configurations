{ pkgs, ... }:
{
  fonts.packages = with pkgs; [
    roboto-mono
    inconsolata
    anonymous-pro-fonts
    ubuntu-classic
    fira-code
    source-code-pro
    cascadia-code
    jetbrains-mono
    nerd-fonts.roboto-mono
    nerd-fonts.symbols-only
  ];
}
