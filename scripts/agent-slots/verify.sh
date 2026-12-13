#!/usr/bin/env bash
set -euo pipefail
# shellcheck disable=SC1091
source /etc/os-release
[[ $ID:$VERSION_ID == debian:13 && $(systemd-detect-virt) == lxc ]] ||
  { echo "Expected a Debian 13 Incus container" >&2; exit 1; }
[[ $(hostname) == "$1" && $(uname -m) == x86_64 ]] ||
  { echo "Unexpected guest name or architecture" >&2; exit 1; }
[[ $(id -un) == sean && $(id -u) == 1000 && $HOME == /home/sean ]] ||
  { echo "Expected sean with UID 1000 and home /home/sean" >&2; exit 1; }
tailscale status --json | jq -e --arg slot "$1" '
  .BackendState == "Running" and .Self.Tags == ["tag:pony-agent"] and
  (.Self.DNSName | split(".")[0]) == $slot' ||
  { echo "Check Tailscale state, guest name and tag on $1" >&2; exit 1; }
tailscale debug prefs | jq -e '.RunSSH == false' ||
  { echo "Check that Tailscale SSH is off on $1" >&2; exit 1; }
