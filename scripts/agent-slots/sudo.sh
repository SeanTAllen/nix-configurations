#!/usr/bin/env bash
set -euo pipefail

# A local password must not enable password login over SSH.
conf=/etc/ssh/sshd_config
drop=$conf.d/00-agent-keys.conf
policy=$'PasswordAuthentication no\nKbdInteractiveAuthentication no'
files=("$conf")
for file in "$conf".d/*.conf; do
  if [[ -e $file || -L $file ]]; then files+=("$file"); fi
done
# sshd -T without connection details cannot check conditional overrides.
directives=$(awk 'tolower($1) ~ /^(include|match)(=|$)/ { print }' "${files[@]}")
if [[ $directives != "Include $conf.d/*.conf" ]]; then
  echo "Check the custom SSH Match or Include directives on $1." >&2
  exit 1
fi

tmp=$(mktemp "$conf.d/.agent-keys.XXXXXXXX")
cleanup() {
  if [[ $tmp -ef $drop ]]; then rm -- "$drop"; fi
  rm -f -- "$tmp"
}
trap cleanup EXIT
printf '%s\n' "$policy" > "$tmp"
chmod 644 "$tmp"
if [[ -e $drop || -L $drop ]]; then
  if [[ ! -f $drop || -L $drop ]] || ! cmp -s "$tmp" "$drop"; then
    echo "Check the existing $drop on $1." >&2
    exit 1
  fi
else
  ln -T "$tmp" "$drop"
fi
sshd -t
effective=$(sshd -T)
for option in 'passwordauthentication no' 'kbdinteractiveauthentication no' 'pubkeyauthentication yes'; do
  grep -Fxq "$option" <<< "$effective" ||
    { echo "Expected SSH setting '$option' on $1." >&2; exit 1; }
done
if ! grep -Eq '^authenticationmethods (any|publickey)$' <<< "$effective"; then
  echo "Check SSH authentication methods on $1." >&2
  exit 1
fi
systemctl reload ssh
trap - EXIT
rm -- "$tmp"

state=$(passwd -S sean)
if [[ $state != "sean P "* ]]; then
  # Connections accepted before the reload can retain the previous policy.
  grace=$(awk '$1 == "logingracetime" {print $2}' <<< "$effective")
  [[ $grace =~ ^[1-9][0-9]*$ ]] ||
    { echo "Check SSH LoginGraceTime on $1 before setting a password." >&2; exit 1; }
  echo "Waiting for pending SSH logins on $1 to expire ($grace seconds)." >&2
  sleep "$grace"
  echo "On the physical host, run this command to set a unique guest password for $1." >&2
  echo "sudo env INCUS_REMOTE=local incus --force-local --project default exec $1 -- passwd sean" >&2
  echo "Then repeat full provisioning." >&2
  exit 1
fi
groups=$(id -nG sean)
if [[ " $groups " != *" sudo "* ]]; then
  usermod -aG sudo sean
fi
