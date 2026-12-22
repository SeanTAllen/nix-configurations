#!/usr/bin/env bash
set -euo pipefail

slot=$1
expected=$2
packages=$3
admin=$4
sudo_setup=$5
host=$(hostname)
case "$host:$slot" in
  agent-host-1:agent-host-1a|agent-host-2:agent-host-2[ab]|agent-host-4:agent-host-4[ab]) ;;
  *) echo "Refusing to provision $slot on $host" >&2; exit 1 ;;
esac

# Only sudo needs the terminal. A background Incus read can stop the startup check.
exec </dev/null
# INCUS_REMOTE can redirect Incus even with --force-local.
export INCUS_REMOTE=local
incus=(incus --force-local --project default)
inherited=$("${incus[@]}" profile device list default)
if grep -Fxq kvm <<< "$inherited"; then
  echo "Refusing to override KVM from the default profile." >&2
  exit 1
fi
instances=$("${incus[@]}" list --format csv,noheader -c n)
if ! grep -Fxq "$slot" <<< "$instances"; then
  if [[ -n $expected ]]; then
    echo "Refusing to recreate pinned slot $slot" >&2
    exit 1
  fi
  "${incus[@]}" launch images:debian/13/cloud "$slot" -c security.privileged=false
fi
privileged=$("${incus[@]}" config get "$slot" security.privileged --expanded)
[[ -z $privileged || $privileged == false ]] ||
  { echo "Expected an unprivileged guest on $slot" >&2; exit 1; }

guest() {
  "${incus[@]}" exec "$slot" -T -- "$@"
}

echo "Waiting for cloud-init on $slot"
timeout --foreground --kill-after=10 300 "${incus[@]}" exec "$slot" -T -- cloud-init status --wait
# shellcheck disable=SC2016
guest bash -e -o pipefail -c '
  . /etc/os-release
  [[ $(hostname) == "$1" && $ID:$VERSION_ID == debian:13 ]] ||
    { echo "Unexpected guest name or OS" >&2; exit 1; }
  [[ $(systemd-detect-virt) == lxc && $(uname -m) == x86_64 ]] ||
    { echo "Expected an x86_64 Incus container" >&2; exit 1; }
  # A pending Incus configuration change can differ from the running UID map.
  read -r inside outside _ < /proc/self/uid_map
  [[ $inside == 0 && $outside =~ ^[1-9][0-9]*$ ]] ||
    { echo "Expected guest root to map to a nonzero host UID" >&2; exit 1; }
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
echo "Checking KVM access on $slot"
[[ $("${incus[@]}" list --format csv,noheader -c P "^$slot$") == default ]] ||
  { echo "Expected only the default profile on $slot" >&2; exit 1; }
devices=$("${incus[@]}" config device list "$slot")
kvm=(source=/dev/kvm path=/dev/kvm uid=1000 mode=0600 required=false)
attach=false
if grep -Fxq kvm <<< "$devices"; then
  for setting in type=unix-char "${kvm[@]}"; do
    value=$("${incus[@]}" config device get "$slot" kvm "${setting%%=*}")
    if [[ $value != "${setting#*=}" ]]; then
      echo "Unexpected KVM configuration on $slot. Expected $setting." >&2
      exit 1
    fi
  done
else
  if ! guest test ! -e /dev/kvm || ! guest test ! -L /dev/kvm; then
    echo "Cannot attach KVM. Check the existing /dev/kvm on $slot." >&2
    exit 1
  fi
  attach=true
fi

echo "Checking packages and Tailscale on $slot"
guest bash -c "$packages" bash "$slot"
guest bash -c "$sudo_setup" bash "$slot"
if [[ $attach == true ]]; then
  "${incus[@]}" config device add "$slot" kvm unix-char "${kvm[@]}"
fi

probe=$(cat <<'CHECK_VM'
for tool in qemu-img expect xz bsdtar bunzip2 rsync git ssh scp ssh-keygen \
    curl python3 genisoimage cloud-localds pnmtopng sha256sum tar cmp pgrep pkill ss; do
  command -v "$tool" >/dev/null || { echo "Missing VM tool: $tool" >&2; exit 1; }
done
[[ -c /dev/kvm && $(stat -c '%u:%a' /dev/kvm) == 1000:600 ]] ||
  { echo "Expected /dev/kvm owned by UID 1000 with mode 0600." >&2; exit 1; }
api=$(python3 -I -c 'import fcntl, os; print(fcntl.ioctl(os.open("/dev/kvm", os.O_RDWR), 0xAE00))')
[[ $api == 12 ]] || { echo "Unexpected KVM API version: $api" >&2; exit 1; }
for vm in qemu-system-x86_64 qemu-system-i386; do
  printf 'quit\n' | timeout --kill-after=5 15 "$vm" -accel kvm -S -nodefaults -display none -monitor stdio >/dev/null || {
    status=$?
    echo "$vm probe failed with status $status" >&2
    exit "$status"
  }
  echo "$vm started with KVM API $api as $(id -un)"
done
docker=(timeout --kill-after=5 20 docker --host unix:///var/run/docker.sock)
engine=$("${docker[@]}" info --format '{{.Name}} {{.Driver}}')
[[ $engine == "$1 overlay2" ]] ||
  { echo "Expected Docker on $1 with overlay2. Got $engine." >&2; exit 1; }
"${docker[@]}" buildx version
CHECK_VM
)
guest /usr/sbin/runuser -u sean -- bash -eo pipefail -c "$probe" bash "$slot"
printf '\nSLOT_KEY %s\n' "$blob"
