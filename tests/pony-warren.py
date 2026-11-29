import json


def check_warren(image: str, fake_tailnet: str, keys: str) -> None:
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
    ssh = ("ip netns exec upstream ssh -n -F /dev/null -o BatchMode=yes -o IdentitiesOnly=yes "
           "-o HostKeyAlias=warren -o UserKnownHostsFile=/tmp/pin -o ConnectTimeout=3")
    machine.wait_until_succeeds(f"{ssh} -i /tmp/operator sean@192.0.2.1 true")
    machine.succeed("ssh-keygen -q -t ed25519 -N '' -f /tmp/other")
    rc, message = machine.execute(f"{ssh} -i /tmp/other sean@192.0.2.1 true 2>&1")
    assert rc and "Permission denied (publickey)" in message, message

    machine.succeed(
        "printf 'restrict ' >/tmp/env.pub; cat /tmp/other.pub >>/tmp/env.pub",
        "mount --bind /tmp/env.pub /etc/ssh/authorized_keys.d/warren-env",
        'test "$(cat /run/secrets/pony-warren/client_secret)" = test-secret',
    )
    machine.fail("su -s /bin/sh warren-env -c 'cat /run/secrets/pony-warren/client_secret'")
    manager = f"{ssh} -i /tmp/other warren-env@192.0.2.1"
    rc, message = machine.execute(f"{manager} arbitrary 2>&1")
    assert rc and "Use create-env SLOT" in message, message
    rc, message = machine.execute(f"{manager} create-env other 2>&1")
    assert rc and "Choose one of pony-warren-" in message, message
    rc, message = machine.execute(f"{ssh} -i /tmp/operator warren-env@192.0.2.1 arbitrary 2>&1")
    assert rc and "Permission denied (publickey)" in message, message
    rc, message = machine.execute(f"{manager.replace('warren-env@', '-W localhost:22 warren-env@')} </dev/null 2>&1")
    assert rc and "administratively prohibited" in message, message
    machine.fail("su -s /bin/sh warren-env -c 'sudo -n id'")
    machine.succeed("socat TCP-LISTEN:9022,reuseaddr,fork EXEC:true </dev/null >/tmp/host-listener.log 2>&1 &")
    machine.wait_until_succeeds("nc -zw 1 127.0.0.1 9022")
    machine.succeed(f"incus image import {image} --alias fixture")
    slot = "pony-warren-alpine-3-24"
    machine.succeed(f"incus init fixture {slot}")
    rc, message = machine.execute(f"{manager} create-env {slot} 2>&1")
    assert rc and "An unmanaged instance already uses this name" in message, message
    machine.succeed(f"incus info {slot}", f"incus delete {slot}")
    machine.succeed(
        f"mount --bind {fake_tailnet} /nix/store/*-pony-warren-lifecycle/tailnet.py",
        "incus image alias create pony-dev-alpine-3.24 $(incus image list fixture -c F -f csv)",
    )
    rc, partial = machine.execute(f"{manager} create-env {slot} 2>&1")
    assert rc and "Incus exec failed" in partial, partial
    generation = next(line.split()[1] for line in partial.splitlines() if line.startswith("generation "))
    machine.fail(f"incus exec {slot} -- sh -c 'test -f /run/pony-sshd-keys-active'")
    created = machine.succeed(f"{manager} create-env {slot}")
    assert f"generation {generation}\n" in created, created
    assert "AuthorizedKeysFile /etc/ssh/pony_authorized_keys" in machine.succeed(
        f"incus exec {slot} -- cat /run/active-sshd-config"
    )
    assert "address 100.64.0.9" in created and f"known_hosts {slot} ssh-ed25519 " in created, created
    machine.succeed(
        f"incus exec {slot} -- cat /etc/ssh/pony_authorized_keys | cmp - /etc/pony-warren/guest.keys",
        f"incus exec {slot} -- sh -c 'echo retained > /work'",
        f"incus stop {slot} --force",
    )
    assert machine.succeed(f"{manager} create-env {slot}") == created
    assert machine.succeed(f"incus exec {slot} -- cat /work").strip() == "retained"
    machine.succeed(f"incus stop {slot} --force", f"{manager} dispose-env {slot} {generation}",
                    "test ! -f /run/warren-test-device")
    machine.fail(f"incus info {slot}")
    machine.succeed("systemctl is-enabled pony-warren-registration-cleanup.timer",
                    "systemctl start pony-warren-registration-cleanup.service")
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
    check_image_cleanup()


def check_image_cleanup() -> None:
    unit = "pony-warren-image-cleanup"
    state = "/var/lib/pony-warren/unused-images.json"
    machine.succeed(f"systemctl is-active {unit}.timer",
                    f"test \"$(systemctl show -p Persistent --value {unit}.timer)\" = yes",
                    f"systemctl cat {unit}.timer | grep -Fx OnCalendar=daily",
                    "incus stop first --force")
    images = {}
    for label in ("discard", "rollback", "foreign", "snapshot", "unowned"):
        marker = f"pony.build-id={label}" if label != "unowned" else "fixture=unowned"
        machine.succeed(f"incus publish first --alias prune-{label} {marker}")
        images[label] = machine.succeed(f"incus image list prune-{label} -c F -f csv").strip()
        assert len(images[label]) == 64
    assert len(set(images.values())) == len(images)
    project = "incus --project other"
    machine.succeed("incus project create other -c features.images=false -c features.profiles=false",
                    f"{project} init {images['snapshot']} sleeper",
                    f"{project} snapshot create sleeper keep",
                    f"{project} config set sleeper volatile.base_image {images['foreign']}")
    foreign = json.loads(machine.succeed("incus query '/1.0/instances/sleeper?project=other&recursion=1'"))
    assert foreign["status"] == "Stopped"
    assert foreign["config"]["volatile.base_image"] == images["foreign"]
    assert foreign["snapshots"][0]["config"]["volatile.base_image"] == images["snapshot"]
    machine.succeed(f"incus image alias create {images['discard']} {images['rollback']}")
    for label in ("discard", "foreign", "snapshot", "unowned"):
        machine.succeed(f"incus image alias delete prune-{label}")
    machine.succeed(f"systemctl start {unit}.service")
    observed = json.loads(machine.succeed(f"cat {state}"))
    assert set(observed) == {images["discard"]}, observed
    machine.succeed(f"jq 'map_values(1)' {state} >/tmp/aged && cat /tmp/aged > {state}",
                    f"systemctl start {unit}.service")
    remaining = set(machine.succeed("incus image list -c F -f csv").splitlines())
    assert images["discard"] not in remaining
    assert {images[k] for k in ("rollback", "foreign", "snapshot", "unowned")} <= remaining
