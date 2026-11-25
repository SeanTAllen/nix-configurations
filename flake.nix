{
  description = "Sean's Nix configurations";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

    home-manager = {
      url = "github:nix-community/home-manager";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    nixos-hardware.url = "github:NixOS/nixos-hardware";

    disko = {
      url = "github:nix-community/disko";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    sops-nix = {
      url = "github:Mic92/sops-nix";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs =
    {
      self,
      nixpkgs,
      home-manager,
      nixos-hardware,
      disko,
      sops-nix,
      ...
    }:
    {
      nixosConfigurations.x1e = self.nixosConfigurations.dolly;
      nixosConfigurations.dolly = nixpkgs.lib.nixosSystem {
        modules = [
          ./hosts/x1e/configuration.nix
          nixos-hardware.nixosModules.lenovo-thinkpad-x1-extreme-gen3
          disko.nixosModules.disko
          sops-nix.nixosModules.sops
          home-manager.nixosModules.home-manager
          {
            home-manager.useGlobalPkgs = true;
            home-manager.useUserPackages = true;
            home-manager.users.sean = import ./home/sean.nix;
          }
        ];
      };
    };
}
