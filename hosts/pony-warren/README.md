# Using a Pony development guest on Warren

From Cash WSL, Dolly, or pony-dolly, reserve a slot in the `machines` channel on Pony Development. Check the recent reservations, then post the full slot name, who is using it, and when you expect to release it. Warren supports one or two agents in total across these three slots.

| Guest | Slot to reserve |
| --- | --- |
| Ubuntu 26.04 | `pony-warren-ubuntu-26` |
| Alpine 3.24 | `pony-warren-alpine-3-24` |
| Fedora 45 | `pony-warren-fedora-45` |

## Start or resume the guest

Run the examples in the same Bash shell on the originating machine. Set `slot` to the slot you reserved. The host management account accepts the authorized operator key for each originating machine. Warren's ED25519 host key has fingerprint `SHA256:giKjHaKlAwhx974Nc5mZ72DhHdwegYmjTDjhheJZRHo`.

```bash
slot=pony-warren-ubuntu-26
session_dir=$(mktemp -d)
printf '%s\n' 'pony-warren ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFkAaCJSd+DRCXR4TW5lgmS2BTlT9mPHTW7yEQmz3dmI' > "$session_dir/warren"
strict_ssh=(ssh -o StrictHostKeyChecking=yes -o GlobalKnownHostsFile=/dev/null
            -o HostKeyAlgorithms=ssh-ed25519 -o VerifyHostKeyDNS=no
            -o ControlPath=none)
manager() {
    "${strict_ssh[@]}" -o ForwardAgent=no -o HostKeyAlias=pony-warren \
        -o UserKnownHostsFile="$session_dir/warren" warren-env@pony-warren "$@"
}
start_slot() {
    local result
    unset generation address
    if ! result=$(manager create-env "$slot"); then
        generation=$(awk '$1 == "generation" {print $2}' <<< "$result")
        printf '%s\n' "$result" >&2
        return 1
    fi
    generation=$(awk '$1 == "generation" {print $2}' <<< "$result")
    address=$(awk '$1 == "address" {print $2}' <<< "$result")
    sed -n 's/^known_hosts //p' <<< "$result" > "$session_dir/guest" || return 1
    printf 'Slot %s has generation %s and address %s\n' \
        "$slot" "$generation" "$address"
}
start_slot
```

Continue once `start_slot` succeeds. It starts the existing guest or creates one from the slot's image. The generation identifies that instance. After changing the operator keys on Warren, run `create-env` for each existing guest to refresh its authorized keys. Warren supplies the guest's SSH public key and its tailnet address over the authenticated management connection. If startup fails, read the error and retry `start_slot` when the cause clears. A partial response can contain a generation before the guest is ready.

```bash
guest_ssh=("${strict_ssh[@]}" -o HostKeyAlias="$slot"
           -o UserKnownHostsFile="$session_dir/guest")
"${guest_ssh[@]}" -o ForwardAgent=no "pony@$address"
```

## Push a branch from the guest

For a Git push over SSH, forward a dedicated agent containing one key authorized to write to the intended repository. On the guest, verify the Git server's SSH host key against its published fingerprint and check `git remote -v` in the checkout. For the example below, the guest checkout is `~/src/project` and `origin` is the intended SSH remote.

Back on the originating machine, substitute the local path to the repository's write key. This starts a fresh agent for the push, uses your usual operator identity for login to the guest, and stops the temporary agent when the subshell exits. The private key stays on the originating machine.

```bash
(
    set -e
    repo_key="$HOME/.ssh/project-write-key"
    login_socket=${SSH_AUTH_SOCK-}
    eval "$(ssh-agent -s)"
    trap 'ssh-agent -k >/dev/null' EXIT
    ssh-add -t 10m "$repo_key"
    git_socket=$SSH_AUTH_SOCK
    SSH_AUTH_SOCK="$login_socket" "${guest_ssh[@]}" -o "ForwardAgent=$git_socket" \
        "pony@$address" 'cd ~/src/project && git push origin HEAD'
)
```

## Release or replace the guest

For an ordinary release, exit the guest and post the slot name and its availability in `machines`. The next `create-env` for that slot resumes the same workspace. Tell the next operator about any work left there.

Disposal deletes the guest filesystem, including uncommitted and unpushed work, and removes its Tailscale registration. Use it only when you hold the reservation and intend to discard that generation. First check the workspace and save anything that must survive. From the originating shell, use the generation returned when you inspected that guest.

```bash
manager dispose-env "$slot" "$generation"
```

If disposal reports pending registration cleanup, the slot is available for reuse. Warren checks for the interrupted generation’s tagged device every 15 minutes. It removes the device automatically when the original guest also reported its ID. A name-only match requires administrator review. If disposal reports an error, retry with the same generation. A generation mismatch means the slot no longer holds that guest. If recovery reports an ambiguous enrollment or a different owner, give Sean the error and slot name. After successful disposal, run `start_slot` to create a fresh guest and replace the saved address and SSH host key. When you finish using the slot, post its release in `machines` and remove the local session files.

```bash
rm -f -- "$session_dir/guest" "$session_dir/warren"
rmdir -- "$session_dir"
```

## Restore the images as administrator

On Warren, use an account with local Incus administration access. From a checkout of [SeanTAllen/wsl-environments](https://github.com/SeanTAllen/wsl-environments), run the builder for the image you need. To restore all three, run the commands in sequence.

```bash
sudo flock --shared /var/lib/pony-warren/images.lock bash incus/pony/build-image.sh ubuntu-26.04
sudo flock --shared /var/lib/pony-warren/images.lock bash incus/pony/build-image.sh alpine-3.24
sudo flock --shared /var/lib/pony-warren/images.lock bash incus/pony/build-image.sh fedora-45
```

A successful build prints the local Incus alias and image fingerprint. A subsequent creation of an empty slot uses that alias. Rebuilding an image preserves existing guest workspaces.

Warren checks images in the default project with a nonempty `pony.build-id` property daily. An image becomes eligible for removal seven days after a complete inventory first records it without an alias or a base-image reference from any guest or snapshot. Observing a reference resets the seven days for that image. An incomplete inventory restarts the grace period for all images. To keep a rollback image, give it an alias. Take the shared lock when manually adding an image reference, for example `sudo flock --shared /var/lib/pony-warren/images.lock incus --project default image alias create local:rollback-ubuntu FINGERPRINT`. The cleanup service holds this lock exclusively while it checks references and removes images. See `journalctl -u pony-warren-image-cleanup` for removals.

If the registration cleanup service reports an unconfirmed device in `journalctl -u pony-warren-registration-cleanup`, inspect the candidate ID in the Tailscale admin console. Remove a confirmed stale registration there. After resolving the case, remove only the corresponding `.pending` file named in the journal from `/var/lib/pony-warren`. An empty search can remain pending if the guest never registered.

In `nix-configurations`, edit `secrets/pony-warren/guest-lifecycle.yaml` with sops to set the Tailscale OAuth `client_id` and `client_secret`. The client needs write access to `auth_keys` and `devices:core` scoped to `tag:pony-warren-guest`. Warren reads those credentials from root-only runtime files and enrolls each guest with a single-use key. Guest SSH also requires tailnet access from the originating machine to the guest on TCP port 22.
