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
}
