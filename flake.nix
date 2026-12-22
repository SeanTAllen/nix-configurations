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
      nixosModules.home-manager = {
        imports = [ home-manager.nixosModules.home-manager ./modules/home-manager.nix ];
      };

      nixosConfigurations.agent-host-1 = nixpkgs.lib.nixosSystem {
        modules = [
          ./hosts/agent-host-1/configuration.nix
          disko.nixosModules.disko
        ];
      };

      nixosConfigurations.agent-host-2 = nixpkgs.lib.nixosSystem {
        modules = [
          ./hosts/agent-host-2/configuration.nix
          disko.nixosModules.disko
        ];
      };

      nixosConfigurations.agent-host-4 = nixpkgs.lib.nixosSystem {
        modules = [
          ./hosts/agent-host-4/configuration.nix
          disko.nixosModules.disko
        ];
      };

      nixosConfigurations.pony-warren = nixpkgs.lib.nixosSystem {
        modules = [
          ./hosts/pony-warren/configuration.nix
          sops-nix.nixosModules.sops
          disko.nixosModules.disko
        ];
      };

      nixosConfigurations.pony-services = nixpkgs.lib.nixosSystem {
        modules = [
          ./hosts/pony-services/configuration.nix
          sops-nix.nixosModules.sops
          disko.nixosModules.disko
        ];
      };

      nixosConfigurations.dolly = nixpkgs.lib.nixosSystem {
        modules = [
          ./hosts/dolly/configuration.nix
          disko.nixosModules.disko
          sops-nix.nixosModules.sops
          self.nixosModules.home-manager
        ];
      };

      nixosConfigurations.x1e = nixpkgs.lib.nixosSystem {
        modules = [
          ./hosts/x1e/configuration.nix
          nixos-hardware.nixosModules.lenovo-thinkpad-x1-extreme-gen3
          disko.nixosModules.disko
          sops-nix.nixosModules.sops
          self.nixosModules.home-manager
        ];
      };
    };
}
