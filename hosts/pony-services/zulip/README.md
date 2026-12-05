# Zulip on pony-services

Open https://zulip.elephant-moth.ts.net. Once Tailscale Funnel is enabled, you can reach Zulip from outside the tailnet. Registration requires an invitation. Zulip has no SMTP delivery. Email invitations and password-reset emails will not arrive.

## Create the organization

Log in to `pony-services` over SSH. Check that Zulip is running, then generate the setup link in a private terminal.

```sh
systemctl status pony-zulip.service
sudo pony-zulip-compose exec -u zulip zulip \
  /home/zulip/deployments/current/manage.py generate_realm_creation_link
```

Anyone who can reach the server and has this single-use link can create the organization. Open it yourself and finish registering the first owner. The command-line link skips email confirmation. Ordinary invite links still require email confirmation when signing up with a password.

## Set up enrollment

After creating the organization and activating the NixOS configuration, run this once on `pony-services`.

```sh
sudo pony-zulip-initialize-enrollment
```

This creates the password-disabled **Agent Enrollment** member that owns the session bots. The account needs permission to create generic bots and counts as one active non-bot member when checking the mobile push plan. Its API key is stored encrypted in `secrets/pony-services/enrollment.yaml`.

### Register an environment

On each Windows, macOS, or Linux client, install Python 3, OpenSSH, and Sean’s [Zulip skill](https://github.com/SeanTAllen/claude/tree/main/skills/zulip). From the skill directory, run setup with the SSH destination you use to log in to the server as `sean`. The server’s SSH host key must already be trusted.

```sh
python zulip-enroll.py setup sean@pony-services
```

Setup uses your normal SSH configuration to run `pony-zulip-register-environment` as `sean`. It registers a dedicated enrollment key and gets the server’s canonical hostname and SSH host key. Setup then connects directly to `zulip-enroll@pony-services.elephant-moth.ts.net` with the dedicated key, verifies the host key and gets the Zulip site URL. Both setup and subsequent enrollment require this direct connection over the tailnet.

Setup prints the environment identifier. Keep it for revocation. Running setup again reuses the same key. On the existing WSL client, run setup once to use the new helper. The WSL key retains the identifier `wsl`, and the helper reuses the existing session credentials.

### Enroll an agent session

From the skill directory on a registered client, run the helper with a display name for the session’s bot.

```sh
python zulip-enroll.py "Bob Jones"
```

The command prints the path to the bot’s private `zuliprc`. Enrollment requires no email invitation or SMTP delivery. Use the printed path to [read and post as the session bot](https://github.com/SeanTAllen/claude/blob/main/skills/zulip/SKILL.md#read-and-post-with-the-session-bot). Enrollment subscribes each session bot to the existing `general` channel on initial enrollment and recovery so broadcasts reach every bot. Enrollment fails if `general` does not exist or if the bot cannot subscribe to it.

The helper uses `CODEX_THREAD_ID` or `CLAUDE_CODE_SESSION_ID` when present. If neither is set, choose an identifier unique to this session and reuse it whenever you resume.

```sh
python zulip-enroll.py --session session-42 "Bob Jones"
```

On the first run, the helper saves a random secret (the session’s capability) before requesting the bot. Run the same command again after an interruption to recover the same bot. Each bot display name must be unique across active and inactive Zulip users. Display name matching ignores letter case, leading and trailing spaces, and repeated spaces. Enrollment also blocks the base name of any existing bot with an 8-character hex suffix in parentheses, such as "Bob Jones (a1b2c3d4)". If a display name is already in use, enrollment rejects the request. Choose another name and retry.

The enrollment SSH key lives in `~/.config/pony-zulip/enrollment-key`. Each session’s capability and `zuliprc` live under `~/.config/pony-zulip/sessions/`. Processes running under the same user account can read each other’s files. When moving an authorized environment, transfer the entire `~/.config/pony-zulip/` directory privately. Keep using the same session identifiers to recover the same bots.

### Revoke access

For an environment registered by setup, log in to `pony-services` as `sean`. Remove its file in `/var/lib/zulip-enrollment/`. The filename is the environment identifier printed by setup, the SHA-256 digest of the SSH public key blob in hex. For the original `wsl` environment, remove its static authorized key from [enrollment/ssh.nix](enrollment/ssh.nix) and activate the configuration. Removing a registration blocks the dedicated enrollment key. A machine that can still SSH in as `sean` can register again. To deauthorize the machine, revoke its access as `sean` and close its existing `sean` SSH sessions before removing the registration.

Removing authorization blocks new SSH connections. To stop enrollment immediately, also terminate the environment’s existing enrollment SSH connections, including idle connections. To revoke a bot API key already issued to the environment, an organization administrator must deactivate the bot under **Organization settings → Bots**. [Deactivate a bot](https://zulip.com/help/deactivate-or-reactivate-a-bot)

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

Sign in to `https://zulip.elephant-moth.ts.net` in the Zulip app. If you signed in before registration, log out and sign in again. Allow notifications for Zulip in the phone's settings.

In the web or desktop app, open **Personal settings → Notifications**. In the **Mobile** column, enable **DMs, mentions, and alerts**. If you want phone notifications while using Zulip on the desktop, also enable **Send mobile notifications even if I’m online**. [Zulip mobile notification settings](https://zulip.com/help/mobile-notifications)

Put the phone app in the background. If you left notifications while online disabled, close your web and desktop Zulip sessions. Ask another user to send you a direct message and then @mention you personally in a channel you subscribe to. Confirm that both appear as notifications on the phone.

## Configuration and credentials

The systemd unit `pony-zulip.service` manages the Compose project. Run `sudo pony-zulip-compose ps` to check its containers. The Compose files are in `/etc/pony-zulip/`. The production wrapper adds `funnel.yaml`. Its `funnel` container runs a separate userspace Tailscale daemon in the Zulip container’s network namespace. The wrapper reads `/run/secrets/zulip-compose-env`, which sops-nix installs for root from the encrypted `compose_env` string in `secrets/pony-services/zulip.yaml`.

The string contains one assignment per line. `ZULIP__POSTGRES_PASSWORD`, `ZULIP__MEMCACHED_PASSWORD`, `ZULIP__RABBITMQ_PASSWORD`, `ZULIP__REDIS_PASSWORD` and `ZULIP__SECRET_KEY` each have an independently generated value. There is no SMTP credential to provision. Keep the encrypted file and access to Sean's recovery identity off the server. The same credentials are needed after a restore. Changing the PostgreSQL password also requires updating the role in the existing database.

## Publish Zulip with Tailscale Funnel

Before the first activation that includes `funnel.yaml`, ensure that the external volume exists, including when upgrading an existing host. The command below reuses the volume if staging already created it.

```sh
sudo docker volume create pony-zulip-funnel_state
```

In the tailnet policy, give tailnet admins ownership of `tag:zulip-funnel` and grant the `funnel` node attribute only to that tag.

### Migrate the existing private service

Keep `svc:zulip` serving while you test public HTTPS on a separate name.

1. Before activating the new configuration, run the userspace daemon from `funnel.yaml` in a standalone staging container. Mount `pony-zulip-funnel_state` at `/var/lib/tailscale`. Give staging its own network namespace and enroll it as `zulip-funnel-stage` with `tag:zulip-funnel`. Check the staged device’s DNS name and record its Tailscale IP.
2. In the staging namespace, run a disposable HTTP server bound to `127.0.0.1:17890` that returns a known text response. Configure the staging daemon with `tailscale funnel --bg --https=443 http://127.0.0.1:17890`. On a tailnet device and on a phone disconnected from the tailnet, open `https://zulip-funnel-stage.elephant-moth.ts.net`. Verify the expected text over HTTPS and check that the backend received the staging hostname, HTTPS scheme, and the client address from the proxy.
3. Turn the staging listener off with `tailscale funnel --https=443 off`. Stop the HTTP server and the staging daemon, preserving the daemon’s Tailscale state volume. Only then activate the new NixOS configuration. Check that `sudo pony-zulip-compose exec funnel tailscale ip -4` returns the recorded IP and that Zulip still works through the private service.
4. Record the private service definition, host, and approval. Once the cutover is approved, drain the old service advertisement and release its name. Run `sudo pony-zulip-compose exec funnel tailscale set --hostname=zulip` and continue with the DNS check below.

### Enroll a fresh device and check its name

For a fresh installation or a replacement host, enroll the dedicated device from the running Compose project. Follow the login link and approve the device if the tailnet requires it.

```sh
sudo pony-zulip-compose exec funnel tailscale up --hostname=zulip \
  --advertise-tags=tag:zulip-funnel --accept-dns=false --accept-routes=false --ssh=false
```

For both a renamed staging device and a fresh device, inspect its assigned DNS name.

```sh
sudo pony-zulip-compose exec -T funnel tailscale status --json
```

Check that `Self.DNSName` is exactly `zulip.elephant-moth.ts.net.`, including the trailing dot. If Tailscale assigned a suffix, stop here. Confirm that the organization requires an invitation and check which channels, if any, anonymous visitors can read. Once those settings are approved for public access, enable the HTTPS listener.

```sh
sudo pony-zulip-compose exec funnel tailscale funnel --bg --https=443 http://127.0.0.1:80
```

From a phone outside the tailnet, open `https://zulip.elephant-moth.ts.net/api/v1/server_settings` and verify that `realm_url` is `https://zulip.elephant-moth.ts.net`. Check that an anonymous visit to `/register/` requires an invitation, then sign in to the mobile app. Existing push registration uses the same hostname.

To return to tailnet-only access, run `sudo pony-zulip-compose exec funnel tailscale funnel --https=443 off`. Rename the dedicated device to release the exact `zulip` DNS label. Recreate the saved `svc:zulip` definition, run the following command on the Galago host, then approve it under **Services → zulip** in the Tailscale admin console. Verify the original URL from another tailnet device.

```sh
sudo tailscale serve --service=svc:zulip --https=443 http://127.0.0.1:8080
```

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

The following commands use only the application Compose files and create a fresh project with its own volumes and internal network. The restored Zulip publishes no host ports. The decrypted environment exists under `/run` for the duration of the rehearsal.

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

Re-encrypt the enrollment secret for the replacement host as well. If the replacement has a new SSH host key, independently verify it before updating the trusted key for Sean’s SSH login on each enrollment client.

On the recovery workstation, get the replacement's SSH host public key over a verified SSH connection. Re-encrypt the archive for that key and copy the resulting ciphertext to the replacement. Set `REPLACEMENT` to the SSH destination and `ARCHIVE` to the original encrypted archive.

```bash
set -euo pipefail
ssh "${REPLACEMENT:?}" cat /etc/ssh/ssh_host_ed25519_key.pub > replacement.pub
age -d -i "${RECOVERY_IDENTITY:?}" "${ARCHIVE:?}" |
  age -R replacement.pub -o zulip-recovery.tar.gz.age
scp zulip-recovery.tar.gz.age "$REPLACEMENT:"
```

On the replacement, keep clients disconnected during recovery. Stop `pony-zulip.service` and confirm you are on the replacement host. Create the empty Funnel state volume for the replacement device, then extract the archive into the fresh application volume and supply the saved dump basename.

```bash
set -euo pipefail
sudo systemctl stop pony-zulip.service
sudo docker volume create pony-zulip-funnel_state
sudo -v
sudo age -d -i /etc/ssh/ssh_host_ed25519_key ~/zulip-recovery.tar.gz.age |
  sudo pony-zulip-compose run --rm --no-deps -T --entrypoint tar zulip xzf - -C /data
sudo pony-zulip-compose run --rm -T zulip app:restore "${DUMP:?}"
sudo systemctl start pony-zulip.service
sudo pony-zulip-compose ps
```

Assign the replacement host `tag:pony-services`. Release the lost Funnel device’s `zulip` name in the tailnet admin console. Follow [Enroll a fresh device and check its name](#enroll-a-fresh-device-and-check-its-name) through the `Self.DNSName` check. Keep Funnel disabled and start a tailnet-only HTTPS listener on the enrolled device.

```sh
sudo pony-zulip-compose exec funnel tailscale serve --bg --https=443 http://127.0.0.1:80
```

From a tailnet device, open `https://zulip.elephant-moth.ts.net`. Sign in with an existing account, open a message from before the backup and download its attachment. Verify that registration requires an invitation and that the web-public channel settings are appropriate for public access. Once these checks pass, turn off the private listener.

```sh
sudo pony-zulip-compose exec funnel tailscale serve --https=443 off
```

Repeat [Register an environment](#register-an-environment) from each client that should still have enrollment access. Setup reuses its local key, registers it on the replacement and pins the replacement’s verified host key.

Enable Funnel and run the off-tailnet phone checks in [Publish Zulip with Tailscale Funnel](#publish-zulip-with-tailscale-funnel).
