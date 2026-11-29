import json


def check_warren(image: str, keys: str) -> None:
    machine.wait_for_unit("incus-preseed.service")
    machine.wait_for_unit("sshd.service")
    machine.succeed("mountpoint /var/lib/incus")
    pool = json.loads(machine.succeed("incus query /1.0/storage-pools/default"))
    assert pool["driver"] == "btrfs", pool
    assert pool["config"]["source"] == "/var/lib/incus/storage-pools/default", pool
    machine.succeed("btrfs subvolume show /var/lib/incus/storage-pools/default")
    assert not machine.succeed("incus config get core.https_address").strip()
    fingerprints = machine.succeed(f"ssh-keygen -lf {keys}").splitlines()
    assert [key.split()[1] for key in fingerprints] == [
        "SHA256:80dmtuOKn1ilmxCV1rcrKH8W0jHieygu4yh0ZdKkMQE"
    ], fingerprints

    machine.succeed(
        "ip netns add upstream",
        "ip link add home0 type veth peer name uplink netns upstream",
        "ip -n upstream addr add 192.0.2.2/24 dev uplink",
        "ip -n upstream link set uplink up",
        "ip -n upstream link set lo up",
        "nmcli con add type ethernet ifname home0 con-name 253 "
        "ipv4.method manual ipv4.addresses 192.0.2.1/24 ipv6.method disabled",
        "nmcli con up 253",
        """ip netns exec upstream socat TCP-LISTEN:9000,reuseaddr,fork """
        """SYSTEM:'echo "$SOCAT_PEERADDR"' </dev/null >/tmp/responder.log 2>&1 &""",
        "ssh-keygen -q -t ed25519 -N '' -f /tmp/operator",
        "mount --bind /tmp/operator.pub /etc/ssh/authorized_keys.d/sean",
        "printf 'warren ' >/tmp/pin; cat /etc/ssh/ssh_host_ed25519_key.pub >>/tmp/pin",
    )
    ssh = ("ip netns exec upstream ssh -F /dev/null -o BatchMode=yes -o IdentitiesOnly=yes "
           "-o HostKeyAlias=warren -o UserKnownHostsFile=/tmp/pin -o ConnectTimeout=3")
    machine.wait_until_succeeds(f"{ssh} -i /tmp/operator sean@192.0.2.1 true")
    machine.succeed("ssh-keygen -q -t ed25519 -N '' -f /tmp/other")
    rc, message = machine.execute(f"{ssh} -i /tmp/other sean@192.0.2.1 true 2>&1")
    assert rc and "Permission denied (publickey)" in message, message

    machine.succeed("socat TCP-LISTEN:9022,reuseaddr,fork EXEC:true </dev/null >/tmp/host-listener.log 2>&1 &")
    machine.wait_until_succeeds("nc -zw 1 127.0.0.1 9022")
    machine.succeed(f"incus image import {image} --alias fixture")
    guests = ("first", "second")
    addresses = {}
    namespaces = {}
    for guest in guests:
        machine.succeed(f"incus launch fixture {guest}")
        machine.wait_until_succeeds(f"incus exec {guest} --disable-stdin -- /bin/ip -4 route | grep '^default via 10.77.0.1'")
        mapping = machine.succeed(f"incus exec {guest} --disable-stdin -- /bin/cat /proc/self/uid_map").split()
        assert int(mapping[0]) == 0 and int(mapping[1]) != 0, mapping
        state = json.loads(machine.succeed(f"incus query /1.0/instances/{guest}/state"))
        addresses[guest] = next(a["address"] for a in state["network"]["eth0"]["addresses"] if a["family"] == "inet")
        namespaces[guest] = f"nsenter -t {state['pid']} -n"
        assert machine.succeed(f"incus exec {guest} --disable-stdin -- /bin/cat /etc/resolv.conf").strip() == "nameserver 10.77.0.1"
        assert machine.succeed(f"{namespaces[guest]} nc -w 3 192.0.2.2 9000 </dev/null").strip() == "192.0.2.1"
        machine.succeed(f"ping -c 1 -W 2 {addresses[guest]}")
        machine.succeed(f"incus storage volume show default container/{guest}")
    assert addresses["first"] != addresses["second"]
    for guest, peer in (guests, tuple(reversed(guests))):
        source = namespaces[guest]
        for protocol in ("+notcp", "+tcp"):
            answer = machine.succeed(f"{source} dig @10.77.0.1 {peer}.incus A +short {protocol}")
            assert answer.strip() == addresses[peer], answer
        machine.fail(f"{source} ping -c 1 -W 1 {addresses[peer]}")
        machine.fail(f"{source} nc -zw 2 10.77.0.1 9022")
        for dest in ("10.77.0.1", "192.0.2.1"):
            machine.fail(f"{source} nc -zw 2 {dest} 22")
    machine.succeed("incus exec first --disable-stdin -- /bin/sh -c 'echo kept >/work'")
    machine.succeed("incus stop first --force", "incus start first")
    assert machine.succeed("incus exec first --disable-stdin -- /bin/cat /work").strip() == "kept"
