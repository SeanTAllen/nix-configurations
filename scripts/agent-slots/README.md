# Provision a Pony agent guest

Run `scripts/agent-slots/provision` on the Linux workstation that holds the admin SSH key. Choose one idle guest.

| Host | Guest names |
| --- | --- |
| `agent-host-1` (Meerkat) | `agent-host-1a` |
| `agent-host-2` (ThinkPad X1 Extreme) | `agent-host-2a`, `agent-host-2b` |
| `agent-host-4` (MS-A2) | `agent-host-4a`, `agent-host-4b` |

Each guest can use 24 GiB. The ThinkPad has 30 GiB of usable RAM and the MS-A2 has 29 GiB. Avoid running two large builds on the same host at once.

## Prepare the workstation

Install Python 3, Ansible Core 2.21, OpenSSH and SOPS. The workstation needs a writable, memory-backed `/dev/shm`. Make sure its default SSH identity can log in as `sean` on the host. The launcher ignores SSH config files.

Verify the ED25519 host keys in `~/.ssh/known_hosts` against trusted fingerprints. All modes need one entry per name for `github.com`, `pony-macos-air`, `pony-windows`, `perf-tester`, `pony-rpi4-32` and `pony-rpi4-64`.

Full provisioning also requires the selected host’s key. It can get the first guest key for `agent-host-1a`, `agent-host-2a`, `agent-host-2b` or `agent-host-4b` through that host. Keep each guest’s verified entry after enrollment. All modes require the guest key when you select `agent-host-4a`.

Store two distinct ED25519 key pairs in `~/.config/pony-agents/keys` outside the checkout. Use SOPS binary input and JSON output for each private key. The workstation must be able to decrypt them with age. Both private keys must have empty passphrases.

| Public key | Encrypted private key | Where to authorize the public key |
| --- | --- | --- |
| `github.pub` | `github.sops.json` | GitHub |
| `homelab.pub` | `homelab.sops.json` | The five test machines |

SSH uses `~/.ssh/pony-agent-known_hosts` for GitHub and the five test machines on each guest. It refuses unknown or changed keys for these destinations. Provisioning preserves the guest’s regular `known_hosts` file. It can upgrade the original SSH configuration from the first guest.

The launcher checks the key pairs in a private temporary directory under `/dev/shm`. Ansible installs the private keys on the guest with mode `0600`. Every agent that runs as `sean` on that guest can use these credentials. Keep the host admin private key and the age identity on the workstation.

## Connect from Herdr

Connect as `sean` to the guest name, such as `agent-host-4a`. Keep the private key on the machine that runs Herdr. Ansible grants access to the guests only.

List one Ed25519 public key per line in [herdr.pub](herdr.pub). Include only the key type and base64 data. To move to another machine, add its key alongside the old key. Run `scripts/agent-slots/provision --guest NAME` for each existing guest. Test access from the new machine before you remove the old key and run the command again.

To revoke all managed Herdr logins, empty `herdr.pub` and run `scripts/agent-slots/provision --guest NAME` for each guest. Ansible manages plain Ed25519 entries with the exact comment `sean-herdr` in the guest’s `~/.ssh/authorized_keys`. Check for manual copies with other comments or SSH options separately.

## Create or provision a guest

From the repository root, run the following command in an interactive terminal.

```sh
scripts/agent-slots/provision agent-host-4b
```

Enter the host sudo password. The launcher uses Incus to create a missing guest from `images:debian/13/cloud` and install Debian packages. On first login, open the Tailscale URL privately and approve `tag:pony-agent`. Keep Tailscale SSH off. The launcher checks the guest SSH host key through Incus and records it in the workstation's `known_hosts` before Ansible connects directly over the tailnet.

Full provisioning masks Debian’s `tmp.mount` so builds use the guest disk for `/tmp`. If the guest still uses a RAM mount, the launcher stops. This can happen on the first run for a new or existing guest. Wait until the guest is idle. Save any files you need from `/tmp`. A restart discards the contents of the RAM mount. Run `sudo env INCUS_REMOTE=local incus --force-local --project default restart NAME` on the host. Repeat full provisioning from the workstation. The launcher checks that `/tmp` uses the guest root filesystem and has mode `1777`.

Full provisioning gives the selected guest access to the host’s KVM device. The guest account `sean` (UID 1000) owns `/dev/kvm` with mode `0600`. The guest can boot without the device, but provisioning requires working KVM. Enable hardware virtualization on the host before you run the command.

For an existing guest, repeat full provisioning to add KVM and the tools for the Pony test VMs. The command checks the KVM API as `sean` and starts both x86-64 and i386 QEMU with hardware acceleration. Each process exits before it boots an operating system. The launcher requires the default profile alone and refuses a profile device named `kvm`. For an existing local `kvm` device, it checks the type, source, path, UID, mode and `required` setting. It stops on a mismatch.

Full provisioning installs Docker Engine, the Docker CLI and Buildx inside the unprivileged guest. **Membership in the guest's `docker` group gives `sean` root access inside that guest.** The launcher checks the guest's Docker socket and the `overlay2` storage driver as `sean`. It does not share the host's Docker socket. Open a new SSH session to pick up the group membership.

The Debian packages also provide `python` (Python 3), `venv`, ShellCheck, Valgrind, strace, lsof, `htop`, manual pages, GNU time, DNS tools, zip, tree and `fdfind`. Use Docker for project-specific tools. For a new default, update provisioning and repeat it for each guest.

If a step fails, fix the reported problem and repeat the command. Start a stopped guest on the host with `sudo env INCUS_REMOTE=local incus --force-local --project default start NAME`. If the key changes, verify the new fingerprint through Incus before updating the workstation's entry. The launcher refuses to replace a missing guest that already has a trusted key.

## Working repositories

Full provisioning and `--guest` create `~/tmp` and clone missing repositories from [workspace.sh](workspace.sh) over SSH. Each clone uses the remote default branch. Each guest gets one working copy of each listed Pony repository under `~/code/ponylang` and one copy of `~/code/seantallen/agent-skills`. The installers use separate copies under `~/.local/share/agent-sync`.

The workspace step keeps existing branches and local changes. It never pulls updates. It stops if a path is a symbolic link or an existing checkout lacks a commit or has a different origin. Check the reported path before you retry. With `--check`, the workspace task reports a change if a directory or checkout is missing. It does not contact GitHub.

## Jump to a repository

Run full provisioning on each existing guest to install `bash-completion`, `zoxide` and `fzf`. The `--guest` option skips Debian packages. Open a new interactive Bash terminal on the guest.

- Use `z ponyc` to jump to `~/code/ponylang/ponyc`.
- Use `zi pony` to choose from matching directories with `fzf`.
- With `cd ~/code/ponylang/pony`, press Tab once to list the matches. Bash lists ambiguous matches on the first Tab for other commands too.

The workspace step adds the working copies to zoxide once, so you can jump to a repository before your first visit. Later runs leave your rankings alone. Bash keeps its built-in `cd`. Provisioning adds no global `fzf` key bindings. Bash skips the shortcuts in noninteractive shells and `bash -c` commands.

## Update skills on enrolled guests

Save any local edits to installed skills, instructions and managed settings first. An update can overwrite those edits even if both repositories already have the latest revisions.

When all five guests are idle, run this command from the repository root on the Linux workstation.

```sh
scripts/agent-slots/update-skills all
```

To update one guest or retry a failed update, use its name.

```sh
scripts/agent-slots/update-skills agent-host-4b
```

Use Python 3, Git and OpenSSH on the workstation. Use the same SSH identity and verified guest keys as for provisioning. Each guest needs both managed checkouts under `~/.local/share/agent-sync`. If a checkout is missing or still named `claude`, run `scripts/agent-slots/provision --guest NAME` first. Keep provisioning and updates separate.

The command reads the latest `main` revision of each repository once. It contacts each selected guest in turn. On each guest, it checks both repositories before it fast-forwards either checkout. It runs the `llm-skills` installer first, then the `agent-skills` installer with the Pony profile. Both installers update skills for Claude Code, Codex and Antigravity. The `agent-skills` installer also updates instructions and settings. The command leaves working copies under `~/code` alone. It does not restart agents. Start a new session to load new instructions.

Both installer previews must report no pending changes for the guest to pass. If a guest fails, the command continues with the other guests. It lists failed guests and exits with a nonzero status. A failure can leave one or both checkouts or installations updated. Check the reported error, preserve any local work and retry. If the command reports that upstream `main` changed during an update of all guests, rerun `scripts/agent-slots/update-skills all` when all guests are idle.

## Update the Zulip listener and skills together

Run this command from the workstation for guests that already use the Bash launcher and the `current` link under `~/.local/share/zulip-mention-listener`.

```sh
scripts/agent-slots/update-skills --with-listener all
```

Use a guest name in place of `all` to update one guest. Keep new sessions and provisioning off the guest during the update. The command checks for Claude Code, Codex, Antigravity and Zulip listener processes at the start, before the skill update and before the listener switch. It cannot prevent a session from starting between checks. It does not stop running agents or listeners.

This option accepts listener 0.3.0 or 0.3.1. It requires both installed skill sets to match their current managed checkouts. It requires the [Zulip recovery commit](https://github.com/SeanTAllen/agent-skills/commit/706dd6801ff78b8c8f2e98a778b419691a50de27) or a descendant in `agent-skills`. The guest downloads [listener 0.3.1](https://github.com/SeanTAllen/zulip-mention-listener/releases/tag/0.3.1) and verifies the archive against the pinned SHA-256 digest. It checks an existing copy against the release before reuse. After both skill installers pass verification, the guest switches `current` to the new release. It keeps the old directory and restores the previous link if the activation check fails.

The command reports each guest as updated, already current, deferred or failed. It exits with a nonzero status if any guest needs attention. Repeat the command when deferred guests are idle. After a forced shutdown, repeat the command to verify the selected listener. A late deferral can leave the new skills installed with the previous listener. If an installer fails partway through, check its reported paths and save any local edits before using the skills-only command to finish that installation. Then repeat the combined command. Start new sessions to use the new listener.

## Check or configure an enrolled guest

To preview user configuration on an enrolled guest, then apply it, run these commands separately.

```sh
scripts/agent-slots/provision --check agent-host-4a
scripts/agent-slots/provision --guest agent-host-4a
```

Both modes skip the privileged host steps. They need a previously verified guest key. The preview checks for executable files. It runs the installer preview for `llm-skills` and `agent-skills` only when the corresponding checkout exists. Only the apply step runs the tools to check their versions.

Zulip enrollment rejects `~/.config` if its mode includes group or other write permissions. Ansible creates a missing directory with mode `0700`. For an existing directory, the permission task removes only the group and other write bits. This task leaves the contents alone. Ansible stops if the path is a symbolic link, a file or a directory that belongs to another user.

Ansible installs missing tools and clones missing installer copies from `main` into `~/.local/share/agent-sync`. It keeps existing tool versions and Git revisions. If `~/.local/share/agent-sync/claude` exists, Ansible updates its Git origin and renames the checkout to `agent-skills` without pulling changes. The preview reports the rename and skips the `agent-skills` installer until the new path exists.

Ansible stops before the rename if both paths exist or if the old checkout has an unexpected origin, local changes or a branch other than `main`. The commit must match the local `origin/main` reference.

Codex needs `codex-code-mode-host` to run tools and `codex-resources/bwrap` to run sandboxed commands. Ansible installs both from the same package as the CLI. Run `scripts/agent-slots/provision --guest NAME` to repair a guest that has only the CLI. If a helper is missing, the preview marks `Install missing tools` as changed.

Ansible checks that existing components match the pinned package before it adds missing files. It stops if it finds helpers without the CLI or if the repair would follow a symlink at `~/.local/bin` or a component. The `~/.local/codex-resources` directory must be a real directory. Ansible keeps existing versions on complete installations.

Ansible installs actionlint 1.7.12 and Gitleaks 8.30.1 in `~/.local/bin` if missing. It checks each download against its SHA-256 digest. This repository’s pre-commit hook runs `gitleaks git`. Debian 13’s Gitleaks package lacks that command.

Ansible uses ponyup to install Corral 0.9.2 if `~/.local/share/ponyup/bin/corral` is missing. It checks the binary and version for this release. It preserves other versions you select after setup. If a different executable in `~/.local/bin/corral` takes precedence, move it before provisioning.

If the first installation stops with a different version selected, move the conflicting link aside on the guest. Repeat provisioning from the workstation. If the checksum fails again, keep the guest idle. Ponyup cannot remove the selected release. Run these commands as `sean` in the guest to switch releases and replace the damaged copy. Repeat provisioning to verify it.

```sh
~/.local/share/ponyup/bin/ponyup update corral release 0.9.1
~/.local/share/ponyup/bin/ponyup select corral release 0.9.1
~/.local/share/ponyup/bin/ponyup remove corral release 0.9.2
~/.local/share/ponyup/bin/ponyup update corral release 0.9.2
```

The installers in `SeanTAllen/agent-skills` and `ponylang/llm-skills` define the shared settings and skills. Provisioning restores the values they manage. Make changes in the source repositories. Provisioning can overwrite edits you make on an individual guest.

Provisioning stops if an installer reports a path it would skip or if SSH files or Git settings conflict. Resolve the conflict on the guest before running the command again.

Sign in to the CLIs separately on each new guest. Run `codex login --device-auth`, `claude auth login --claudeai`, `agy login --no-browser` and `gh auth login --hostname github.com --git-protocol ssh --web`. Skip SSH key uploads. The GitHub CLI may store its token in plaintext when the guest has no system credential store. Keep browser codes private.
