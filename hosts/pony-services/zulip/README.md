# Zulip on pony-services

Connect to the tailnet and open https://zulip.elephant-moth.ts.net. Tailscale Serve forwards requests to `127.0.0.1:8080`. Zulip has no SMTP delivery. Email invitations and password-reset emails will not arrive.

## Create the organization

Log in to `pony-services` over SSH. Check that Zulip is running, then generate the setup link in a private terminal.

```sh
systemctl status pony-zulip.service
sudo pony-zulip-compose exec -u zulip zulip \
  /home/zulip/deployments/current/manage.py generate_realm_creation_link
```

Anyone who can reach the server and has this single-use link can create the organization. Open it yourself on a tailnet device and finish registering the first owner. The command-line link skips email confirmation. Ordinary invite links still require email confirmation when signing up with a password.

## Set up mobile push notifications

As an organization owner, check the number of active human accounts under **Organization settings → Users**. Zulip includes mobile push for organizations with up to ten users on its free self-hosted plan. For larger organizations, push requires an approved Community plan or a paid plan. This deployment uses the free option. If Pony Development has more than ten users, check Community plan eligibility and stop here if it is ineligible. [Zulip plans](https://zulip.com/plans/#self-hosted)

After activating the NixOS configuration, run this command once in an interactive terminal on `pony-services` to register the server with Zulip's Mobile Push Notification Service. The server connects to Zulip over outbound HTTPS.

```sh
sudo pony-zulip-compose exec -u zulip zulip \
  /home/zulip/deployments/current/manage.py register_server
```

Review the hostname, confirm that you monitor the displayed administrator email address, and read the terms before accepting. This deployment disables optional usage statistics. The service still receives basic organization metadata. If registration fails, use the command's error to diagnose it before retrying. [Zulip registration guide](https://zulip.readthedocs.io/en/stable/production/mobile-push-notifications.html#signing-up)

If Pony Development has more than ten users, apply for the free Community plan after registering the server. Wait for approval and confirm the plan is active before setting up phones. [Zulip plan management](https://zulip.readthedocs.io/en/stable/production/mobile-push-notifications.html#plan-management)

Install or update to the current Zulip mobile app to receive end-to-end encrypted push notifications. An organization owner can also [require encrypted notifications for all users](https://zulip.com/help/mobile-notifications#require-end-to-end-encryption-for-mobile-push-notifications).

Connect your phone to the tailnet and sign in to `https://zulip.elephant-moth.ts.net` in the Zulip app. If you signed in before registration, log out and sign in again. Allow notifications for Zulip in the phone's settings.

In the web or desktop app, open **Personal settings → Notifications**. In the **Mobile** column, enable **DMs, mentions, and alerts**. If you want phone notifications while using Zulip on the desktop, also enable **Send mobile notifications even if I’m online**. [Zulip mobile notification settings](https://zulip.com/help/mobile-notifications)

Put the phone app in the background. If you left notifications while online disabled, close your web and desktop Zulip sessions. Ask another user to send you a direct message and then @mention you personally in a channel you subscribe to. Confirm that both appear as notifications on the phone.

## Configuration and credentials

The systemd unit `pony-zulip.service` manages the Compose project. Run `sudo pony-zulip-compose ps` to check its containers. The two Compose files are in `/etc/pony-zulip/`. The wrapper reads `/run/secrets/zulip-compose-env`, which sops-nix installs for root from the encrypted `compose_env` string in `secrets/pony-services/zulip.yaml`.

The string contains one assignment per line. `ZULIP__POSTGRES_PASSWORD`, `ZULIP__MEMCACHED_PASSWORD`, `ZULIP__RABBITMQ_PASSWORD`, `ZULIP__REDIS_PASSWORD` and `ZULIP__SECRET_KEY` each have an independently generated value. There is no SMTP credential to provision. Keep the encrypted file and access to Sean's recovery identity off the server. The same credentials are needed after a restore. Changing the PostgreSQL password also requires updating the role in the existing database.

## Take an encrypted backup off the host

Run these commands in Bash on `pony-services` during a quiet maintenance window. Avoid writes and file deletions until the archive finishes. Set `RECOVERY_RECIPIENT` to Sean's public age recovery recipient and `BACKUP_DESTINATION` to an existing directory on a separate SSH host, in the form `user@host:/path/`. Choose that host before relying on off-host backups. This procedure copies one backup each time you run it.

```bash
set -euo pipefail
umask 077
: "${RECOVERY_RECIPIENT:?set the public age recovery recipient}"
: "${BACKUP_DESTINATION:?set the off-host backup directory}"
backup_dir=$(mktemp -d)
archive="zulip-$(date -u +%Y%m%dT%H%M%SZ).tar.gz.age"
sudo pony-zulip-compose exec -T zulip /sbin/entrypoint.sh app:backup
sudo pony-zulip-compose exec -T zulip tar czf - -C /data . |
  age -r "$RECOVERY_RECIPIENT" -o "$backup_dir/$archive"
cp -L /etc/pony-zulip/{compose.yaml,compose.override.yaml,zulip.yaml} "$backup_dir/"
scp -r "$backup_dir" "$BACKUP_DESTINATION"
```

The archive includes the new PostgreSQL dump under `/data/backups/`, uploads and Zulip's own generated secrets. Zulip keeps daily database dumps on the service disk indefinitely. Check available space and prune old dumps after verifying an off-host copy. The copied `zulip.yaml` holds the encrypted Compose environment for recovery. Keep the private recovery identity separately. After confirming the copy arrived, remove the local staging directory.

## Rehearse a restore

Use a trusted disposable Linux VM with Docker Compose, age, sops and jq. Give it the copied Compose files, archive and matching encrypted SOPS file. Compare the copied Compose files and encrypted SOPS file against the outputs of the trusted deployment revision before using them. Use a private root Bash session in the directory containing the verified Compose files. Point `ARCHIVE` and `SOPS_FILE` at the corresponding files. Make the recovery identity available securely, set `RECOVERY_IDENTITY` to its path and configure SOPS to read it. If the identity is a native age identity file, set `SOPS_AGE_KEY_FILE="$RECOVERY_IDENTITY"` and export it.

The following commands create a fresh Compose project with its own volumes and internal network. The restored Zulip publishes no host ports. The decrypted environment exists under `/run` for the duration of the rehearsal.

```bash
set -euo pipefail
umask 077
: "${ARCHIVE:?}" "${SOPS_FILE:?}" "${RECOVERY_IDENTITY:?}"
runtime=$(mktemp -d /run/zulip-recovery.XXXXXX)
project="zulip-recovery-$(cat /proc/sys/kernel/random/uuid)"
trap 'rm -rf -- "$runtime"' EXIT
sops decrypt --output-type json "$SOPS_FILE" |
  jq -er '.compose_env' > "$runtime/compose.env"
cat > "$runtime/recovery.yaml" <<'YAML'
services:
  zulip:
    ports: !reset []
networks:
  default:
    internal: true
YAML
recover=(docker compose -p "$project" --env-file "$runtime/compose.env"
  -f compose.yaml -f compose.override.yaml -f "$runtime/recovery.yaml")
"${recover[@]}" pull
age -d -i "$RECOVERY_IDENTITY" "$ARCHIVE" |
  "${recover[@]}" run --rm --no-deps -T --entrypoint tar zulip xzf - -C /data
"${recover[@]}" run --rm --no-deps -T zulip ls /data/backups/
```

Choose the `backup-*.sql` basename from the backup you meant to restore. Set `DUMP` to that basename and continue in the same shell.

```bash
"${recover[@]}" run --rm -T zulip app:restore "${DUMP:?set the dump filename}"
"${recover[@]}" up -d --no-build --wait
"${recover[@]}" exec -T -u zulip zulip \
  /home/zulip/deployments/current/manage.py list_realms
```

Confirm the expected organization appears. Check a message from before the backup in the restored database and compare a known file in the restored `/data/uploads/` directory with its original checksum. Run `"${recover[@]}" down --volumes` in the same shell to delete the rehearsal containers, network and volumes, then exit and discard the VM.

## Recover the service after losing the host

Use a replacement host with fresh Docker volumes. Restore the matching NixOS configuration and make sure sops-nix can decrypt the saved secrets there. If the replacement has a new host identity, add its public recipient to the host's SOPS rule and re-encrypt the saved secrets using the recovery identity.

On the recovery workstation, get the replacement's SSH host public key over a verified SSH connection. Re-encrypt the archive for that key and copy the resulting ciphertext to the replacement. Set `REPLACEMENT` to the SSH destination and `ARCHIVE` to the original encrypted archive.

```bash
set -euo pipefail
ssh "${REPLACEMENT:?}" cat /etc/ssh/ssh_host_ed25519_key.pub > replacement.pub
age -d -i "${RECOVERY_IDENTITY:?}" "${ARCHIVE:?}" |
  age -R replacement.pub -o zulip-recovery.tar.gz.age
scp zulip-recovery.tar.gz.age "$REPLACEMENT:"
```

On the replacement, keep clients disconnected during recovery. Stop `pony-zulip.service` and confirm you are on the replacement host. Extract the archive into the fresh application volume and supply the saved dump basename.

```bash
set -euo pipefail
sudo systemctl stop pony-zulip.service
sudo -v
sudo age -d -i /etc/ssh/ssh_host_ed25519_key ~/zulip-recovery.tar.gz.age |
  sudo pony-zulip-compose run --rm --no-deps -T --entrypoint tar zulip xzf - -C /data
sudo pony-zulip-compose run --rm -T zulip app:restore "${DUMP:?}"
sudo systemctl start pony-zulip.service
sudo pony-zulip-compose ps
```

Assign the replacement the `tag:pony-services` tag. Advertise the existing `svc:zulip` service from the replacement, then approve the new host under **Services → zulip** in the Tailscale admin console.

```sh
sudo tailscale serve --service=svc:zulip --https=443 http://127.0.0.1:8080
```

From another tailnet device, check that `https://zulip.elephant-moth.ts.net/api/v1/server_settings` returns a successful response with the expected realm URL. Sign in with an existing account, open a message from before the backup and download its attachment before reopening access.
