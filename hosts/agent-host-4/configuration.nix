{
  imports = [
    ./hardware-configuration.nix
    (import ../../modules/agent-host {
      bridgeAddress = "10.84.0.1/24";
      guestMemory = "24GiB";
      guestDisk = "400GiB";
    })
  ];

  networking.hostName = "agent-host-4";
  disko.devices.disk.main.device = "/dev/disk/by-id/nvme-eui.0026b73843cd3a95";
  system.stateVersion = "26.11";
}
