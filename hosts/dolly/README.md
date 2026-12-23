# Dolly

## Rebuild Dolly

Home Manager installs `rebuild-dolly`. For the first rebuild, run `sudo nixos-rebuild switch --flake .#dolly` from the root of the updated repository.

Run `rebuild-dolly` from any directory on Dolly. It updates `~/code/seantallen/nix-configurations` from `origin/main` and runs `sudo nixos-rebuild switch --flake .#dolly` in that checkout. It also rebuilds when the checkout is already up to date.

Keep the checkout on `main` with no local commits, changes or untracked files. Leave it alone until the rebuild finishes. If the rebuild fails after the update, the checkout stays at the new commit.

## Click force on the built-in touchpad

Dolly requests the firmest click setting (level 3) at boot, when the touchpad connects and after wake. Run `journalctl -b -u 'dolly-touchpad-click*.service'` to see which level the pad reports.

## Right-click on the built-in touchpad

Place two fingers close together on the touchpad within 150 ms of each other. Press down to right-click. If the second finger lands later, you get a left-click. This lets you rest a finger on the pad while you click with another.

After a rebuild that changes the click timing, log out and back in to start niri with the new settings.

## Scroll with the TrackPoint

Push the red TrackPoint up, down, left, or right to scroll without holding a button. More pressure scrolls faster. Its physical buttons still click. Reboot Dolly after the first rebuild that enables TrackPoint scrolling.

## Update Claude Code and Codex configuration

Keep clean checkouts of `~/code/ponylang/llm-skills` and `~/code/seantallen/agent-skills` on `main`. If you still use `~/code/seantallen/claude` for the personal checkout, you can keep that path. If both personal paths exist, `update-agent-config` stops before it pulls either repository.

Before each update, run `git fetch origin main` and then `git merge-base --is-ancestor HEAD FETCH_HEAD` in each checkout. If either command fails, stop. Check for local commits before you continue.

In the personal checkout, review the incoming settings with `git show FETCH_HEAD:codex/config.toml` and `git show FETCH_HEAD:claude/settings.json`. The updater pulls again, so the branch can change after your review.

Back up settings you want to keep, including `~/.codex/config.toml` and `~/.claude/settings.json`. The installer detects the tools you use. It can replace these files, including permissions, project trust and model settings, without saving another backup.

Run `update-agent-config` on Dolly. It updates and installs the public skills first, then the personal configuration with the Pony profile. Start a new agent session to use the changes.

## Listen for Zulip messages in Codex

Run `zulip-codex` for a new session or `zulip-codex resume UUID` for an existing session. Use the thread ID in place of `UUID`. Start a separate launcher for each thread. The listener stays with the original thread if you use `/new` or `/resume` inside Codex. Closing the terminal stops the listener. Plain `codex` starts without a listener.

Follow the [listener instructions](https://github.com/SeanTAllen/zulip-mention-listener#start-listening) for enrollment. If the session already has a bot on another machine, [import its profile](https://github.com/SeanTAllen/zulip-mention-listener#move-a-session-bot-to-another-machine) before enrolling that session here.

## Zulip credentials

Home Manager links `~/.zuliprc` and `~/.zuliprc-seans-agent-bot` to the decrypted credentials. If either path already holds a different file or link, activation stops. Move the conflicting file or link before retrying.

## Switch tabs in Ghostty and Brave

On the built-in keyboard, hold Caps Lock and left Alt, then press Left for the previous tab or Right for the next. On an external keyboard, use Ctrl and the Windows key with the arrows.

After rebuilding, quit Brave completely and run `brave-tab-shortcuts` on Dolly. Leave Brave closed until the command finishes. Run it again after creating a Brave profile. Home Manager installs the Ghostty shortcuts during the rebuild.

## Find a Brave tab

In Brave, install [TabCtl](https://chromewebstore.google.com/detail/tabctl/baomblllgemcgbignhpbipgiofmjdhpn) only in the `Sean` profile. Other applications running as `sean` can use `tabctl` to read and control tabs in that profile.

To open Dux, tap left Alt on the built-in keyboard or the Windows key on an external keyboard. Type `@` followed by part of the tab’s title or URL, for example `@github`. Choose the result and press Enter. If the Brave window stays in the background, the tab is already selected. Open Dux again and type `!` to choose its window.

## Open container links in Brave

Applications that use `BROWSER` open HTTP and HTTPS links from `pony-dolly` in Dolly’s `Sean` Brave profile and links from `antithesis-dolly` in `Antithesis`. Create those profiles in Brave if they are missing. Use those exact names.

On Dolly, run `sudo nixos-rebuild switch --flake .#dolly` from the repository root, then log out of niri and back in. On a fresh Incus installation, build and import both images. The build commands are at the top of the [arch-daily](https://github.com/SeanTAllen/wsl-environments/blob/main/arch-daily-feb2025/incus.yaml) and [arch-antithesis](https://github.com/SeanTAllen/wsl-environments/blob/main/arch-antithesis-jan2026/incus.yaml) image definitions. Then run `sh scripts/incus-setup.sh` from the root of this repository. The script attaches the matching Incus profiles when it creates the containers.

For existing containers, run each command once on Dolly. Skip it if the container already has that profile.

```sh
incus profile add pony-dolly pony-browser
incus profile add antithesis-dolly antithesis-browser
```

Install the helper in the existing containers using the [wsl-environments instructions](https://github.com/SeanTAllen/wsl-environments/blob/main/incus/README.md).

Open a fresh fish shell as `sean` in each container and run `$BROWSER https://example.org`. Check that the page opens in the corresponding Brave profile on Dolly. If a CLI listens for a sign-in callback on the container’s localhost, that listener is reachable only inside the container. Brave resolves `localhost` on Dolly.
