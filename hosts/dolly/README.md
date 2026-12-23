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

Hold the left Alt key on the built-in keyboard and push the red TrackPoint up, down, left, or right to scroll. More pressure scrolls faster. Release left Alt to stop scrolling. The TrackPoint buttons work with or without left Alt.

A quick tap of left Alt opens Dux. Hold the key for at least 250 ms to avoid opening Dux when you finish a short scroll.

Reboot Dolly after the first rebuild that enables TrackPoint scrolling.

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

Open a fresh fish shell as `sean` in each container and run `$BROWSER https://example.org`. Check that the page opens in the corresponding Brave profile on Dolly.

## Reach a container on localhost

Start a server as `sean` in `pony-dolly` or `antithesis-dolly`. On Dolly, connect to `localhost` on the same port. For example, run `python -m http.server 8000 --bind 127.0.0.1` in the container and open `http://localhost:8000` on Dolly. CLI sign-in callbacks work the same way. Allow a few seconds after a container starts.

`incus-localhost.service` checks both containers about three times a second. It forwards TCP ports 1024 and above that UID 1000 opens on `127.0.0.1`, `::1`, `0.0.0.0` or `::`. The same TCP port and address limits apply to ports that Docker publishes with its default `docker-proxy` in the guest’s `docker.service`. If any TCP listener on the port belongs to another user or an unrelated root process, the service skips that port in that container.

For example, `docker run -p 127.0.0.1:8000:80 nginx` makes the web server available on Dolly at `http://localhost:8000`. Docker still controls which interfaces it exposes inside the guest. The service cannot discover ports published only through network rules when you disable Docker’s userland proxy.

Dolly listens only on `127.0.0.1` and `::1`. Any local process can connect. Treat both containers as trusted. The UID check selects ports and cannot authenticate a server that replaces a listener.

An existing host listener on either address keeps the port. Otherwise the first container to claim the port keeps it while its listener stays open and the port remains eligible. If both containers request an unclaimed port in the same scan, `pony-dolly` gets it. If separate IPv4 and IPv6 servers in one container request the same port, the first eligible listener keeps it until it closes or the port becomes ineligible. IPv4 wins a simultaneous claim. Brave profiles share this port space. Use different ports or finish one sign-in before starting another. Check `journalctl -u incus-localhost` on Dolly for conflicts.

The service forwards up to 64 ports and 64 connections at a time. When a listener closes, existing connections can finish. After one side finishes sending, the other has 60 seconds to reply.
