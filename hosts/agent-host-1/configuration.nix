{
  imports = [
    ../pony-warren/hardware-configuration.nix
    (import ../../modules/agent-host {
      bridgeAddress = "10.77.0.1/24";
      guestMemory = "24GiB";
      guestDisk = "400GiB";
    })
  ];

  networking.hostName = "agent-host-1";
  disko.devices.disk.main.device = "/dev/disk/by-id/nvme-eui.0025385581b06af1";
  system.stateVersion = "26.11";
}
