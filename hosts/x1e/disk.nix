# Disk layout, applied by disko at install time. Running disko on this file
# erases the disk.
{
  disko.devices.disk.main = {
    type = "disk";
    # Confirm with lsblk on the laptop before running disko.
    device = "/dev/nvme0n1";
    content = {
      type = "gpt";
      partitions = {
        ESP = {
          size = "1G";
          type = "EF00";
          content = {
            type = "filesystem";
            format = "vfat";
            mountpoint = "/boot";
            mountOptions = [ "umask=0077" ];
          };
        };
        root = {
          size = "100%";
          content = {
            type = "btrfs";
            extraArgs = [ "-f" ];
            subvolumes = {
              "/root" = {
                mountpoint = "/";
                mountOptions = [
                  "compress=zstd"
                  "noatime"
                ];
              };
              "/home" = {
                mountpoint = "/home";
                mountOptions = [
                  "compress=zstd"
                  "noatime"
                ];
              };
              # snapper keeps /home's snapshots in this nested subvolume.
              "/home/.snapshots" = { };
              "/nix" = {
                mountpoint = "/nix";
                mountOptions = [
                  "compress=zstd"
                  "noatime"
                ];
              };
              # Containers live in their own subvolume, so they stay out of
              # the root filesystem.
              "/incus" = {
                mountpoint = "/var/lib/incus";
                mountOptions = [ "noatime" ];
              };
            };
          };
        };
      };
    };
  };
}
