set -eu
keyfile=/etc/ssh/pony_authorized_keys
config=/etc/ssh/sshd_config
keys=$(mktemp /etc/ssh/pony-keys.XXXXXX)
new_config=
trap 'rm -f "$keys"; if [ -n "$new_config" ]; then rm -f "$new_config"; fi' EXIT
cat >"$keys"
chmod 0644 "$keys"
mv "$keys" "$keyfile"

if ! /usr/sbin/sshd -T | grep -ixq "AuthorizedKeysFile $keyfile"; then
    new_config=$(mktemp /etc/ssh/pony-sshd.XXXXXX)
    { printf 'AuthorizedKeysFile %s\n' "$keyfile"; cat "$config"; } >"$new_config"
    /usr/sbin/sshd -t -f "$new_config"
    rm -f /run/pony-sshd-keys-active
    mv "$new_config" "$config"
fi
if [ ! -e /run/pony-sshd-keys-active ]; then
    if command -v systemctl >/dev/null; then
        systemctl reload sshd
    else
        rc-service sshd reload
    fi
    touch /run/pony-sshd-keys-active
fi
