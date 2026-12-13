#!/usr/bin/env bash
set -euo pipefail

slot=$1
expected=$2
packages=$3
admin=$4
[[ $(hostname) == agent-host-4 && $slot =~ ^agent-host-4[ab]$ ]] || exit 1

# Only sudo needs the terminal. A background Incus read can stop the startup check.
exec </dev/null
instances=$(incus list --format csv,noheader -c n)
if ! grep -Fxq "$slot" <<< "$instances"; then
  if [[ -n $expected ]]; then
    echo "Refusing to recreate pinned slot $slot" >&2
    exit 1
  fi
  incus launch images:debian/13/cloud "$slot"
fi

guest() {
  incus exec "$slot" -T -- "$@"
}

echo "Waiting for cloud-init on $slot"
timeout --foreground --kill-after=10 300 incus exec "$slot" -T -- cloud-init status --wait
# shellcheck disable=SC2016
guest bash -e -o pipefail -c '
  . /etc/os-release
  [[ $(hostname) == "$1" && $ID:$VERSION_ID == debian:13 ]] ||
    { echo "Unexpected guest name or OS" >&2; exit 1; }
  [[ $(systemd-detect-virt) == lxc && $(uname -m) == x86_64 ]] ||
    { echo "Expected an x86_64 Incus container" >&2; exit 1; }
  [[ $(id -u sean) == 1000 ]] ||
    { echo "Expected UID 1000 for sean" >&2; exit 1; }
  cut -d " " -f 1,2 /home/sean/.ssh/authorized_keys | grep -Fx "ssh-ed25519 $2" >/dev/null ||
    { echo "Missing active admin key" >&2; exit 1; }
  systemctl is-active --quiet ssh ||
    { echo "Guest SSH service is inactive" >&2; exit 1; }
' bash "$slot" "$admin"
key=$(guest cat /etc/ssh/ssh_host_ed25519_key.pub)
read -r kind blob _ <<< "$key"
[[ $kind == ssh-ed25519 && -n $blob ]]
if [[ -n $expected && $expected != "$blob" ]]; then
  echo "SSH host key changed for $slot" >&2
  exit 1
fi
echo "Checking packages and Tailscale on $slot"
guest bash -c "$packages" bash "$slot"
printf '\nSLOT_KEY %s\n' "$blob"
