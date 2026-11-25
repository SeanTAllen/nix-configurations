{ config, pkgs, ... }:
{
  home-manager = {
    useGlobalPkgs = true;
    useUserPackages = true;
    users.sean = import ../home/sean.nix;
  };

  systemd.services.home-manager-sean.preStart = ''
    ${pkgs.bash}/bin/bash ${./adopt-home-files.sh} \
      ${config.home-manager.users.sean.home.activationPackage}/home-files
  '';
}
