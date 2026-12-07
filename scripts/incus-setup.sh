#!/bin/sh
# Creates the dev profile and the long-lived containers on a fresh Incus.
# Run once, after the images have been built and imported (see the
# distrobuilder definitions in the wsl-environments repo).
set -eu

incus profile create dev

# Docker inside the containers. Don't set security.privileged=true or an
# unconfined AppArmor profile to make Docker work; both break things on the
# host.
incus profile set dev security.nesting=true
incus profile set dev security.syscalls.intercept.mknod=true
incus profile set dev security.syscalls.intercept.setxattr=true

# Shared directory between the host and the containers.
mkdir -p "$HOME/shared"
incus profile device add dev shared disk \
  source="$HOME/shared" path=/shared shift=true

# The desktop: niri's Wayland socket and the GPU, so GUI programs and the
# clipboard work from inside the containers. The socket name must match
# $WAYLAND_DISPLAY on the host.
incus profile device add dev wayland proxy bind=instance \
  connect=unix:/run/user/1000/wayland-1 \
  listen=unix:/run/user/1000/wayland-1 \
  uid=1000 gid=1000 mode=0700 security.uid=1000 security.gid=1000
incus profile device add dev gpu gpu

# The addresses must match networking.hosts in modules/incus.nix.
incus init arch-daily pony-dolly --profile default --profile dev --profile pony-browser
profiles=$(incus profile list --format=csv --columns=n)
if printf '%s\n' "$profiles" | grep -Fxq pony-zulip; then
  incus profile add pony-dolly pony-zulip
fi
incus config device override pony-dolly eth0 ipv4.address=10.0.100.10
# Only Sean should own /dev/kvm. Match his UID in wsl-environments/arch-daily-feb2025/incus.yaml.
incus config device add pony-dolly kvm unix-char \
  source=/dev/kvm path=/dev/kvm uid=1000 mode=0600 required=false
incus start pony-dolly

incus init arch-antithesis antithesis-dolly --profile default --profile dev --profile antithesis-browser
incus config device override antithesis-dolly eth0 ipv4.address=10.0.100.11
incus start antithesis-dolly
