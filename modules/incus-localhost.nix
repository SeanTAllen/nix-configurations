{ pkgs, ... }:
{
  systemd.services.incus-localhost = {
    description = "Forward Dolly's development container ports to localhost";
    wantedBy = [ "multi-user.target" ];
    after = [ "incus.service" ];
    path = [ pkgs.util-linux pkgs.socat ];
    serviceConfig = {
      ExecStart = "${pkgs.python3}/bin/python3 -I -u ${./incus_localhost.py}";
      Restart = "always";
      RestartSec = 2;
      TasksMax = 160;
      LimitNOFILE = 512;
      MemoryMax = "256M";
      NoNewPrivileges = true;
      ProtectHome = true;
      ProtectSystem = "strict";
      PrivateTmp = true;
      RestrictAddressFamilies = [ "AF_UNIX" "AF_INET" "AF_INET6" ];
      RestrictNamespaces = "net";
      # Read the container's namespace handle, enter it, then drop relay privileges.
      CapabilityBoundingSet = [
        "CAP_DAC_READ_SEARCH" "CAP_SYS_PTRACE" "CAP_SYS_ADMIN" "CAP_SETGID" "CAP_SETUID"
      ];
    };
  };
}
