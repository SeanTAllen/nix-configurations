# Provision a second Pony guest host

Have Sean at the new machine's console with an x86_64 NixOS live USB. The workstation needs a checkout of this repository, `ssh-to-age` and `sops`. Arrange Tailscale admin access to configure tag ownership and access rules and to create an OAuth client for the new guest tag. Keep the USB for recovery. The [Warren configuration](pony-warren/configuration.nix) is a worked example. The repository has no flake option that turns another hostname into a guest host.

## Identify the machine and prepare its configuration

Boot the USB in UEFI mode using the normal boot entry. The disk checks below use the device mounted at `/iso`. In copy-to-RAM mode, `/iso` is a tmpfs. At the live console, run `sudo -i`. Connect Ethernet or use `nmtui` to join Wi-Fi. Check the active connection with `nmcli device status`, its address with `ip -br address`, and name resolution with `getent hosts cache.nixos.org`. Identify the hardware:

```bash
test "$(uname -m)" = x86_64
test -d /sys/firmware/efi/efivars
bootctl status
lsblk -o NAME,PATH,MODEL,SERIAL,SIZE,TRAN,TYPE,FSTYPE,MOUNTPOINTS
findmnt /iso
ls -l /dev/disk/by-id/
nixos-generate-config --no-filesystems --show-hardware-config > /tmp/hardware-configuration.nix
```

Confirm Secure Boot is disabled for the unsigned systemd-boot setup. Record the internal disk's whole-device by-id path, model, serial and size, and identify the separate USB device backing the live system. If any is ambiguous, resolve it at the console before continuing.

You can install at the console, carry the Git bundle on separate media and build the closures on the live machine. To transfer files or closures over SSH instead, generate a temporary Ed25519 key pair on the sending machine with `ssh-keygen -t ed25519 -f ~/.ssh/pony-live-install` using an unused filename. At the live root console run `install -d -m 0700 /root/.ssh`, append the **public** line from `pony-live-install.pub` to `/root/.ssh/authorized_keys`, then run `chmod 0600 /root/.ssh/authorized_keys` and `systemctl start sshd`. Read the live server's fingerprint with `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`. Keep the temporary private key on the sender.

On the sender add this entry near the top of `~/.ssh/config`, replacing `LIVE_IP` with the address from the live console:

```sshconfig
Host pony-live
    HostName LIVE_IP
    User root
    IdentityFile ~/.ssh/pony-live-install
    IdentitiesOnly yes
    ForwardAgent no
    ControlPath none
    HostKeyAlias pony-live
    HostKeyAlgorithms ssh-ed25519
    UserKnownHostsFile ~/.ssh/pony-live.known_hosts
    GlobalKnownHostsFile /dev/null
    StrictHostKeyChecking yes
```

Start with a new `pony-live.known_hosts` file. Run `ssh -o StrictHostKeyChecking=ask pony-live id -u`. Accept the key only if the fingerprint matches the live console. Expect `0`. Subsequent `ssh`, `scp` and `nix copy` commands using this alias check the server's key against the pin in `pony-live.known_hosts`. The installed system will have its own key. After the live session ends, remove the temporary client key, pin and SSH config entry from the sender.

On the workstation, create a branch and a new host directory. Choose the hostname with Sean. In the commands below, set `host` to that name in each shell that uses it. Copy in the generated hardware file. Use Warren’s files as examples. Copy host-specific modules, guest scripts and tests into paths for the new host, or parameterize shared files so Warren keeps its existing settings. Add a [flake target](../flake.nix) with the pinned disko and sops-nix modules. Adapt [disk.nix](pony-warren/disk.nix) to the recorded disk. Keep the EFI partition and the Btrfs root, home, Nix store and Incus subvolumes. Set the new hostname, systemd-boot, NetworkManager, Tailscale, the shared [host SSH module](../modules/host-ssh.nix) and Sean's verified admin public key. Include the [Incus configuration](pony-warren/incus.nix) with a bridge subnet clear of the new machine's LAN, tailnet routes and other bridges. Keep Git in the host system packages for the installed checkout. Commit this **host-only revision** with the guest module and its secret declarations omitted.

Prepare the guest configuration separately for activation after first boot:

- Choose how many concurrent development workloads the machine's CPU, memory and storage can support. Give each slot a unique name and map it to a local image alias in [lifecycle.py](pony-warren/guests/lifecycle.py). Warren uses `pony-dev-ubuntu-26.04`, `pony-dev-alpine-3.24` and `pony-dev-fedora-45`. Two independently reservable Ubuntu slots, for example, can both use `pony-dev-ubuntu-26.04`.
- Adapt [guests.nix](pony-warren/guests.nix), the [lifecycle scripts](pony-warren/guests/) and their tests together. Check the forced-command account, sudo rule, operator public keys, slot and enrollment-name validation, generation property, key file, state directory, runtime secret paths and cleanup unit names. Image builders must take the shared lock at the same path where image cleanup takes the exclusive lock. Check the new paths and names in the [VM test](../tests/pony-warren.nix) and [lifecycle tests](../tests/warren/). Register the new test and its inputs alongside Warren's existing CI checks.
- Give this host's guests their own tailnet tag. Configure tag ownership, operator access to TCP 22 on host and guests, and an OAuth client with write access to `auth_keys` and `devices:core` scoped to the new guest tag. Set that exact tag in the new host's [tailnet code](pony-warren/guests/tailnet.py). Enroll the host separately under its own machine identity.

## Build before erasing the disk

On the workstation, in the clean host-only checkout, bundle the named branch at the reviewed commit. Record the branch name and revision it prints. The bundle includes that branch's history and the committed lockfile.

```bash
set -euo pipefail
branch=$(git symbolic-ref --short HEAD)
git rev-parse "refs/heads/$branch"
echo "$branch"
git bundle create /tmp/host-only.bundle "refs/heads/$branch"
git bundle verify /tmp/host-only.bundle
```

Copy the bundle from removable media to `/tmp/host-only.bundle` on the installer or run `scp /tmp/host-only.bundle pony-live:/tmp/host-only.bundle`. Keep it outside `/mnt` until partitioning has finished. If building on the live machine, set `branch` and `reviewed` to the branch name and full commit ID recorded on the workstation. At the live console, run:

```bash
set -euo pipefail
git clone --branch "$branch" /tmp/host-only.bundle /tmp/host-config
cd /tmp/host-config
test "$(git rev-parse HEAD)" = "$reviewed"
```

Enable the Nix command and flakes in any installer shell used for evaluation or builds with `export NIX_CONFIG="experimental-features = nix-command flakes"`. Run all five [repository evaluations](../AGENTS.md) from a clean checkout of the reviewed host-only revision. On an x86_64 Linux builder at that same revision, evaluate the new target and build its system and disk installer. For a live build, run these commands from `/tmp/host-config`:

```bash
set -euo pipefail
target=".#nixosConfigurations.$host.config"
git rev-parse HEAD
evaluated_host=$(nix eval --raw "$target.networking.hostName")
evaluated_disk=$(nix eval --raw "$target.disko.devices.disk.main.device")
printf 'Host %s\nDisk %s\n' "$evaluated_host" "$evaluated_disk"
system=$(nix build --no-link --print-out-paths "$target.system.build.toplevel")
partition=$(nix build --no-link --print-out-paths "$target.system.build.destroyFormatMount")
test -x "$system/bin/switch-to-configuration"
test -x "$partition/bin/disko-destroy-format-mount"
```

Compare both evaluations with the hostname and disk recorded at the console. Inspect the generated partition script and the partition layout. Record the exact revision and both store paths. If you built elsewhere, check the available space in the live Nix store and run `nix copy --to ssh://root@pony-live "$system" "$partition"` from the builder using its pinned installer connection.

## Install at the live console

As root, set `disk`, `system` and `partition` to the verified by-id path and the two built store paths. Run:

```bash
set -euo pipefail
nix-store --check-validity "$system" "$partition"
readlink -f "$disk"
lsblk -o NAME,MODEL,SERIAL,SIZE,TRAN,TYPE,FSTYPE,MOUNTPOINTS "$disk"
lsblk -s -o NAME,MODEL,SERIAL,TRAN "$(findmnt -nro SOURCE /iso)"
findmnt -R /mnt || true
swapon --show
```

Match the target to the recorded disk again. Check that its descendants have no mounts, active swap, or device-mapper, RAID or encrypted-volume holders, that the USB is a different disk, and that `/mnt` is empty and unused. Get Sean's confirmation that this exact disk can be erased. Run the following only after these checks:

```bash
"$partition/bin/disko-destroy-format-mount"
findmnt -R /mnt -o TARGET,SOURCE,FSTYPE,FSROOT
```

Expect a FAT EFI filesystem at `/mnt/boot` and the intended Btrfs subvolumes at `/mnt`, `/mnt/home`, `/mnt/nix` and `/mnt/var/lib/incus`. At the live console set `branch` and `reviewed` to the branch name and full commit ID from the workstation. Install the checkout and restore the repository's canonical origin:

```bash
set -euo pipefail
mkdir -p /mnt/etc
git clone --branch "$branch" /tmp/host-only.bundle /mnt/etc/nixos
test "$(git -C /mnt/etc/nixos rev-parse HEAD)" = "$reviewed"
git -C /mnt/etc/nixos remote set-url origin git@github.com:SeanTAllen/nix-configurations.git
```

For Wi-Fi, select the active persistent NetworkManager profile by UUID (`nmcli -f NAME,UUID,TYPE,DEVICE connection show --active`). Verify autoconnect and that the profile holds the required authentication privately. Copy only its corresponding keyfile directly to the same path beneath `/mnt` with `install -D -o root -g root -m 600`. Keep credentials out of shell arguments, transcripts, Git and the Nix store. For LAN SSH the [firewall rules](../modules/home-ssh.py) require an active Ethernet or Wi-Fi connection whose NetworkManager profile ID is exactly `253` and a directly connected source subnet. Configure that profile on the trusted LAN, or use the console until tailnet SSH is reachable.

Generate the installed identity once, on the target:

```bash
install -d -m 0755 /mnt/etc/ssh
key=/mnt/etc/ssh/ssh_host_ed25519_key
test ! -e "$key"
ssh-keygen -q -t ed25519 -N '' -f "$key"
ssh-keygen -lf "$key.pub"
cat "$key.pub"
nixos-install --root /mnt --system "$system" --no-root-passwd --no-channel-copy
nixos-enter --root /mnt -c 'passwd sean'
test -f /mnt/boot/EFI/systemd/systemd-bootx64.efi
ls /mnt/boot/loader/entries/*.conf
```

Sean enters the console/sudo password privately. On the workstation save the public key from the trusted console as `installed.pub`, check its fingerprint against the console, and make a pin for the installed host:

```bash
ssh-keygen -lf installed.pub
awk -v host="$host" '{print host, $1, $2}' installed.pub > installed.known_hosts
ssh-to-age < installed.pub
```

On the workstation add that age recipient and Sean's recovery recipient to a new, exact rule in [.sops.yaml](../.sops.yaml) for the new host's secret file. Run `mkdir -p "secrets/$host"`. Sean runs `sops "secrets/$host/guest-lifecycle.yaml"` and enters `client_id` and `client_secret` privately. Commit the encrypted file, rule and completed guest configuration together. The installed host's plaintext private key stays on the target.

From a clean checkout of the reviewed full revision, run the five [repository evaluations](../AGENTS.md) again. Set `target=".#nixosConfigurations.$host.config"` and run `nix eval --raw "$target.system.build.toplevel.drvPath"` and `nix build --no-link --print-out-paths "$target.system.build.toplevel"`. Run the new host's adapted [lifecycle and VM checks](../tests/test-pony-warren.sh) on an x86_64 Linux KVM builder, including its recipient test against the committed ciphertext and rule. Confirm the recipients are the new host and Sean's recovery identity. Record the tested commit for activation.

## Boot and activate the guest service

Power down, remove the live USB and boot the internal disk. If boot fails, use the firmware menu to select the installed EFI entry. If recovery needs the USB, boot it in UEFI mode, identify the disk again, and mount the existing Btrfs subvolumes and EFI partition at their installation paths under `/mnt`. Preserve the filesystems and the installed SSH key. Inspect the installed checkout and boot entries before repairing the installation. If only remote access fails, continue at the installed console.

At the installed console check `hostnamectl --static`, `findmnt -R /`, `nmcli connection show --active` and `sudo -v`. Confirm the hostname, EFI mount, Incus subvolume and intended network. Enroll the host with `sudo tailscale up` and have Sean complete login. Record the host's own address from `tailscale ip -4`. On the workstation set `address` to that address and verify OpenSSH access using the console pin:

```bash
host_ssh=(ssh -o StrictHostKeyChecking=yes -o GlobalKnownHostsFile=/dev/null
          -o UserKnownHostsFile="$PWD/installed.known_hosts" -o HostKeyAlias="$host"
          -o HostKeyAlgorithms=ssh-ed25519 -o ControlPath=none -o ForwardAgent=no)
"${host_ssh[@]}" "sean@$address" hostname
```

Expect the new hostname. On the installed host verify `sudo incus storage show default` reports Btrfs and `sudo incus network show incusbr0` reports the configured subnet and NAT. On the workstation bundle the named branch at the tested full revision into `/tmp/full.bundle` as above. Transfer it over the installed host's pinned connection:

```bash
"${host_ssh[@]}" "sean@$address" 'umask 077 && cat > ~/full.bundle' < /tmp/full.bundle
```

On the host, set `branch` to the branch in the full bundle and `reviewed` to the tested full commit ID. Activate that revision:

```bash
set -euo pipefail
cd /etc/nixos
sudo git fetch "$HOME/full.bundle" "refs/heads/$branch"
test "$(sudo git rev-parse FETCH_HEAD)" = "$reviewed"
sudo git merge --ff-only "$reviewed"
test "$(sudo git rev-parse HEAD)" = "$reviewed"
sudo nixos-rebuild switch --flake ".#$host"
```

Verify the secret files declared by the new module exist and are root-only without printing their contents. Check `systemctl --failed` and the new registration and image cleanup timers with `systemctl list-timers --all`.

## Build guest images and verify the guests start after a host reboot

On the installed host, in the reviewed [wsl-environments checkout](https://github.com/SeanTAllen/wsl-environments/tree/main/incus/pony), set `images_lock` to the full path of the new host's cleanup lock. Build from the repository root:

```bash
(
    set -euo pipefail
    for distro in ubuntu-26.04 alpine-3.24 fedora-45; do
        sudo flock --shared "$images_lock" bash incus/pony/build-image.sh "$distro"
    done
    sudo incus --project default image alias list
)
```

Check the alias and fingerprint for every distinct image in the slot map. The builder runs its distro checks before promoting the image. On an authorized operator workstation, reserve the new slots and connect to the new forced-command account using the verified host key. For each slot run `create-env SLOT` over the pinned management connection. Save each successful response separately, including its generation, address and complete guest known-hosts line. Use that pin and address to SSH directly as `pony`. Check `id`, `cat /etc/os-release`, `command -v clang` and writable workspace access. Check a push to a disposable Git repository using a dedicated, short-lived forwarded SSH agent containing only the key for that repository. Verify the pushed ref from the workstation.

On a reserved slot containing only disposable test work, run `dispose-env SLOT GENERATION` with the saved generation. Confirm the old instance and its tailnet registration were removed. For pending registration cleanup, inspect the cleanup service journal and the candidate device in the tailnet admin console. Remove the registration only after confirming it belongs to the discarded generation. Once resolved, remove only the corresponding `.pending` file named in the journal. Recreate the slot, confirm the generation changed and replace its saved address and pin. Leave one tested guest running in each slot. Exercise a representative development workload at the planned concurrency before publishing that limit.

Record the host's `/proc/sys/kernel/random/boot_id`. Reboot the **host**, reconnect using its installed pin and confirm the boot ID changed. Before running another `create-env`, connect directly to each saved guest address with its saved host key and run `id -un` and `cat /etc/os-release`. For each guest, `id -un` must print `pony` and `/etc/os-release` must identify the distro assigned to its slot. A manager call can start a stopped guest and conceal a reboot failure. On the host recheck the EFI and Incus mounts, the default pool, running instances, SSH and Tailscale, failed units and both cleanup timers. Once the checks pass, release the reservations and publish the verified slot names, image aliases and concurrent capacity.
