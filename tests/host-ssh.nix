let
  dolly = (builtins.getFlake (toString ../.)).nixosConfigurations.dolly;
  inherit (dolly) pkgs;
  inherit (dolly.config.environment) etc;
in
assert dolly.config.services.openssh.enable;
assert dolly.config.services.tailscale.enable;
assert builtins.elem "--ssh=false" dolly.config.services.tailscale.extraSetFlags;
pkgs.testers.runNixOSTest {
  name = "host-ssh";
  globalTimeout = 240;
  nodes.machine = {
    imports = [ ../modules/host-ssh.nix ];
    boot.kernelModules = [ "mac80211_hwsim" ];
    networking.wireless.enable = pkgs.lib.mkOverride 5 true;
    virtualisation.cores = 1;
    virtualisation.memorySize = 768;
    users.users.sean.isNormalUser = true;
    networking.nftables.enable = true;
    networking.networkmanager = {
      enable = true;
      dispatcherScripts = pkgs.lib.mkAfter [ {
        type = "basic";
        source = pkgs.writeShellScript "observe-home-reapply" ''
          if [[ "$1:$2" == home0:reapply ]]; then : >/run/home-reapplied; fi
        '';
      } ];
      unmanaged = map (name: "interface-name:${name}") [ "incusbr0" "bridge-port" "other0" "tailscale0" ];
    };
    networking.firewall = {
      inherit (dolly.config.networking.firewall) trustedInterfaces;
      interfaces = pkgs.lib.genAttrs [ "home0" "other0" "tailscale0" ] (_: { allowedTCPPorts = [ 2222 ]; });
    };
    environment.systemPackages = [ pkgs.netcat-openbsd ];
    systemd.services.control-port = {
      wantedBy = [ "multi-user.target" ];
      serviceConfig.ExecStart = "${pkgs.socat}/bin/socat TCP6-LISTEN:2222,ipv6only=0,reuseaddr,fork EXEC:${pkgs.coreutils}/bin/true";
    };
  };

  nodes.enrollment = {
    imports = [ ../hosts/pony-services/zulip/enrollment/ssh.nix ];
    services.openssh = {
      enable = true;
      authorizedKeysInHomedir = false;
      settings = { AllowUsers = [ "sean" ]; PasswordAuthentication = false; };
    };
    users.users.sean = {
      isNormalUser = true;
      openssh.authorizedKeys.keys = [ (builtins.readFile ../hosts/pony-services/zulip/enrollment/wsl.pub) ];
    };
    virtualisation.memorySize = 512;
  };

  testScript = { nodes, ... }: let
    refresh = nodes.machine.systemd.services.home-ssh-lan.serviceConfig.ExecReload;
  in ''
    from datetime import timedelta

    enrollment.wait_for_unit("sshd.service")
    enrollment.succeed(
        "ssh-keygen -q -t ed25519 -N \"\" -f /tmp/issuer-test",
        "ssh-keygen -q -t ed25519 -N \"\" -f /tmp/other",
        "printf 'localhost ' >/tmp/pin; cat /etc/ssh/ssh_host_ed25519_key.pub >>/tmp/pin",
        "install -d /run/secrets; install -m 444 /dev/null /run/secrets/zulip-enrollment-key",
        "keys=/etc/ssh/authorized_keys.d/zulip-enroll; "
        "sed -E 's/(ssh-ed25519) .*/\\1 /' $keys | head -n 1 | tr -d '\\n' >/tmp/authorized; "
        "cut -d ' ' -f 2- /tmp/issuer-test.pub >>/tmp/authorized; mount --bind /tmp/authorized $keys",
    )
    ssh = "ssh -o BatchMode=yes -o UserKnownHostsFile=/tmp/pin -o IdentitiesOnly=yes"
    dest = "zulip-enroll@localhost"
    enrolled = ssh + " -i /tmp/issuer-test"
    def refusal(command, reason):
        status, out = enrollment.execute(command + " 2>&1")
        assert status != 0 and reason in out, (status, out)
    refusal(f"echo '{{}}' | {enrolled} {dest}", "Expected a name and session capability")
    refusal(f"{enrolled} {dest} 'touch /tmp/shell-ran'", "stdin only")
    enrollment.fail("test -e /tmp/shell-ran")
    refusal(f"{ssh} -i /tmp/other {dest} true", "Permission denied")
    refusal(f"{enrolled} -W localhost:22 {dest} </dev/null", "administratively prohibited")
    enrollment.succeed(
        "mount --bind /tmp/other.pub /etc/ssh/authorized_keys.d/sean",
        "ssh-keygen -q -t ed25519 -N \"\" -f /tmp/environment",
        "test -f /etc/ssh/lookup-zulip-enrollment-key && test ! -L /etc/ssh/lookup-zulip-enrollment-key",
    )
    admin = ssh + " -i /tmp/other sean@localhost pony-zulip-register-environment"
    dynamic = ssh + " -i /tmp/environment"
    probe = """echo '{"operation":"check"}' | """
    refusal(f"{dynamic} {dest} </dev/null", "Permission denied")
    import json
    legacy = "${../hosts/pony-services/zulip/enrollment/wsl.pub}"
    assert json.loads(enrollment.succeed(f"{admin} <{legacy}"))["environment"] == "wsl"
    enrollment.succeed(
        "test -z \"$(ls -A /var/lib/zulip-enrollment)\"",
        "test -d /run/zulip-enrollment && test ! -L /run/zulip-enrollment",
        "test \"$(stat -c '%a %U:%G' /run/zulip-enrollment)\" = '700 zulip-enroll:zulip-enroll'",
    )
    registered = json.loads(enrollment.succeed(f"{admin} </tmp/environment.pub"))
    host_key = enrollment.succeed("cat /etc/ssh/ssh_host_ed25519_key.pub").split()
    assert registered["host_key"] == " ".join(host_key[:2])
    assert registered["host"] == "pony-services.elephant-moth.ts.net"
    identity = registered["environment"]
    import hashlib, base64
    blob = enrollment.succeed("cat /tmp/environment.pub").split()[1]
    assert identity == hashlib.sha256(base64.b64decode(blob)).hexdigest()
    assert json.loads(enrollment.succeed(f"{admin} </tmp/environment.pub")) == registered
    def check_probe(client, expected):
        result = json.loads(enrollment.succeed(f"{probe}{client} {dest}"))
        assert result["site"] == "https://zulip.elephant-moth.ts.net", result
        assert result["service"] == "zulip-enrollment" and result["environment"] == expected, result
    check_probe(enrolled, "wsl")
    check_probe(dynamic, identity)
    refusal(f"echo 'bad-key' | {admin}", "Expected an OpenSSH Ed25519 public key")
    refusal(f"{dynamic} {dest} 'touch /tmp/escalated'", "stdin only")
    refusal(f"{dynamic} -W localhost:22 {dest} </dev/null", "administratively prohibited")
    enrollment.fail("test -e /tmp/escalated")
    enrollment.succeed(f"rm /var/lib/zulip-enrollment/{identity}")
    refusal(f"{dynamic} {dest} </dev/null", "Permission denied")
    machine.wait_for_unit("NetworkManager.service")
    machine.wait_for_unit("sshd.service")
    machine.wait_for_unit("control-port.service")

    keys = machine.succeed("ssh-keygen -lf ${etc."ssh/authorized_keys.d/sean".source}").splitlines()
    assert sorted(key.split()[1] for key in keys) == [
        "SHA256:80dmtuOKn1ilmxCV1rcrKH8W0jHieygu4yh0ZdKkMQE",
        "SHA256:N5MuDJPMxivMFSMAiTdDM6/QClRKlRBs+8sABimBAps",
    ], keys
    settings = machine.succeed(
        "sshd -T -f ${etc."ssh/sshd_config".source} -C user=sean,host=client,addr=10.177.1.2"
    ).splitlines()
    for setting in (
        "allowusers sean", "permitrootlogin no", "authenticationmethods publickey",
        "pubkeyauthentication yes", "passwordauthentication no", "kbdinteractiveauthentication no",
        "authorizedkeysfile /etc/ssh/authorized_keys.d/%u", "authorizedkeyscommand none", "trustedusercakeys none",
    ):
        name, expected = setting.split(" ", 1)
        actual = [line.partition(" ")[2] for line in settings if line.partition(" ")[0].lower() == name]
        assert actual == [expected], (name, actual)

    machine.succeed(
        'ssh-keygen -q -t ed25519 -N "" -f /tmp/managed',
        'ssh-keygen -q -t ed25519 -N "" -f /tmp/home',
        "mount --bind /tmp/managed.pub /etc/ssh/authorized_keys.d/sean",
        "install -d -m 700 -o sean -g users /home/sean/.ssh",
        "install -m 600 -o sean -g users /tmp/home.pub /home/sean/.ssh/authorized_keys",
        "printf 'test-dolly ' >/tmp/known_hosts; cat /etc/ssh/ssh_host_ed25519_key.pub >>/tmp/known_hosts",
    )

    def add_peer(iface: str, n: int) -> None:
        port = "bridge-port" if iface == "incusbr0" else iface
        machine.succeed(
            f"ip netns add {iface}",
            f"ip link add {port} type veth peer name peer netns {iface}",
            f"ip -n {iface} link set peer up",
            f"ip -n {iface} link set lo up",
            f"ip -n {iface} addr add 10.177.{n}.2/27 dev peer",
            f"ip -n {iface} -6 addr add fd42:{n}::2/80 dev peer nodad",
        )
        if iface == "incusbr0":
            machine.succeed(
                "ip link add incusbr0 type bridge",
                "ip link set bridge-port master incusbr0",
                "ip link set bridge-port up",
            )
        machine.succeed(f"ip link set {iface} up")
        if iface != "home0":
            machine.succeed(
                f"ip addr add 10.177.{n}.1/27 dev {iface}",
                f"ip -6 addr add fd42:{n}::1/80 dev {iface} nodad",
            )

    def login(iface: str, addr: str, source: str, key: str = "managed") -> str:
        return (f"ip netns exec {iface} ssh -F /dev/null -o BatchMode=yes -o ConnectTimeout=2 "
                f"-o IdentitiesOnly=yes -o HostKeyAlias=test-dolly -o UserKnownHostsFile=/tmp/known_hosts "
                f"-o HostKeyAlgorithms=ssh-ed25519 -b {source} -i /tmp/{key} sean@{addr} id -un")

    def allowed(iface: str, n: int) -> None:
        for addr, source in [(f"10.177.{n}.1", f"10.177.{n}.2"), (f"fd42:{n}::1", f"fd42:{n}::2")]:
            assert machine.wait_until_succeeds(login(iface, addr, source), timeout=timedelta(seconds=20)).strip() == "sean"

    def denied(iface: str, dest: str, source: str) -> None:
        probe = f"ip netns exec {iface} nc -nz -w 1 -s {source} {dest}"
        machine.wait_until_succeeds(f"{probe} 2222", timeout=timedelta(seconds=10))
        machine.wait_until_fails(f"{probe} 22", timeout=timedelta(seconds=10))

    def denied_peer(iface: str, n: int) -> None:
        denied(iface, f"10.177.{n}.1", f"10.177.{n}.2")
        denied(iface, f"fd42:{n}::1", f"fd42:{n}::2")

    for iface, n in [("home0", 1), ("tailscale0", 2), ("incusbr0", 3), ("other0", 4)]:
        add_peer(iface, n)

    machine.succeed("nmcli device set home0 managed yes")
    for profile in ("253", "253-away"):
        machine.succeed(
            f"nmcli connection add type ethernet ifname home0 con-name {profile} "
            "connection.autoconnect no ipv4.method manual ipv4.addresses 10.177.1.1/27 "
            "ipv6.method auto ipv6.addresses fd42:1::1/80 "
            "ipv4.routes '10.177.1.0/24 10.177.1.2, 10.177.1.12/32 10.177.1.2' "
            "ipv6.routes 'fd42::/16 fd42:1::2, fd42:1::12/128 fd42:1::2'"
        )

    def activate(profile: str) -> None:
        machine.succeed(f"nmcli -w 15 connection up id {profile} ifname home0")
        active = machine.succeed("nmcli -g GENERAL.CONNECTION device show home0").strip()
        assert active == profile, active

    activate("253-away")
    allowed("tailscale0", 2)
    for iface, n in [("home0", 1), ("incusbr0", 3), ("other0", 4)]:
        denied_peer(iface, n)

    activate("253")
    allowed("home0", 1)
    machine.fail("DBUS_SYSTEM_BUS_ADDRESS=unix:path=/run/missing-nm-bus ${refresh}")
    denied_peer("home0", 1)
    allowed("tailscale0", 2)
    machine.succeed("systemctl reload home-ssh-lan")
    allowed("home0", 1)
    status, error = machine.execute(login("home0", "10.177.1.1", "10.177.1.2", "home") + " 2>&1")
    assert status == 255 and "Permission denied (publickey)" in error, (status, error)
    machine.succeed(
        "ip -n home0 addr add 10.177.1.12/32 dev peer",
        "ip -n home0 -6 addr add fd42:1::12/128 dev peer nodad",
        "ip -n home0 addr add 10.177.1.33/32 dev peer",
        "ip -n home0 -6 addr add fd42:1:0:0:1::2/128 dev peer nodad",
    )
    denied("home0", "10.177.1.1", "10.177.1.12")
    denied("home0", "fd42:1::1", "fd42:1::12")
    denied("home0", "10.177.1.1", "10.177.1.33")
    denied("home0", "fd42:1::1", "fd42:1:0:0:1::2")

    machine.succeed("nmcli device modify home0 +ipv4.addresses 10.177.1.34/28 +ipv6.addresses fd42:1:0:0:1::1/96")
    for dest, source in [("10.177.1.1", "10.177.1.33"), ("fd42:1::1", "fd42:1:0:0:1::2")]:
        machine.wait_until_succeeds(f"ip netns exec home0 nc -nz -w 1 -s {source} {dest} 22", timeout=timedelta(seconds=10))
    machine.succeed("nmcli device modify home0 -ipv4.addresses 10.177.1.34/28 -ipv6.addresses fd42:1:0:0:1::1/96")
    denied("home0", "10.177.1.1", "10.177.1.33")
    denied("home0", "fd42:1::1", "fd42:1:0:0:1::2")

    machine.succeed(
        "ip -n other0 addr add 10.177.1.20/32 dev lo",
        "ip -n other0 -6 addr add fd42:1::20/128 dev lo",
        "ip route add 10.177.1.20/32 via 10.177.4.2 dev other0",
        "ip -6 route add fd42:1::20/128 via fd42:4::2 dev other0",
    )
    denied("other0", "10.177.4.1", "10.177.1.20")
    denied("other0", "fd42:4::1", "fd42:1::20")
    machine.succeed("ip -n home0 -6 addr add fd42:aa::2/64 dev peer nodad")
    def advertise(lifetime: int) -> None:
        config = ("interface peer { AdvSendAdvert on; MaxRtrAdvInterval 4; MinRtrAdvInterval 3; "
                  "AdvDefaultLifetime 0; prefix fd42:aa::/64 { AdvOnLink on; AdvAutonomous off; "
                  f"AdvValidLifetime {lifetime}; AdvPreferredLifetime 0; }}; }};")
        machine.succeed(f"echo '{config}' >/tmp/radvd.conf")
        if lifetime:
            machine.succeed(
                "systemd-run --unit=advertise-prefix ip netns exec home0 "
                "${pkgs.radvd}/bin/radvd -n -m stderr -p /tmp/radvd.pid -C /tmp/radvd.conf"
            )
        else:
            machine.succeed("systemctl kill -s HUP advertise-prefix")

    denied("home0", "fd42:1::1", "fd42:aa::2")
    advertise(60)
    route = "ip -6 route show exact fd42:aa::/64 dev home0"
    machine.wait_until_succeeds(f"{route} | grep -F fd42:aa::/64", timeout=timedelta(seconds=15))
    assert "fd42:aa:" not in machine.succeed("ip -6 addr show dev home0")
    machine.wait_until_succeeds("ip netns exec home0 nc -nz -w 1 -s fd42:aa::2 fd42:1::1 22", timeout=timedelta(seconds=15))
    advertise(0)
    machine.wait_until_fails(f"{route} | grep -F fd42:aa::/64", timeout=timedelta(seconds=15))
    denied("home0", "fd42:1::1", "fd42:aa::2")

    machine.succeed("systemctl stop home-ssh-lan")
    denied_peer("home0", 1)
    allowed("tailscale0", 2)
    machine.succeed("rm -f /run/home-reapplied", "nmcli device reapply home0")
    machine.wait_for_file("/run/home-reapplied", timeout=timedelta(seconds=15))
    denied_peer("home0", 1)
    machine.succeed("systemctl start home-ssh-lan")
    allowed("home0", 1)
    machine.succeed("systemctl reload nftables")
    allowed("home0", 1)
    machine.succeed("systemctl stop nftables")
    denied_peer("tailscale0", 2)
    machine.succeed("systemctl start nftables")
    allowed("home0", 1)
    activate("253-away")
    denied_peer("home0", 1)
    allowed("tailscale0", 2)
    activate("253")
    allowed("home0", 1)

    machine.succeed("nmcli connection modify id 253 connection.id renamed")
    assert machine.succeed("nmcli -g GENERAL.CONNECTION device show home0").strip() == "renamed"
    denied_peer("home0", 1)
    machine.succeed("nmcli connection modify id renamed connection.id 253")
    allowed("home0", 1)

    machine.succeed("ip link delete home0")
    machine.wait_until_succeeds(
        "nft list chain inet dolly_ssh home >/tmp/home-chain && ! grep -q saddr /tmp/home-chain", timeout=timedelta(seconds=15)
    )
    allowed("tailscale0", 2)

    machine.succeed("nmcli connection delete id 253")
    for kind, iface, options in [("wifi", "wlan0", "ssid fixture-ap wifi.mode ap"), ("dummy", "testdummy", "")]:
        machine.succeed(
            f"nmcli connection add type {kind} con-name 253 ifname {iface} {options} "
            "ipv4.method manual ipv4.addresses 10.177.5.1/27 ipv6.method disabled",
            "nmcli -w 30 connection up id 253",
        )
        address = machine.succeed("nmcli -g IP4.ADDRESS connection show --active id 253").strip()
        assert address == "10.177.5.1/27", (kind, address)
        machine.succeed("systemctl reload home-ssh-lan")
        rules = machine.succeed("nft list chain inet dolly_ssh home")
        assert ("ip saddr 10.177.5.0/27 accept" in rules) == (kind == "wifi"), (kind, rules)
        machine.succeed("nmcli connection delete id 253")
  '';
}
