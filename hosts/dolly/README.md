# Dolly

## Click force on the built-in touchpad

Dolly requests the firmest click setting (level 3) at boot, when the touchpad connects and after wake. Run `journalctl -b -u 'dolly-touchpad-click*.service'` to see which level the pad reports.

## Right-click on the built-in touchpad

Place two fingers close together on the touchpad within 150 ms of each other. Press down to right-click. If the second finger lands later, you get a left-click. This lets you rest a finger on the pad while you click with another.

After a rebuild that changes the click timing, log out and back in to start niri with the new settings.

## Scroll with the TrackPoint

Push the red TrackPoint up, down, left, or right to scroll without holding a button. More pressure scrolls faster. Its physical buttons still click. Reboot Dolly after the first rebuild that enables TrackPoint scrolling.

## Update Claude Code and Codex configuration

Run `update-agent-config` on Dolly. Both `~/code/ponylang/llm-skills` and `~/code/seantallen/claude` must be clean and on `main`. The command updates and installs the public skills first, then the personal configuration with the Pony profile. Start a new agent session to use the changes.

## Zulip credentials

Home Manager links `~/.zuliprc` and `~/.zuliprc-seans-agent-bot` to the decrypted credentials. If either path already holds a different file or link, activation stops. Move the conflicting file or link before retrying.

## Switch tabs in Ghostty and Brave

On the built-in keyboard, hold Caps Lock and left Alt, then press Left for the previous tab or Right for the next. On an external keyboard, use Ctrl and the Windows key with the arrows.

After rebuilding, quit Brave completely and run `brave-tab-shortcuts` on Dolly. Leave Brave closed until the command finishes. Run it again after creating a Brave profile. Home Manager installs the Ghostty shortcuts during the rebuild.

## Find a Brave tab

In Brave, install [TabCtl](https://chromewebstore.google.com/detail/tabctl/baomblllgemcgbignhpbipgiofmjdhpn) only in the `Sean` profile. Other applications running as `sean` can use `tabctl` to read and control tabs in that profile.

To open Dux, tap left Alt on the built-in keyboard or the Windows key on an external keyboard. Type `@` followed by part of the tab’s title or URL, for example `@github`. Choose the result and press Enter. If the Brave window stays in the background, the tab is already selected. Open Dux again and type `!` to choose its window.

## Open container links in Brave

Applications that use `BROWSER` open HTTP and HTTPS links from `pony-dolly` in Dolly’s `Pony` Brave profile and links from `antithesis-dolly` in `Antithesis`. Create those profiles in Brave if they are missing. Use those exact names.

On Dolly, run `sudo nixos-rebuild switch --flake .#dolly` from the repository root, then log out of niri and back in. On a fresh Incus installation, build and import both images. The build commands are at the top of the [arch-daily](https://github.com/SeanTAllen/wsl-environments/blob/main/arch-daily-feb2025/incus.yaml) and [arch-antithesis](https://github.com/SeanTAllen/wsl-environments/blob/main/arch-antithesis-jan2026/incus.yaml) image definitions. Then run `sh scripts/incus-setup.sh` from the root of this repository. The script attaches the matching Incus profiles when it creates the containers.

For existing containers, run each command once on Dolly. Skip it if the container already has that profile.

```sh
incus profile add pony-dolly pony-browser
incus profile add antithesis-dolly antithesis-browser
```

Install the helper in the existing containers using the [wsl-environments instructions](https://github.com/SeanTAllen/wsl-environments/blob/main/incus/README.md).

Open a fresh fish shell as `sean` in each container and run `$BROWSER https://example.org`. Check that the page opens in the corresponding Brave profile on Dolly. If a CLI listens for a sign-in callback on the container’s localhost, that listener is reachable only inside the container. Brave resolves `localhost` on Dolly.
