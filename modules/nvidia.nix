{ lib, ... }:
{
  hardware.graphics.enable = true;
  services.xserver.videoDrivers = [ "nvidia" ];

  hardware.nvidia = {
    # The GTX 1650 Ti is a Turing card, which the open kernel modules support.
    open = true;
    modesetting.enable = true;
    powerManagement.enable = true;
    # Lets the card power off when nothing is using it.
    powerManagement.finegrained = true;

    # The desktop runs on the Intel GPU. Programs use the NVIDIA card only
    # when started with nvidia-offload.
    prime = {
      offload.enable = true;
      offload.enableOffloadCmd = true;
      # Typical values for this model. Confirm with lspci on the laptop.
      intelBusId = "PCI:0:2:0";
      nvidiaBusId = "PCI:1:0:0";
    };
  };

  # A second boot menu entry with the NVIDIA card removed from the system,
  # for the lowest power draw.
  specialisation.travel.configuration = {
    system.nixos.tags = [ "travel" ];
    hardware.nvidia.prime.offload.enable = lib.mkForce false;
    services.xserver.videoDrivers = lib.mkForce [ "modesetting" ];
    boot.blacklistedKernelModules = [
      "nouveau"
      "nvidia"
      "nvidia_drm"
      "nvidia_modeset"
    ];
    services.udev.extraRules = ''
      ACTION=="add", SUBSYSTEM=="pci", ATTR{vendor}=="0x10de", ATTR{remove}="1"
    '';
  };
}
