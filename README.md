# nix-configurations

NixOS configurations for my machines.

- [agent-host-1](hosts/agent-host-1/configuration.nix) — System76 Meerkat (meer4), a headless Incus host for one persistent coding agent container.
- [agent-host-2](hosts/agent-host-2/configuration.nix) — ThinkPad X1 Extreme Gen 3, a headless Incus host for two persistent coding agent containers.
- [agent-host-4](hosts/agent-host-4/configuration.nix) — Minisforum MS-A2, a headless Incus host for persistent coding agent containers.
- [dolly](hosts/dolly/README.md) — ThinkPad P1 Gen 9. niri with Dux, Incus for development environments.
- [pony-services](hosts/pony-services/zulip/README.md) — System76 Galago Pro (galp3), a headless machine that hosts Zulip and schedules nightly GitHub Actions runs.
- [pony-warren](hosts/pony-warren/README.md) — System76 Meerkat (meer4), a headless Incus host for Pony development. Its guests can connect to the LAN and internet through the host. Guests using the default profile cannot communicate directly over the bridge. They use the host for DNS and DHCP.

`agent-host-1` and `pony-warren` are alternative configurations for the same machine. Both use the default Incus profile. [Retire Warren’s guests](hosts/pony-warren/README.md#retire-warrens-guests) before you apply the agent host configuration.

The old `x1e` desktop and `agent-host-2` share the X1 Extreme’s disk. Installing either configuration with Disko erases the other. Before you reinstall `x1e`, back up or retire both agent guests and enroll a new age key for `secrets/secrets.yaml`.

Before you install `agent-host-2` over the desktop, back up personal files and both development containers. Verify that `sops decrypt secrets/secrets.yaml >/dev/null` succeeds on another trusted machine. Keep the recovery key off the agent host.

The agent host stays awake with the lid closed. It starts charging below 60% and stops at 80%. Enable **Power On with AC Attach** in the BIOS to start the laptop when power returns.

[Provision a permanent Pony agent guest](scripts/agent-slots/README.md).

[Provision another headless host for Pony development guests](hosts/provision-pony-guest-host.md).

An agent session can [enroll its own Zulip bot](hosts/pony-services/zulip/README.md#enroll-an-agent-session) from an approved environment.

## Nightly workflows

On `pony-services`, systemd timers dispatch the `nightlies.yml` GitHub Actions workflow on `main` in five Pony repositories. `ponyc` is scheduled for 8:00 p.m. New York time. `corral`, `ponyup`, `changelog-tool`, and `cloudsmith-uploader` are scheduled for 8:15 p.m.

If the host is off at the scheduled time, it skips that dispatch. If it is suspended, the timer can fire when the host resumes. If a dispatch fails, the timer makes its next attempt the following evening.

## Existing dotfiles

Hosts that include `self.nixosModules.home-manager` in their `modules` list use Sean’s Home Manager configuration, including his niri and Dux settings.

Before activation, the Home Manager service for `sean` moves a regular file to a backup beside it when it occupies an exact destination listed in Home Manager’s generated `home-files` tree. For example, `~/.config/fish/config.fish` becomes `~/.config/fish/config.fish.hm-backup`. If that name is taken, the service tries `.hm-backup.1`, `.hm-backup.2`, and so on. It skips names already in use or needed by Home Manager and leaves earlier backups in place. It skips symlinks and files reached through symlinked directories.

If a move fails, activation stops. Files already moved stay at their backup paths. The next successful activation installs the managed links.
