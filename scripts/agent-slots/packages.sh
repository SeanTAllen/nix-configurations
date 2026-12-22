#!/usr/bin/env bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive

packages=(
  sudo tailscale build-essential clang cmake git libclang-rt-dev lldb
  make xz-utils zlib1g-dev python3-pip wget libssl-dev systemtap-sdt-dev gh jq
  file unzip ripgrep rsync ninja-build pkg-config openssh-client iproute2 procps
  qemu-system-x86 qemu-utils expect genisoimage cloud-image-utils libarchive-tools
  bzip2 netpbm docker.io docker-cli docker-buildx python-is-python3 python3-venv
  shellcheck valgrind strace lsof htop man-db manpages time bind9-dnsutils zip tree fd-find
  bash-completion zoxide fzf
)
if [[ $1 == --check ]]; then
  missing=()
  for package in curl ca-certificates "${packages[@]}"; do
    if [[ $(dpkg-query -W -f='${db:Status-Status}' "$package") != installed ]]; then
      missing+=("$package")
    fi
  done
  if (( ${#missing[@]} )); then
    echo "Run full provisioning on $2 for missing Debian packages: ${missing[*]}" >&2
    exit 1
  fi
  exit 0
fi

state=$(systemctl show -p UnitFileState --value tmp.mount)
if [[ $state != masked ]]; then
  systemctl mask tmp.mount
fi
fs=$(findmnt -n -o FSTYPE -T /tmp)
if [[ $fs == tmpfs ]]; then
  echo "Save any files you need from /tmp. On the host, run sudo env INCUS_REMOTE=local incus --force-local --project default restart $1. Repeat full provisioning from the workstation." >&2
  exit 1
fi
root=$(stat -c %d /)
[[ -d /tmp && ! -L /tmp && $(stat -c %d:%a /tmp) == "$root:1777" ]] ||
  { echo "Expected /tmp on the guest root filesystem with mode 1777." >&2; exit 1; }

install_missing() {
  local package
  local -a missing=()
  for package in "$@"; do
    if [[ $(dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null) != installed ]]; then
      missing+=("$package")
    fi
  done
  if (( ${#missing[@]} )); then
    apt-get update -o APT::Update::Error-Mode=any
    apt-get install -y --no-install-recommends --no-upgrade "${missing[@]}"
  fi
}

install_missing curl ca-certificates
key=/usr/share/keyrings/tailscale-archive-keyring.gpg
digest=3e03dacf222698c60b8e2f990b809ca1b3e104de127767864284e6c228f1fb39
if [[ ! -f $key ]]; then
  tmp=$(mktemp)
  trap 'rm -- "$tmp"' EXIT
  curl -fsSL --retry 3 https://pkgs.tailscale.com/stable/debian/trixie.noarmor.gpg -o "$tmp"
  echo "$digest  $tmp" | sha256sum -c -
  install -m 0644 "$tmp" "$key"
fi
echo "$digest  $key" | sha256sum -c -
repo=/etc/apt/sources.list.d/tailscale.list
source="deb [signed-by=$key] https://pkgs.tailscale.com/stable/debian trixie main"
if [[ ! -f $repo ]]; then
  printf '%s\n' "$source" > "$repo"
fi
[[ $(cat "$repo") == "$source" ]] || { echo "Unexpected $repo" >&2; exit 1; }

install_missing "${packages[@]}"

ensure_service() {
  local service=$1 unit_state
  # is-enabled also accepts units enabled only until the next boot.
  unit_state=$(systemctl show -p UnitFileState --value "$service.service")
  if [[ $unit_state != enabled ]]; then
    systemctl enable "$service"
  fi
  systemctl is-active --quiet "$service" || systemctl start "$service"
}

ensure_service tailscaled
state=$(tailscale status --json | jq -er .BackendState)
case "$state" in
  NeedsLogin) tailscale up --ssh=false --advertise-tags=tag:pony-agent ;;
  Running) ;;
  *) echo "Check tailscaled state: $state" >&2; exit 1 ;;
esac
tailscale status --json | jq -e --arg slot "$1" '
  .BackendState == "Running" and .Self.Tags == ["tag:pony-agent"] and
  (.Self.DNSName | split(".")[0]) == $slot' ||
  { echo "Check Tailscale state, guest name and tag on $1" >&2; exit 1; }
tailscale debug prefs | jq -e '.RunSSH == false' ||
  { echo "Check that Tailscale SSH is off on $1" >&2; exit 1; }

ensure_service docker
groups=$(id -nG sean)
if [[ " $groups " != *" docker "* ]]; then
  usermod -aG docker sean
fi
